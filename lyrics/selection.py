"""Select learning rate on development clips only, before opening test reports."""

import argparse
import json
import shutil
from pathlib import Path

from .common import C, digest, read, save, trial_spec
from .metal import mapped_enabled
from .pilot import fit
from .provenance import membership
from .sync import evaluate


def baseline(root, t):
    import torch
    import whisper

    from .ingest import norm
    from .metal import load

    torch.set_num_threads(t["threads"])
    model = load(t["model"], t["device"], lean=False)
    scores = []
    with torch.no_grad():
        for s in (root / "manifest.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(s)
            if row["split"] != "validation":
                continue
            audio = whisper.load_audio(str(root / row["audio"]))
            mel = whisper.log_mel_spectrogram(
                whisper.pad_or_trim(audio), n_mels=model.dims.n_mels
            ).to(model.device)
            options = whisper.DecodingOptions(
                language=row["language"], without_timestamps=True, fp16=False
            )
            pred = whisper.decode(model, mel, options).text
            scores.append(
                evaluate(
                    [{"text": row["text"], "start": None}],
                    [{"text": norm(pred)}],
                    C["tolerance"],
                )
            )
    return {k: sum(r[k] for r in scores) / len(scores) for k in ("wer", "cer")}


def prepare(root, alt):
    """Share only development chunks with the new trial directory."""
    alt.mkdir(exist_ok=True, parents=True)
    manifest = root / "manifest.jsonl"
    target = alt / "manifest.jsonl"
    if target.exists() and digest(manifest) != digest(target):
        raise ValueError("Use a fresh trial directory for new data")
    for line in manifest.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        chunk = Path(row["audio"])
        if (
            row["split"] not in {"train", "validation"}
            or chunk.is_absolute()
            or ".." in chunk.parts
            or len(chunk.parts) != 3
            or chunk.parts[1] != "chunks"
        ):
            raise ValueError("Expected development chunks only")
        src, dst = root / chunk.parent, alt / chunk.parent
        if not dst.exists():
            dst.parent.mkdir(exist_ok=True)
            dst.symlink_to(src.resolve(), target_is_directory=True)
    shutil.copyfile(manifest, target)


def backbone_trial(root, name=None):
    alt, settings = trial_spec(root, name)
    prepare(root, alt)
    manifest = alt / "manifest.jsonl"
    membership([json.loads(s) for s in manifest.read_text(encoding="utf-8").splitlines()], alt)
    cache = alt / "baseline.json"
    identity = [
        digest(manifest),
        settings["model"],
        settings["device"],
        mapped_enabled(settings["model"], settings["device"]),
    ]
    previous = read(cache) if cache.exists() else {}
    if previous.get("inputs") == identity:
        base = previous["score"]
    else:
        base = baseline(alt, settings)
        save(cache, {"inputs": identity, "score": base})
        if settings["device"] == "mps":
            import gc

            import torch

            gc.collect()
            torch.mps.empty_cache()
    print("validation base", base, flush=True)
    fit(alt, settings)
    history = read(alt / "history.json")
    epoch = min(range(len(history)), key=lambda i: history[i]["wer"])
    score = history[epoch]["wer"]
    report = {
        "model": settings["model"],
        "manifest_sha256": digest(alt / "manifest.jsonl"),
        "lr": settings["lr"],
        "base": base,
        "history": history,
        "epoch": epoch + 1,
        "wer": score,
        "better_than_base": score < base["wer"],
        "adapter_sha256": digest(alt / "best.pt"),
    }
    save(alt / "validation.json", report)
    print(report)


def select(root, t):
    alt = root / "conservative"
    prepare(root, alt)
    # Resume or validate the primary run before comparing trials.
    fit(root, t)
    base = baseline(root, t)
    print("validation base", base, flush=True)
    fit(alt, dict(t, lr=t["second_lr"]))
    trials = [read(root / "history.json"), read(alt / "history.json")]
    best = min(
        (r["wer"], i, epoch + 1)
        for i, history in enumerate(trials)
        for epoch, r in enumerate(history)
    )
    path = [root, alt][best[1]] / "best.pt"
    shutil.copyfile(path, root / "selected.pt")
    report = {
        "base": base,
        "adapter_sha256": digest(path),
        "model": t["model"],
        "histories": trials,
        "lr": [t["lr"], t["second_lr"]][best[1]],
        "epoch": best[2],
        "wer": best[0],
        "better_than_base": best[0] < base["wer"],
    }
    save(root / "validation.json", report)
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--backbone", action="store_true")
    group.add_argument("--trial", choices=sorted(C.get("trials", {})))
    args = parser.parse_args()
    root = Path(C["batch"]["output"])
    if args.backbone or args.trial:
        backbone_trial(root, args.trial)
    else:
        select(root, C["batch"])
