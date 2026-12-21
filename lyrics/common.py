import hashlib
import json
import os
import tomllib
from pathlib import Path

C = tomllib.loads(
    Path(__file__).resolve().parents[1].joinpath("config.toml").read_text()
)


def save(p, data):
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    tmp.write_text(
        data
        if isinstance(data, str)
        else json.dumps(data, ensure_ascii=False, indent=2, default=float)
    )
    tmp.replace(p)


def read(p):
    return json.loads(p.read_text())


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
