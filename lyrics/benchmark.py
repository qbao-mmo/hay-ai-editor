"""Run blind, song-disjoint evaluation against reviewed references."""

import argparse

from .__main__ import process
from .common import C, Path, digest, json, read, save
from .ingest import norm, parse
from .sync import evaluate, tokens


def benchmark(index, c):
    root = Path(c["output"]).expanduser()
    manifest = root / "manifest.jsonl"

    def records(path):
        return [json.loads(s) for s in path.read_text().splitlines() if s.strip()]

    previous = records(manifest) if manifest.exists() else []
    groups = {norm(row["group"]) for row in previous}
    known = {Path(row["audio"]).parts[0] for row in previous}
    results = []
    for item in records(index):
        audio = index.parent / item["audio"]
        group = norm(item["group"])
        key = digest(audio)[:16]
        if not group or group in groups or key in known:
            raise ValueError(f"Empty or overlapping recording/group: {group}")
        known.add(key)
        truth = parse(
            (index.parent / item["reference"]).read_text(encoding="utf-8-sig")
        )
        if not truth:
            raise ValueError("Missing reference")
        folder = process(
            audio, "infer", False, dict(c, language=item.get("language", "auto"))
        )
        hyp = read(folder / "timed.json")["lines"]
        record = evaluate(truth, hyp, c["tolerance"])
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
            "songs": results,
            "model": c["model"],
            "adapter": c["adapter"],
        },
    )
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("index", type=Path)
    benchmark(parser.parse_args().index, C)
