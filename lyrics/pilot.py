"""Fit the pilot on development audio only, and evaluate held-out full recordings."""

import argparse
import json
from pathlib import Path

from .common import C, digest, read, save
from .ingest import parse
from .provenance import group_id, pcm_id
from .sync import evaluate, tokens


def fit(root, t):
    from .train import train

    settings = dict(C["train"])
    for key in settings.keys() & t.keys():
        settings[key] = t[key]
    train(
        dict(
            C, model=t["model"], threads=t["threads"], output=str(root), train=settings
        )
    )


def compare(root, t):
    import torch

    state = torch.load(root / "best.pt", map_location="cpu", weights_only=True)
    dev = state["development"]
    recordings = set(dev["recordings"])
    known = set(dev["mix_pcm"]) | set(dev["chunks"])
    rows = []
    for song in read(root / "songs.json"):
        if song["split"] != "test":
            continue
        d = root / song["id"]
        pcm = pcm_id(d / "mix.wav")
        if (
            song["id"] in recordings
            or pcm in known
            or group_id(song["group"]) in dev["groups"]
        ):
            raise ValueError("Overlapping evaluation")
        recordings.add(song["id"])
        known.add(pcm)
        if digest(d / "reference.txt") != song["reference_sha256"]:
            raise ValueError("Changed reference")
        truth = parse((d / "reference.txt").read_text())
        result = {
            "id": song["id"],
            "language": song["language"],
            "characters": len("".join(tokens(truth))),
        }
        controls = []
        for name in ["base", "candidate"]:
            vocal, settings, adapter = read(d / name / "complete.json")
            if (
                vocal != digest(d / "vocals.wav")
                or settings["model"] != state["model"]
                or adapter != (digest(root / "best.pt") if name == "candidate" else "")
            ):
                raise ValueError("Stale predictions")
            for key in ("adapter", "batch"):
                settings.pop(key, None)
            controls.append(settings)
            result[name] = evaluate(
                truth, read(d / name / "asr.json")["lines"], C["tolerance"]
            )
        if controls[0] != controls[1]:
            raise ValueError("Mismatched inference parameters")
        result["review"] = (
            min(result[k]["wer"] for k in ("base", "candidate")) > t["max_pair_wer"]
        )
        rows.append(result)
    if not rows:
        raise ValueError("No held-out recordings")
    overall = {}
    for model in ["base", "candidate"]:
        total = sum(r[model]["reference_words"] for r in rows)
        overall[model] = {
            "wer": sum(r[model]["wer"] * r[model]["reference_words"] for r in rows)
            / total,
            "cer": sum(r[model]["cer"] * r["characters"] for r in rows)
            / sum(r["characters"] for r in rows),
            "words": total,
        }
    report = {
        "songs": rows,
        "overall": overall,
        "adapter_sha256": digest(root / "best.pt"),
    }
    save(root / "evaluation.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["fit", "compare"])
    args = p.parse_args()
    t = C["batch"]
    (fit if args.action == "fit" else compare)(Path(t["output"]), t)
