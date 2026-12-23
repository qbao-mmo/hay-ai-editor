"""Run the isolated vocal backend outside the embedded Qt runtime."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

PILOT_ID = "medium-lora"
ENGINE_LABELS = {
    "engine:vi": "Nhạc Việt · Nghe kỹ ở ba tốc độ",
    "engine:en": "Nhạc tiếng Anh · Nghe chồng đoạn",
    "engine:auto": "Tự chọn · Việt / Anh",
}


def venv_python(root):
    """Project interpreter: bin/python on macOS, Scripts/python.exe on Windows."""
    if os.name == "nt":
        return root / ".venv" / "Scripts" / "python.exe"
    return root / ".venv/bin/python"


def available_engines():
    if not os.environ.get("HAY_VOCALS"):
        return {}
    root = Path(os.environ["HAY_VOCALS"])
    try:
        config = tomllib.loads((root / "config.toml").read_text(encoding="utf-8"))
        if venv_python(root).is_file() and all(
            config["engines"][lang] in config["trials"] for lang in ("vi", "en")
        ):
            return ENGINE_LABELS.copy()
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def is_experiment(model):
    return isinstance(model, str) and (
        model == PILOT_ID
        or model in ENGINE_LABELS
        or re.fullmatch(r"trial:[A-Za-z0-9_-]+", model) is not None
    )


def available_trials():
    if not os.environ.get("HAY_VOCALS"):
        return {}
    root = Path(os.environ["HAY_VOCALS"])
    if not venv_python(root).is_file():
        return {}
    try:
        cfg = tomllib.loads((root / "config.toml").read_text(encoding="utf-8"))
        trials = root / Path(cfg["batch"]["output"]).expanduser() / "trials"
    except (OSError, KeyError, TypeError, ValueError):
        return {}
    labels = {}
    seen = set()
    for name, settings in cfg.get("trials", {}).items():
        key = "trial:" + name
        if not is_experiment(key) or settings.get("routed"):
            continue
        trial = trials / name
        try:
            info = json.loads((trial / "choice.json").read_text(encoding="utf-8"))
            if info["model"] != settings["model"]:
                continue
            winner = info["winner"]
            model = info["model"]
            if winner["tuned"]:
                with (trial / "best.pt").open("rb") as f:
                    if (
                        hashlib.file_digest(f, "sha256").hexdigest()
                        != winner["adapter_sha256"]
                    ):
                        continue
                model += " + LoRA"
            elif winner["adapter_sha256"]:
                continue
            if "controls" in info:
                signature = (
                    json.dumps(info["controls"], sort_keys=True),
                    winner["adapter_sha256"],
                )
                if signature in seen:
                    continue
                seen.add(signature)
            label = f"{model} · beam {winner['beam']} (thử nghiệm)"
            if "retry_relative_db" in settings:
                label = f"Giọng nhỏ · {model} · {settings['retry_relative_db']} dB"
            if "retry_break_seconds" in settings:
                label += f" · ngắt {settings['retry_break_seconds']:g} s"
            if "overlap" in settings:
                label = f"Nghe chồng đoạn · {model}"
            if label in labels.values():
                label += f" · {name}"
            labels[key] = label
        except (OSError, KeyError, TypeError, ValueError):
            continue
    return labels


def pilot_ready(model=PILOT_ID):
    if model in ENGINE_LABELS:
        return model in available_engines()
    if model != PILOT_ID:
        return model in available_trials()
    if not os.environ.get("HAY_VOCALS"):
        return False
    root = Path(os.environ["HAY_VOCALS"])
    try:
        cfg = tomllib.loads((root / "config.toml").read_text(encoding="utf-8"))
        trial = root / Path(cfg["batch"]["output"]).expanduser() / "backbone"
        info = json.loads((trial / "validation.json").read_text(encoding="utf-8"))
        with (trial / "best.pt").open("rb") as f:
            return (
                info["model"] == "medium"
                and hashlib.file_digest(f, "sha256").hexdigest()
                == info["adapter_sha256"]
                and venv_python(root).is_file()
            )
    except (OSError, KeyError, ValueError, TypeError):
        return False


def describe_stage(message):
    """Translate only known machine messages and keep file names out of the status bar."""
    fields = message.strip().split()
    match fields:
        case ["guided", n, total] if n.isdecimal() and total.isdecimal():
            return f"Đang căn lời đã cung cấp · Đoạn {n}/{total}"
        case ["guided-review", n, total] if n.isdecimal() and total.isdecimal():
            return f"Đã căn {total} câu · Cần nghe lại {n} câu"
        case ["engine", ("vi" | "en") as lang, _]:
            return ENGINE_LABELS["engine:" + lang]
        case ["tempo", "vi", factor] if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", factor):
            return f"Nhạc Việt · Đang nghe lại ở tốc độ {factor.replace('.', ',')}×"
        case ["overlap", ("vi" | "en"), start, _] if re.fullmatch(
            r"[0-9]+(?:\.[0-9]+)?", start
        ):
            minutes, seconds = divmod(int(start.split(".")[0]), 60)
            return f"Đang nghe chồng đoạn từ {minutes:02d}:{seconds:02d}"
        case _:
            return None


def run_backend(command, root, env, progress):
    with (
        tempfile.TemporaryFile() as errors,
        subprocess.Popen(
            command,
            cwd=root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=errors,
            text=True,
            encoding="utf-8",
            errors="replace",
        ) as child,
    ):
        for line in child.stdout:
            status = describe_stage(line)
            if progress and status:
                progress(status)
        if child.wait():
            errors.seek(max(0, errors.tell() - 8192))
            details = errors.read().decode("utf-8", errors="replace").strip()
            raise RuntimeError(
                details[-1800:] or f"Nhận diện dừng với mã {child.returncode}"
            )


def run(audio, base, model, language, formats, progress, *, original=None):
    if original and model not in ENGINE_LABELS:
        raise ValueError("Chọn bộ nhạc Việt, Anh hoặc tự chọn để căn lời.")
    root = Path(os.environ["HAY_VOCALS"])
    env = os.environ.copy()
    for key in ("PYTHONHOME", "PYTHONPATH", "PIP_TARGET"):
        env.pop(key, None)
    env.setdefault("PYTHONUTF8", "1")
    config = tomllib.loads((root / "config.toml").read_text(encoding="utf-8"))
    if is_experiment(model):
        if not pilot_ready(model):
            raise ValueError(
                "Thiếu cấu hình thử nghiệm hoặc trọng số đã xác minh. Hãy chọn medium."
            )
        batch = Path(config["batch"]["output"]).expanduser()
        if model in ENGINE_LABELS:
            language = model.split(":", 1)[1]
            output = batch / "engines" / language / "inference"
            options = ["--engine", language]
        elif model == PILOT_ID:
            output = batch / "backbone" / "inference"
            options = ["--pilot-backbone"]
        else:
            name = model.split(":", 1)[1]
            output = batch / "trials" / name / "inference"
            options = ["--trial", name]
        env.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    else:
        output = Path(config["output"]).expanduser()
        options = ["--model", model]
    command = [
        str(venv_python(root)),
        "-m",
        "lyrics",
        "align" if original else "infer",
        str(Path(audio).absolute()),
        *options,
        "--language",
        language or "auto",
    ]
    if progress:
        progress("Demucs đang tách giọng và Whisper đang nhận diện…")
    if original:
        with tempfile.TemporaryDirectory(prefix="hay-reference-") as temp:
            ref = Path(temp) / "reference.txt"
            ref.write_text(encoding="utf-8", newline="\n", data=original)
            reference_sha = hashlib.sha256(ref.read_bytes()).hexdigest()
            run_backend([*command, "--reference", str(ref)], root, env, progress)
    else:
        run_backend(command, root, env, progress)
    with open(audio, "rb") as f:
        key = hashlib.file_digest(f, "sha256").hexdigest()[:16]
    folder = root / output / key
    data = json.loads((folder / "timed.json").read_text(encoding="utf-8"))
    if not data["lines"]:
        raise ValueError("Không tìm thấy đoạn hát đủ rõ.")
    export = folder / "blind"
    if original:
        export = folder / "guided" / reference_sha
        info = json.loads((export / "complete.json").read_text(encoding="utf-8"))
        if info["kind"] != "reference-aligned" or info["inputs"][2] != reference_sha:
            raise ValueError("Bản căn lời chưa khớp với lời đã nhập.")
        warnings = []
        if info["review_lines"]:
            warnings.append(
                "Nghe lại mốc của các câu " + ", ".join(map(str, info["review_lines"]))
            )
        Path(base).parent.mkdir(parents=True, exist_ok=True)
        Path(str(base) + ".lyrics-info.json").write_text(
            json.dumps(
                dict(
                    info,
                    original_supplied=True,
                    original_preserved=True,
                    word_timestamps=True,
                    warnings=warnings,
                ),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
            newline="\n",
        )
    outputs = []
    for fmt in formats:
        if fmt not in ("lrc", "srt"):
            raise ValueError(fmt)
        target = Path(str(base) + "." + fmt)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(
            export / ("lyrics.words.lrc" if fmt == "lrc" else "lyrics.srt"),
            target,
        )
        outputs.append(target)
    return (
        outputs,
        len((export / "lyrics.txt").read_text(encoding="utf-8").splitlines()),
        None,
        data["language"],
    )
