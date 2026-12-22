"""Independent Vietnamese and English singing recognition profiles."""

from pathlib import Path

from .common import C, trial_spec
from .trial import settings_for

LANGUAGES = ("vi", "en")


def profile(lang, config=C, *, profiles=None):
    if lang not in LANGUAGES:
        raise ValueError("Expected vi or en")
    name = (config["engines"] if profiles is None else profiles)[lang]
    trial, spec = trial_spec(Path(config["batch"]["output"]), name)
    if spec.get("profile_language", lang) != lang:
        raise ValueError("Profile and language disagree")
    # Portable profiles use the original weights. They also work on a clean
    # installation without validation recordings or local training checkpoints.
    cfg = settings_for(trial, spec, False, 1)
    return dict(
        cfg,
        language=lang,
        separator_device=config["device"],
        chorus=config["engines"]["chorus"],
    )


def engine_config(engine, lang=None, *, profiles=None):
    if engine not in (*LANGUAGES, "auto"):
        raise ValueError("Unknown engine")
    if lang not in (*LANGUAGES, None, "auto"):
        raise ValueError("This engine supports vi and en only")
    if engine != "auto" and lang not in (engine, None, "auto"):
        raise ValueError("Engine and language disagree")
    selected = engine if engine != "auto" else lang or "auto"
    cfg = profile("vi" if selected == "auto" else selected, profiles=profiles)
    if profiles is not None:
        cfg["engine_profiles"] = profiles
    out = Path(C["batch"]["output"]) / "engines" / engine / "inference"
    return dict(cfg, engine=engine, language=selected, output=str(out))


def route(cfg, language):
    if language not in LANGUAGES:
        raise ValueError("Chưa xác định ngôn ngữ. Chọn nhạc Việt hoặc nhạc Anh.")
    return dict(
        profile(language, profiles=cfg.get("engine_profiles")),
        output=cfg["output"],
        engine=cfg["engine"],
    )
