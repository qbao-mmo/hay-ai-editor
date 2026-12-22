"""Resumable, reference-free transcription for the bilingual pilot."""

import argparse
from pathlib import Path

from .audio import RECOVERY_VERSION, recover, transcribe, trim_silent_words
from .common import C, digest, read, save
from .loops import REPAIR_VERSION, repair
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


def inference_settings(c):
    # Pilot scores use the original decoder output, before display formatting.
    out = {
        k: v
        for k, v in c.items()
        if k
        not in (
            "metal",
            "specialists",
            "augmentation",
            "engines",
            "trials",
            "train",
            "reference",
            "output_filter",
            "recheck",
            "review",
            "validation_decode",
        )
    }
    if (
        "metal" in c
        and c["device"] == "mps"
        and c["model"] in c["metal"]["mapped_models"]
    ):
        out["mapped_weights"] = True
    out["batch"] = {
        k: c["batch"][k]
        for k in ("loop_min_words", "loop_max_diversity", "retry_window")
    }
    return out


def predict(root, kind, wait=False, *, backbone=False):
    import time

    rows = read(root / "songs.json")
    weights = {"selected": "selected.pt", "candidate": "best.pt"}
    trial = root / "backbone" if backbone else root
    c = config(str(trial / weights[kind]) if kind in weights else "")
    if backbone:
        c["model"] = C["model"]
    for row in rows:
        if (row["split"] == "test") != (kind in ("base", "candidate", "selected")):
            continue
        d = root / row["id"]
        wav = d / "vocals.wav"
        start = time.monotonic()
        while wait and not wav.exists() and time.monotonic() - start < 900:
            time.sleep(4)
        if not wav.exists():
            raise FileNotFoundError(wav)
        settings = inference_settings(dict(c, language=row["language"]))
        dest = trial / row["id"] / kind
        dest.mkdir(parents=True, exist_ok=True)
        signature = [
            digest(wav),
            settings,
            digest(Path(c["adapter"])) if c["adapter"] else "",
        ]
        complete = dest / "complete.json"
        raw_file = dest / "raw.json"
        first = dest / "first_pass.state.json"
        version = dest / "recovery.state.json"
        versions = [
            RECOVERY_VERSION,
            REPAIR_VERSION,
            c["output_filter"]["phrase_min_rate"],
        ]
        reuse = False
        if first.is_file() and raw_file.is_file():
            reuse = read(first) == [signature, digest(raw_file)]
        if complete.is_file() and raw_file.is_file():
            cached = read(complete)
            cached[1] = inference_settings(cached[1])
            if cached == signature:
                if not first.exists():
                    reuse = True  # Migrate complete runs predating first-pass state.
                if (
                    reuse
                    and version.is_file()
                    and read(version) == versions
                    and all(
                        (dest / name).is_file()
                        for name in (
                            "asr.json",
                            "unfiltered.json",
                            "lyrics.lrc",
                            "lyrics.words.lrc",
                            "lyrics.srt",
                            "lyrics.txt",
                        )
                    )
                ):
                    continue
        complete.unlink(missing_ok=True)
        print("transcribing", kind, row["id"], flush=True)
        if reuse:
            raw = read(raw_file)
        else:
            raw = transcribe(wav, settings)
            save(raw_file, raw)
        save(first, [signature, digest(raw_file)])
        initial = trim_silent_words(wav, recover(wav, raw, settings), settings)
        save(dest / "unfiltered.json", initial)
        result = repair(wav, initial, dict(settings, output_filter=c["output_filter"]))
        save(dest / "asr.json", result)
        export(dest, reflow(result["lines"], settings))
        save(version, versions)
        save(complete, signature)
        print("done", row["id"], len(result["lines"]), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=["alignment", "base", "candidate", "selected"])
    p.add_argument("--wait", action="store_true")
    args = p.parse_args()
    predict(Path(C["batch"]["output"]), args.kind, args.wait)
