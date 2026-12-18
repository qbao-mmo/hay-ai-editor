"""Run the isolated vocal backend outside the embedded Qt runtime."""

import hashlib
import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path


def run(audio, base, model, language, formats, progress):
    root = Path(os.environ["HAY_VOCALS"])
    env = os.environ.copy()
    for key in ("PYTHONHOME", "PYTHONPATH", "PIP_TARGET"):
        env.pop(key, None)
    command = [
        str(root / ".venv/bin/python"),
        "-m",
        "lyrics",
        "infer",
        str(Path(audio).absolute()),
        "--model",
        model,
        "--language",
        language or "auto",
    ]
    if progress:
        progress("Demucs đang tách giọng và Whisper đang nhận diện…")
    result = subprocess.run(
        command, check=False, cwd=root, env=env, capture_output=True, text=True
    )
    if result.returncode:
        raise RuntimeError(result.stderr[-1800:])
    with open(audio, "rb") as f:
        key = hashlib.file_digest(f, "sha256").hexdigest()[:16]
    folder = (
        root
        / Path(tomllib.loads((root / "config.toml").read_text())["output"]).expanduser()
        / key
    )
    data = json.loads((folder / "asr.json").read_text())
    if not data["lines"]:
        raise ValueError("Không tìm thấy đoạn hát đủ rõ.")
    outputs = []
    for fmt in formats:
        if fmt not in ("lrc", "srt"):
            raise ValueError(fmt)
        target = Path(str(base) + "." + fmt)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(
            folder / "blind" / ("lyrics.words.lrc" if fmt == "lrc" else "lyrics.srt"),
            target,
        )
        outputs.append(target)
    return (
        outputs,
        len((folder / "blind" / "lyrics.txt").read_text().splitlines()),
        None,
        data["language"],
    )
