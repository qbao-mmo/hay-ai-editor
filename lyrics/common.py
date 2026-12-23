import hashlib
import json
import os
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def merge(base, extra):
    """Overlay nested tables so a machine file only lists what differs."""
    out = dict(base)
    for k, v in extra.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_config(root=ROOT):
    cfg = tomllib.loads(root.joinpath("config.toml").read_text(encoding="utf-8"))
    # config.local.toml is per machine and never committed. The shared file
    # keeps the Apple Silicon settings; Windows or CUDA hosts override them.
    local = root / "config.local.toml"
    if local.is_file() and not os.environ.get("HAY_IGNORE_LOCAL_CONFIG"):
        cfg = merge(cfg, tomllib.loads(local.read_text(encoding="utf-8")))
    return cfg


C = load_config()


def save(p, data):
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    tmp.write_text(encoding="utf-8", newline="\n", data=
        data
        if isinstance(data, str)
        else json.dumps(data, ensure_ascii=False, indent=2, default=float)
    )
    tmp.replace(p)


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def trial_spec(root, name=None):
    """Keep new validation-only experiments separate from the editor checkpoint."""
    settings = dict(
        C["batch"],
        model=C["model"],
        lr=C["batch"]["second_lr"],
        beams=C["validation_decode"]["beams"],
    )
    if name is None:
        return root / "backbone", settings
    if (
        name not in C.get("trials", {})
        or not name.replace("-", "").replace("_", "").isalnum()
    ):
        raise ValueError("Unknown trial name")
    settings.update(C["trials"][name])
    return root / "trials" / name, settings
