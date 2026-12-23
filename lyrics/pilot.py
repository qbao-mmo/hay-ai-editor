"""Fit the pilot on development audio only, and evaluate held-out full recordings."""

import argparse
import json
from pathlib import Path

from .batch import inference_settings, predict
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


def compare(root, t, selected=False, *, backbone=False):
    import torch

    trial = root / "backbone" if backbone else root
    weights = trial / ("selected.pt" if selected else "best.pt")
    state = torch.load(weights, map_location="cpu", weights_only=True)
    dev = state["development"]
    recordings = set(dev["recordings"])
    groups = set(dev["groups"])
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
            or group_id(song["group"]) in groups
        ):
            raise ValueError("Overlapping evaluation")
        recordings.add(song["id"])
        groups.add(group_id(song["group"]))
        known.add(pcm)
        if digest(d / "reference.txt") != song["reference_sha256"]:
            raise ValueError("Changed reference")
        truth = parse((d / "reference.txt").read_text(encoding="utf-8"))
        result = {
            "id": song["id"],
            "language": song["language"],
            "characters": len("".join(tokens(truth))),
        }
        controls = []
        for name in ["base", "candidate"]:
            path = (
                trial
                / song["id"]
                / ("selected" if selected and name == "candidate" else name)
            )
            vocal, settings, adapter = read(path / "complete.json")
            if (
                vocal != digest(d / "vocals.wav")
                or settings["model"] != state["model"]
                or settings["language"] != song["language"]
                or adapter != (digest(weights) if name == "candidate" else "")
            ):
                raise ValueError("Stale predictions")
            settings.pop("adapter", None)
            controls.append(inference_settings(settings))
            result[name] = evaluate(
                truth, read(path / "asr.json")["lines"], C["tolerance"]
            )
            exported = parse((path / "lyrics.txt").read_text(encoding="utf-8"))
            output_score = evaluate(truth, exported, C["tolerance"])
            result[name]["export_wer"] = output_score["wer"]
            result[name]["export_cer"] = output_score["cer"]
            result[name]["export_matches_asr"] = tokens(exported) == tokens(
                read(path / "asr.json")["lines"]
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
            "export_wer": sum(
                r[model]["export_wer"] * r[model]["reference_words"] for r in rows
            )
            / total,
            "export_cer": sum(r[model]["export_cer"] * r["characters"] for r in rows)
            / sum(r["characters"] for r in rows),
            "words": total,
        }
    report = {
        "songs": rows,
        "overall": overall,
        "adapter_sha256": digest(weights),
    }
    save(
        trial / ("selected-evaluation.json" if selected else "evaluation.json"), report
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["fit", "compare", "selected", "backbone"])
    args = p.parse_args()
    t = C["batch"]
    if args.action == "fit":
        fit(Path(t["output"]), t)
    elif args.action == "backbone":
        root = Path(t["output"])
        validation = read(root / "backbone/validation.json")
        if (
            validation["model"] != C["model"]
            or digest(root / "backbone/best.pt") != validation["adapter_sha256"]
        ):
            raise ValueError("Unverified backbone checkpoint")
        for kind in ("base", "candidate"):
            predict(root, kind, backbone=True)
        compare(root, t, backbone=True)
    else:
        compare(Path(t["output"]), t, selected=args.action == "selected")
