"""Run the isolated vocal backend outside the embedded Qt runtime."""

import hashlib
import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

PILOT_ID = "medium-lora"


def pilot_ready():
    if not os.environ.get("HAY_VOCALS"):
        return False
    root = Path(os.environ["HAY_VOCALS"])
    try:
        cfg = tomllib.loads((root / "config.toml").read_text())
        trial = root / Path(cfg["batch"]["output"]).expanduser() / "backbone"
        info = json.loads((trial / "validation.json").read_text())
        with (trial / "best.pt").open("rb") as f:
            return (
                info["model"] == "medium"
                and hashlib.file_digest(f, "sha256").hexdigest()
                == info["adapter_sha256"]
                and (root / ".venv/bin/python").is_file()
            )
    except (OSError, KeyError, ValueError, TypeError):
        return False


def run(audio, base, model, language, formats, progress):
    root = Path(os.environ["HAY_VOCALS"])
    env = os.environ.copy()
    for key in ("PYTHONHOME", "PYTHONPATH", "PIP_TARGET"):
        env.pop(key, None)
    config = tomllib.loads((root / "config.toml").read_text())
    if model == PILOT_ID:
        if not pilot_ready():
            raise ValueError(
                "Thiếu checkpoint Medium + LoRA đã xác minh. Chọn medium để dùng bản gốc."
            )
        output = Path(config["batch"]["output"]).expanduser() / "backbone" / "inference"
        options = ["--pilot-backbone"]
        env.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    else:
        output = Path(config["output"]).expanduser()
        options = ["--model", model]
    command = [
        str(root / ".venv/bin/python"),
        "-m",
        "lyrics",
        "infer",
        str(Path(audio).absolute()),
        *options,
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
    folder = root / output / key
    data = json.loads((folder / "timed.json").read_text())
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
