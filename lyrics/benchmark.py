"""Run blind, song-disjoint evaluation against reviewed references."""

import argparse

from .__main__ import process
from .common import C, Path, digest, json, read, save
from .export_check import check
from .ingest import norm, parse
from .provenance import group_id, membership, pcm_id
from .sync import evaluate, tokens


def benchmark(index, c):
    root = Path(c["output"]).expanduser()
    manifest = root / "manifest.jsonl"

    def records(path):
        return [json.loads(s) for s in path.read_text().splitlines() if s.strip()]

    previous = records(manifest) if manifest.exists() else []
    dev = membership(previous)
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
    results = []
    for item in records(index):
        audio = index.parent / item["audio"]
        group = norm(item["group"])
        key = digest(audio)[:16]
        if not group or group_id(group) in groups or key in known:
            raise ValueError(f"Empty or overlapping recording/group: {group}")
        groups.add(group_id(group))
        known.add(key)
        truth = parse(
            (index.parent / item["reference"]).read_text(encoding="utf-8-sig")
        )
        if not truth:
            raise ValueError("Missing reference")
        folder = process(
            audio,
            "infer",
            False,
            dict(
                c,
                output=str(root / "evaluation"),
                language=item.get("language", c["language"]),
            ),
        )
        fingerprint = pcm_id(folder / "mix.wav")
        if fingerprint in seen_pcm:
            raise ValueError("Duplicate audio in evaluation")
        seen_pcm.add(fingerprint)
        hyp = check(folder / "blind", folder / "mix.wav")
        record = evaluate(truth, hyp, c["tolerance"])
        record["matches_timed_text"] = tokens(hyp) == tokens(
            read(folder / "timed.json")["lines"]
        )
        record.update(
            group=group, recording=key, characters=len("".join(tokens(truth)))
        )
        results.append(record)
    if not results:
        raise ValueError("No test recordings")
    summary = {}
    for metric, weight in [
        ("wer", "reference_words"),
        ("cer", "characters"),
        ("line_hits", "reference_lines"),
    ]:
        n = sum(r.get(weight, 0) for r in results)
        if n:
            summary[metric] = (
                sum(r.get(metric, 0) * r.get(weight, 0) for r in results) / n
            )
    summary["word_score"] = 1.0 - summary["wer"]
    summary["all_words_correct"] = all(r["wer"] == 0 for r in results)
    summary["exact_songs"] = sum(r["wer"] == 0 for r in results)
    summary["total_songs"] = len(results)
    save(
        root / "benchmark.json",
        {
            "summary": summary,
            "prediction_source": "verified_exports",
            "songs": results,
            "model": c["model"],
            "adapter": Path(c["adapter"]).name,
            "adapter_sha256": digest(Path(c["adapter"])) if c["adapter"] else None,
            "index_sha256": digest(index),
            "tolerance_seconds": c["tolerance"],
        },
    )
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("index", type=Path)
    benchmark(parser.parse_args().index, C)
