"""Measure decoding on full validation songs, without loading test lyrics."""

import argparse
import json
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from .audio import RECOVERY_VERSION, recover, transcribe, trim_silent_words
from .batch import config, inference_settings
from .common import C, digest, read, save, trial_spec
from .ingest import parse
from .loops import clean_output
from .provenance import pcm_id
from .sync import evaluate, reflow, tokens


def validation_songs(root):
    manifest = [
        json.loads(s) for s in (root / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    dev = {row["group"] for row in manifest if row["split"] == "train"}
    val = {row["group"] for row in manifest if row["split"] == "validation"}
    songs = read(root / "songs.json")
    if (
        not val
        or val & dev
        or any(r["split"] == "test" and r["group"] in val for r in songs)
    ):
        raise ValueError("Expected disjoint validation groups")
    rows = [r for r in songs if r["group"] in val]
    if len(rows) != len(val) or {r["group"] for r in rows} != val:
        raise ValueError("Missing or ambiguous validation recordings")
    for row in rows:
        if any(
            Path(m["audio"]).parts[0] != row["id"]
            for m in manifest
            if m["group"] == row["group"]
        ):
            raise ValueError("Unexpected validation recording")
        pcm = pcm_id(root / row["id"] / "mix.wav")
        if any(m["mix_pcm"] != pcm for m in manifest if m["group"] == row["group"]):
            raise ValueError("Validation audio has changed")
        d = root / row["id"]
        if digest(d / "vocals.wav") != read(d / "alignment/complete.json")[0]:
            raise ValueError("Validation stem has changed")
    return rows


def measure(truth, predictions):
    a, b = tokens(truth), tokens(predictions)
    edits = Levenshtein.editops(a, b)
    result = evaluate(truth, predictions, C["tolerance"])
    for op in ["replace", "insert", "delete"]:
        result[op] = sum(edit.tag == op for edit in edits)
    return result


def current(path, identity, raw_digest=None):
    if not path.is_file():
        return False
    saved = read(path)
    if raw_digest is not None:
        prior, saved = saved
        if prior != raw_digest:
            return False
    saved[2] = inference_settings(saved[2])
    return saved == identity


def reusable_first_pass(source, identity):
    """Reuse model output only when audio, weights and first-pass settings match."""
    if not (source / "state.json").is_file() or not (source / "raw.json").is_file():
        return False
    recovery = source / "asr.state.json"
    if recovery.exists() and read(recovery)[0].split(":")[-1] != digest(
        source / "raw.json"
    ):
        return False
    prior = read(source / "state.json")
    if prior[:2] != identity[:2]:
        return False

    def first_pass(settings):
        cfg = inference_settings(settings)
        for key in (
            "retry_relative_db",
            "retry_break_seconds",
            "adapter",
            "output",
            "overlap",
            "chorus",
            "engine",
        ):
            cfg.pop(key, None)
        return cfg

    return first_pass(prior[2]) == first_pass(identity[2])


def decode(root, out, c, song, *, reuse=None):
    d = root / song["id"]
    wav = d / "vocals.wav"
    dest = out / str(c["beam"]) / song["id"]
    dest.mkdir(parents=True, exist_ok=True)
    identity = [
        digest(wav),
        digest(Path(c["adapter"])) if c["adapter"] else "",
        inference_settings(c),
    ]
    state = dest / "state.json"
    if not (dest / "raw.json").exists() or not current(state, identity):
        state.unlink(missing_ok=True)
        source = reuse / str(c["beam"]) / song["id"] if reuse else None
        if source and reusable_first_pass(source, identity):
            save(dest / "raw.json", read(source / "raw.json"))
        else:
            save(dest / "raw.json", transcribe(wav, c))
        save(state, identity)
        (dest / "asr.state.json").unlink(missing_ok=True)
    raw = read(dest / "raw.json")
    recovery = dest / "asr.state.json"
    key = [RECOVERY_VERSION + ":" + digest(dest / "raw.json"), identity]
    if not (dest / "asr.json").exists() or not current(recovery, identity, key[0]):
        save(dest / "asr.json", recover(wav, raw, c))
        save(recovery, key)
    hyp = read(dest / "asr.json")
    final = clean_output(wav, trim_silent_words(wav, hyp, c), c)
    if "overlap" in c:
        from .overlap import refine

        windows = reuse / str(c["beam"]) / song["id"] / "windows" if reuse else None
        final["lines"] = refine(wav, dest, final["lines"], c, reuse=windows)
    rows = reflow(final["lines"], c)
    if "chorus" in c:
        from .chorus import repair

        rows = repair(wav, rows, c["chorus"])
    save(dest / "lines.json", rows)
    if digest(d / "reference.txt") != song["reference_sha256"]:
        raise ValueError("Changed validation reference")
    truth = parse((d / "reference.txt").read_text(encoding="utf-8"))
    return {
        "id": song["id"],
        "language": song["language"],
        "raw": measure(truth, raw["lines"]),
        "final": measure(truth, rows),
    }


def run(root, name=None, pretrained=False):
    trial, settings = trial_spec(root, name)
    manifest_hash = digest(root / "manifest.jsonl")
    songs = validation_songs(root)
    out = trial / ("base-validation" if pretrained else "decoder-validation")
    weights = trial / "best.pt"
    adapter_hash = ""
    if not pretrained:
        if manifest_hash != digest(trial / "manifest.jsonl"):
            raise ValueError("Validation manifest differs from the training run")
        info = read(trial / "validation.json")
        adapter_hash = digest(weights)
        if (
            adapter_hash != info["adapter_sha256"]
            or info["model"] != settings["model"]
            or info.get("manifest_sha256", manifest_hash) != manifest_hash
        ):
            raise ValueError("Unverified model or changed training data")
    base = dict(
        config("" if pretrained else str(weights)),
        model=settings["model"],
        device=settings["device"],
        threads=settings["threads"],
    )
    report = []
    for beam in settings["beams"]:
        results = []
        for song in songs:
            print("validation", beam, song["language"], flush=True)
            item = decode(
                root, out, dict(base, beam=beam, language=song["language"]), song
            )
            results.append(item)
            print(item, flush=True)
        n = sum(r["final"]["reference_words"] for r in results)
        edits = sum(
            r["final"][op] for r in results for op in ("insert", "delete", "replace")
        )
        report.append(
            {
                "beam": beam,
                "words": n,
                "edits": edits,
                "wer": edits / n,
                "songs": results,
            }
        )
        save(
            out / "scores.json",
            {
                "model": settings["model"],
                "adapter_sha256": adapter_hash,
                "manifest_sha256": manifest_hash,
                "trials": report,
            },
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--trial", choices=sorted(C.get("trials", {})))
    parser.add_argument("--pretrained", action="store_true")
    args = parser.parse_args()
    run(Path(C["batch"]["output"]), args.trial, args.pretrained)
