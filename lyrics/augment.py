"""Add pitch-preserving tempo variants of training clips only."""

import subprocess
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from .common import digest, read, save


def duration(path):
    with wave.open(str(path), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (
            16000,
            1,
            2,
        ):
            raise ValueError("Expected a 16 kHz mono PCM16 training clip")
        return wav.getnframes() / wav.getframerate()


def variant(root, row, speed):
    src = Path(row["audio"])
    if row["split"] != "train" or len(src.parts) != 3 or src.parts[1] != "chunks":
        raise ValueError("Expected an original training clip")
    path = root / src
    if src.is_absolute() or ".." in src.parts or digest(path) != row["sha256"]:
        raise ValueError("Changed training clip")
    expected = duration(path) / speed
    if not 0 < expected <= 30:
        raise ValueError("Tempo would truncate training audio")
    folder = root / src.parts[0] / "augmented"
    folder.mkdir(exist_ok=True)
    dest = folder / f"{src.stem}-{row['sha256'][:16]}-{speed}.wav"
    state = dest.with_suffix(".json")
    inputs = [row["sha256"], speed]
    if state.exists():
        if not dest.is_file() or read(state) != [inputs, digest(dest)]:
            raise ValueError("Changed tempo variant")
    else:
        with TemporaryDirectory(dir=folder) as tmp:
            wav = Path(tmp) / "clip.wav"
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    str(path),
                    "-af",
                    f"atempo={speed}",
                    "-c:a",
                    "pcm_s16le",
                    str(wav),
                ],
                check=True,
            )
            actual = duration(wav)
            if not 0 < actual <= 30 or abs(actual - expected) > 0.1:
                raise ValueError("Unexpected augmented clip duration")
            wav.replace(dest)
            save(state, [inputs, digest(dest)])
    # start and end remain source coordinates. The learner reads the complete clip.
    return dict(
        row,
        audio=dest.relative_to(root).as_posix(),
        sha256=digest(dest),
        source_audio=row["audio"],
        speed=speed,
        clip_seconds=duration(dest),
    )


def extend(rows, root, speeds):
    if len(set(speeds)) != len(speeds) or any(
        not 0.5 <= s <= 2 or s == 1 for s in speeds
    ):
        raise ValueError("Expected distinct non-unit training speeds within [0.5, 2]")
    if any(
        row["split"] not in {"train", "validation"} or "source_audio" in row
        for row in rows
    ):
        raise ValueError("Expected unaugmented development clips")
    variants = [
        variant(root, row, speed)
        for row in rows
        if row["split"] == "train"
        for speed in speeds
    ]
    return [*rows, *variants]
