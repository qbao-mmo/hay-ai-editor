"""Score an existing listening folder without running ASR."""

import argparse
import json
import wave
from pathlib import Path

from .common import C, digest
from .export_check import inspect
from .ingest import parse, read_lyrics
from .sync import evaluate


def score(folder, reference):
    if (folder / "alignment.json").exists() or folder.parent.name == "guided":
        raise ValueError("Cannot score supplied lyrics as blind recognition")
    with wave.open(str(folder / "mix.wav")) as wav:
        duration = wav.getnframes() / wav.getframerate()
    hyp = inspect(folder, duration)
    truth = parse(read_lyrics(reference))
    times = [r["start"] for r in truth]
    if (
        not times
        or any(t is None or not 0 <= t < duration for t in times)
        or len(set(times)) != len(times)
    ):
        raise ValueError("Supply unique line timestamps inside the recording")
    if any(
        digest(reference) == digest(folder / f"lyrics.{ext}")
        for ext in ("lrc", "words.lrc")
    ):
        raise ValueError("Cannot use the exported prediction as its own reference")
    return dict(
        evaluate(truth, hyp, C["tolerance"]),
        reference_sha256=digest(reference),
        mix_sha256=digest(folder / "mix.wav"),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    print(json.dumps(score(args.folder, args.reference), indent=2))
