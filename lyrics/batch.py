"""Resumable, reference-free transcription for the bilingual pilot."""

import argparse
from pathlib import Path

from .audio import recover, transcribe, trim_silent_words
from .common import C, digest, read, save
from .loops import repair
from .sync import export, reflow


def config(adapter=""):
    t = C["batch"]
    return dict(
        C,
        model=t["model"],
        device=t["device"],
        threads=t["threads"],
        beam=1,
        adapter=adapter,
    )


def predict(root, kind, wait=False):
    import time

    rows = read(root / "songs.json")
    c = config(str(root / "best.pt") if kind == "candidate" else "")
    for row in rows:
        if (row["split"] == "test") != (kind in ("base", "candidate")):
            continue
        d = root / row["id"]
        wav = d / "vocals.wav"
        start = time.monotonic()
        while wait and not wav.exists() and time.monotonic() - start < 900:
            time.sleep(4)
        if not wav.exists():
            raise FileNotFoundError(wav)
        settings = dict(c, language=row["language"])
        dest = d / kind
        dest.mkdir(exist_ok=True)
        signature = [
            digest(wav),
            settings,
            digest(Path(c["adapter"])) if c["adapter"] else "",
        ]
        if (dest / "complete.json").exists() and read(
            dest / "complete.json"
        ) == signature:
            continue
        print("transcribing", kind, row["id"], flush=True)
        raw = transcribe(wav, settings)
        save(dest / "raw.json", raw)
        initial = trim_silent_words(wav, recover(wav, raw, settings), settings)
        save(dest / "unfiltered.json", initial)
        result = repair(wav, initial, settings)
        save(dest / "asr.json", result)
        export(dest, reflow(result["lines"], settings))
        save(dest / "complete.json", signature)
        print("done", row["id"], len(result["lines"]), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=["alignment", "base", "candidate"])
    p.add_argument("--wait", action="store_true")
    args = p.parse_args()
    predict(Path(C["batch"]["output"]), args.kind, args.wait)
