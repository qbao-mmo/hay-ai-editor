"""Additional vocal-only decodes for soft passages at different singing speeds."""

import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .audio import decode, transcribe
from .common import digest, read, save
from .ct2 import tags

RATE = 16000
VERSION = "tempo-1"


def level(x, opts):
    """Smooth bounded gain between RMS frames, without lifting quiet backing noise."""
    hop = round(RATE * opts["frame_seconds"])
    if hop < 1 or opts["max_gain_db"] < 0 or opts["floor_db"] >= opts["target_db"]:
        raise ValueError("Invalid gain parameters")
    if not len(x):
        return x.copy()
    starts = np.arange(0, len(x), hop)
    ends = np.minimum(starts + hop, len(x))
    rms = np.sqrt(np.add.reduceat(x.astype(np.float64) ** 2, starts) / (ends - starts))
    db = 20 * np.log10(np.maximum(rms, 1e-9))
    gain = np.minimum(opts["max_gain_db"], np.maximum(0, opts["target_db"] - db))
    gain[db < opts["floor_db"]] = 0
    # Limit the frame gain to avoid clipping consonants.
    peak = np.maximum.reduceat(np.abs(x), starts)
    ratio = np.minimum(10 ** (gain / 20), 1 / np.maximum(peak, 1e-9))
    envelope = np.interp(np.arange(len(x)), (starts + ends - 1) / 2, ratio)
    return np.clip(x * envelope, -1, 1).astype("<f4")


def original_times(lines, factor, duration):
    rows = []
    for row in lines:
        words = [
            dict(w, start=w["start"] * factor, end=min(duration, w["end"] * factor))
            for w in row["words"]
            if 0 <= w["start"] * factor < duration
        ]
        if words and words[-1]["end"] > words[0]["start"]:
            rows.append(
                dict(
                    row,
                    words=words,
                    start=words[0]["start"],
                    end=words[-1]["end"],
                    text=" ".join(w["word"].strip() for w in words),
                )
            )
    return rows


def views(wav, folder, c):
    """No reference or transcript is supplied to the alternative decoder."""
    opts = c["overlap"]["tempo"]
    speeds = opts["speeds"]
    if (
        not speeds
        or len(speeds) != len(set(speeds))
        or any(not 0.5 <= s <= 2 for s in speeds)
    ):
        raise ValueError("Expected distinct tempo factors between 0.5 and 2")
    folder.mkdir(parents=True, exist_ok=True)
    source = None
    controls = {
        k: c[k]
        for k in (
            "model",
            "language",
            "beam",
            "device",
            "min_db",
            "min_probability",
            "promo",
            "max_silence",
            "silence_gap",
        )
    }
    if tags(c):
        controls["backend"] = tags(c)
    gain = {
        k: opts[k] for k in ("frame_seconds", "target_db", "floor_db", "max_gain_db")
    }
    signature = [
        VERSION,
        digest(wav),
        digest(Path(c["adapter"])) if c.get("adapter") else "",
        controls,
        gain,
    ]
    for speed in speeds:
        path = folder / f"tempo-{speed}.json"
        inputs = [*signature, speed]
        if path.is_file():
            prior = read(path)
            if prior["inputs"] == inputs:
                yield prior["view"]
                continue
        if source is None:
            source = level(decode(wav, RATE, 1)[0], opts)
        print("tempo", c["language"], speed, flush=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            dest = Path(tmp) / "audio.wav"
            command = [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "f32le",
                "-ar",
                str(RATE),
                "-ac",
                "1",
                "-i",
                "-",
            ]
            if speed != 1:
                command.extend(["-af", f"atempo={speed}"])
            subprocess.run([*command, str(dest)], input=source.tobytes(), check=True)
            raw = transcribe(dest, c)
        view = {
            "segments": original_times(raw["lines"], speed, len(source) / RATE),
            "speed": speed,
        }
        save(path, {"inputs": inputs, "view": view})
        yield view
