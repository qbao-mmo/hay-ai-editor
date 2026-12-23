"""Run blind, song-disjoint evaluation against reviewed references."""

import argparse

from .__main__ import process
from .common import C, Path, digest, json, read, save, trial_spec
from .export_check import check
from .holdout import pending_path, snapshot
from .ingest import norm, parse, read_lyrics
from .provenance import group_id, membership, pcm_id
from .sync import evaluate, tokens


def records(path):
    return [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s.strip()]


def lyric_id(lines):
    """Identify exact repeats of an entire normalized lyric, ignoring LRC times."""
    words = tokens(lines)
    if not words:
        raise ValueError("Empty evaluation reference")
    return group_id(" ".join(words))


def fresh_trial(batch, name, prior_runs):
    """Exclude prior pilot recordings, even when the winning model has no adapter."""
    from .trial import selected_config

    trial, _ = trial_spec(batch, name)
    choice = trial / "choice.json"
    selected = selected_config(batch, name)
    manifest = trial / "manifest.jsonl"
    if (
        not digest(manifest)
        == digest(batch / "manifest.jsonl")
        == read(choice)["manifest_sha256"]
    ):
        raise ValueError("Trial development manifest changed")
    excluded = membership(records(manifest), trial)
    excluded["lyrics"] = []
    previous = prior_runs / "manifest.jsonl"
    if previous.is_file():
        for key, values in membership(records(previous), prior_runs).items():
            excluded[key].extend(values)
    for song in read(batch / "songs.json"):
        excluded["recordings"].append(song["id"])
        excluded["groups"].append(group_id(song["group"]))
        excluded["mix_pcm"].append(pcm_id(batch / song["id"] / "mix.wav"))
        if "reference_sha256" in song:
            reference = batch / song["id"] / "reference.txt"
            if digest(reference) != song["reference_sha256"]:
                raise ValueError("Prior trial reference changed")
            excluded["lyrics"].append(lyric_id(parse(read_lyrics(reference))))
    for report in prior_runs.glob("*/comparison.json"):
        folder = report.parent
        excluded["recordings"].append(folder.name)
        excluded["groups"].append(
            group_id(Path(read(folder / "metadata.json")["name"]).stem)
        )
        excluded["mix_pcm"].append(pcm_id(folder / "mix.wav"))
        pair = folder / "pair.json"
        if pair.is_file():
            lines = read(pair)["lines"]
            if tokens(lines):
                excluded["lyrics"].append(lyric_id(lines))
    return selected, excluded, digest(choice)


def summarize(results):
    summary = {}
    for metric, weight in [
        ("wer", "reference_words"),
        ("cer", "characters"),
        ("line_hits", "reference_lines"),
    ]:
        n = sum(r.get(weight, 0) for r in results)
        if n:
            summary[weight] = n
            summary[metric] = (
                sum(r.get(metric, 0) * r.get(weight, 0) for r in results) / n
            )
    if "reference_lines" in summary:
        for key in ("hits", "matched", "unmatched"):
            summary[key] = sum(r.get(key, 0) for r in results)
    summary["word_score"] = 1.0 - summary["wer"]
    summary["all_words_correct"] = all(r["wer"] == 0 for r in results)
    summary["exact_songs"] = sum(r["wer"] == 0 for r in results)
    summary["total_songs"] = len(results)
    return summary


def check_index(index, expected=None):
    if pending_path(index).exists():
        raise ValueError("Incomplete holdout preparation. Run lyrics.holdout again.")
    current = digest(index)
    if expected is not None and current != expected:
        raise ValueError("Evaluation index changed")
    return current


def benchmark(index, c, *, trial=None, auto_language=False, engine=None):
    index_hash = check_index(index)
    excluded = None
    choice_hash = None
    if trial and engine:
        raise ValueError("Choose a trial or an engine")
    if engine:
        from .engines import engine_config

        # Engines use the original weights, so only earlier recordings and the
        # development batch need excluding. Keep results apart per engine.
        c = dict(
            engine_config(engine),
            output=str(Path(c["batch"]["output"]) / "engines" / engine / "benchmark"),
        )
        batch = Path(C["batch"]["output"])
        songs = batch / "songs.json"
        excluded = {
            key: [] for key in ("recordings", "groups", "mix_pcm", "chunks", "lyrics")
        }
        if songs.is_file():
            for song in read(songs):
                excluded["recordings"].append(song["id"])
                excluded["groups"].append(group_id(song["group"]))
    if trial:
        c, excluded, choice_hash = fresh_trial(
            Path(c["batch"]["output"]), trial, Path(c["output"]).expanduser()
        )
    if auto_language and (c.get("engine") != "auto" or not c["active_language_window"]):
        raise ValueError(
            "Automatic evaluation requires a routed trial with language detection"
        )
    root = Path(c["output"]).expanduser()
    manifest = root / "manifest.jsonl"
    previous = records(manifest) if manifest.exists() else []
    dev = membership(previous)
    if excluded:
        for key in dev:
            dev[key].extend(excluded[key])
    if c["adapter"]:
        import torch

        checkpoint = torch.load(c["adapter"], map_location="cpu", weights_only=True)
        if not checkpoint.get("development"):
            raise ValueError("Cannot verify test independence for this adapter")
        for key in dev:
            dev[key].extend(checkpoint["development"][key])
        del checkpoint
    groups = set(dev["groups"])
    known = set(dev["recordings"])
    seen_pcm = set(dev["mix_pcm"]) | set(dev["chunks"])
    seen_lyrics = set(excluded["lyrics"]) if excluded else set()
    # Preflight the entire list before transcribing even the first song.
    pairs = []
    for item in records(index):
        if auto_language and item.get("language") not in ("vi", "en"):
            raise ValueError(
                "Each test recording needs a vi or en ground-truth language"
            )
        group = norm(item["group"])
        if not group or group_id(group) in groups:
            raise ValueError(f"Empty or overlapping recording/group: {group}")
        pair = snapshot(index.parent, item)
        pair["pinned"] = "audio_sha256" in item
        key = pair["audio_sha256"][:16]
        if key in known:
            raise ValueError(f"Empty or overlapping recording/group: {group}")
        if trial:
            # Only the fingerprint participates in preflight. Inference never
            # receives reference text, alignment or metadata from this file.
            ref = index.parent / pair["reference"]
            fingerprint = lyric_id(parse(read_lyrics(ref)))
            if fingerprint in seen_lyrics:
                raise ValueError(
                    f"Repeated full lyrics in independent evaluation: {group}"
                )
            seen_lyrics.add(fingerprint)
            snapshot(index.parent, pair)
        groups.add(group_id(group))
        known.add(key)
        pair["group"] = group
        pairs.append(pair)
    if not pairs:
        raise ValueError("No test recordings")
    check_index(index, index_hash)
    results = []
    for item in pairs:
        if results:
            # Other inputs may have changed during the preceding inference.
            snapshot(index.parent, item)
        audio = index.parent / item["audio"]
        language = item.get("language", c["language"])
        reference = index.parent / item["reference"]
        folder = process(
            audio,
            "infer",
            False,
            dict(
                c,
                output=str(
                    root / ("evaluation-auto" if auto_language else "evaluation")
                ),
                language="auto"
                if auto_language
                else engine
                if engine in ("vi", "en")
                else language,
            ),
        )
        fingerprint = pcm_id(folder / "mix.wav")
        if fingerprint in seen_pcm:
            raise ValueError("Duplicate audio in evaluation")
        seen_pcm.add(fingerprint)
        hyp = check(folder / "blind", folder / "mix.wav")
        truth = parse(read_lyrics(reference))
        snapshot(index.parent, item)
        if not truth:
            raise ValueError("Empty evaluation reference")
        duration = read(folder / "blind/export-check.json")["duration"]
        if any(
            r["start"] is not None and not 0 <= r["start"] < duration for r in truth
        ):
            raise ValueError("Reference timestamp outside recording")
        record = evaluate(truth, hyp, c["tolerance"])
        timed = read(folder / "timed.json")
        record["matches_timed_text"] = tokens(hyp) == tokens(timed["lines"])
        if auto_language:
            predicted = timed["language"]
            if (
                predicted not in ("vi", "en")
                or predicted != read(folder / "language.json")["language"]
            ):
                raise ValueError("Inconsistent language detection and engine output")
            record.update(
                predicted_language=predicted, language_correct=predicted == language
            )
        record.update(
            group=item["group"],
            recording=item["audio_sha256"][:16],
            characters=len("".join(tokens(truth))),
            audio_sha256=item["audio_sha256"],
            reference_sha256=item["reference_sha256"],
            pinned=item["pinned"],
            language=language,
        )
        results.append(record)
    summary = summarize(results)
    by_language = {
        lang: summarize([r for r in results if r["language"] == lang])
        for lang in sorted({r["language"] for r in results})
    }
    pinned = sum(item["pinned"] for item in pairs)
    integrity = "pinned" if pinned == len(pairs) else "mixed" if pinned else "unpinned"
    report = {
        "summary": summary,
        "language_mode": "automatic" if auto_language else "from_index_or_config",
        "input_integrity": integrity,
        "by_language": by_language,
        "trial": trial,
        "engine": engine,
        "asr_backend": C.get("asr_backend", "openai"),
        "choice_sha256": choice_hash,
        "beam": c["beam"],
        "prediction_source": "verified_exports",
        "songs": results,
        "model": c["model"],
        "adapter": Path(c["adapter"]).name,
        "adapter_sha256": digest(Path(c["adapter"])) if c["adapter"] else None,
        "index_sha256": index_hash,
        "tolerance_seconds": c["tolerance"],
    }
    if auto_language:
        correct = sum(row["language_correct"] for row in results)
        report["language_detection"] = {
            "correct": correct,
            "total": len(results),
            "accuracy": correct / len(results),
            "counts_by_true_then_predicted": {
                lang: {
                    pred: sum(
                        row["language"] == lang and row["predicted_language"] == pred
                        for row in results
                    )
                    for pred in ("vi", "en")
                }
                for lang in ("vi", "en")
            },
        }
    # A previously scored recording may change while later tracks are running.
    for item in pairs:
        snapshot(index.parent, item)
    check_index(index, index_hash)
    name = "benchmark-auto" if auto_language else "benchmark"
    if engine:
        name += f"-{index.parent.name}-{index.stem}"
    save(root / f"{name}.json", report)
    print("input_integrity", integrity)
    if auto_language:
        print("language_detection", report["language_detection"])
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("index", type=Path)
    parser.add_argument("--trial", choices=sorted(C.get("trials", {})))
    parser.add_argument(
        "--auto-language",
        action="store_true",
        help="Choose the engine without reading the test language into ASR",
    )
    parser.add_argument("--engine", choices=["vi", "en", "auto"])
    args = parser.parse_args()
    benchmark(
        args.index,
        C,
        trial=args.trial,
        auto_language=args.auto_language,
        engine=args.engine,
    )
