"""Validate each language before opening the previously held-out recordings."""

from .chorus import repair
from .common import C, digest, read, save, trial_spec
from .decoder_eval import decode, validation_songs
from .engines import LANGUAGES, engine_config, profile
from .selection import prepare
from .trial import controls, selected_config, settings_for, verify_lines


def frozen_routes(profiles=None):
    return {lang: controls(profile(lang, profiles=profiles)) for lang in LANGUAGES}


def check_routes(choice, profiles=None):
    expected = (
        profiles if profiles is not None else {k: C["engines"][k] for k in LANGUAGES}
    )
    if choice["routes"] != frozen_routes(expected) or choice["profiles"] != expected:
        raise ValueError("Language routes changed after validation")
    return engine_config("auto", profiles=expected)


def inputs(root, lang, candidates, group):
    for name in candidates:
        base, settings = trial_spec(root, name)
        if "profile_language" in settings:
            if settings["profile_language"] != lang:
                continue
            source, _ = trial_spec(root, settings["source"])
            cfg = dict(settings_for(base, settings, False, 1), language=lang)
            for song in group:
                decode(
                    root,
                    base / "base-validation",
                    cfg,
                    song,
                    reuse=source / "base-validation",
                )
            yield name, base / "base-validation" / "1", cfg["model"], ""
            continue
        cfg = selected_config(root, name)
        if cfg["adapter"] or cfg["beam"] != 1:
            raise ValueError("Unexpected baseline adapter or beam")
        if read(base / "choice.json")["manifest_sha256"] != digest(
            root / "manifest.jsonl"
        ):
            raise ValueError("Development data changed")
        yield name, base / "base-validation" / "1", cfg["model"], ""
    spec = C["specialists"][lang]
    dest = root / "specialists" / lang / spec["model"]
    for action in ["base", "lora"] if lang == "en" else ["lora"]:
        scores = read(dest / action / "scores.json")
        if scores["manifest_sha256"] != digest(root / "manifest.jsonl"):
            raise ValueError("Specialist development data changed")
        yield (
            "specialist-" + action,
            dest / action / "1",
            spec["model"],
            digest(dest / "best.pt") if action == "lora" else "",
        )


def count(metrics):
    return sum(metrics[k] for k in ("replace", "insert", "delete"))


def freeze_routes(root, name):
    trial, spec = trial_spec(root, name)
    songs = validation_songs(root)
    prepare(root, trial)
    profiles = {}
    expected = spec.get("profiles", C["engines"])
    comparison = {}
    winners = []
    for lang in LANGUAGES:
        group = [s for s in songs if s["language"] == lang]
        if not group:
            raise ValueError("Missing validation language")
        options = []
        for key, path, model, adapter in inputs(root, lang, spec["candidates"], group):
            for chorus in (False, True):
                results = []
                for song in group:
                    folder = path / song["id"]
                    stem = root / song["id"] / "vocals.wav"
                    audio, weight, settings = read(folder / "state.json")
                    if (
                        audio != digest(stem)
                        or weight != adapter
                        or settings["model"] != model
                        or settings["language"] != lang
                    ):
                        raise ValueError("Changed validation inputs")
                    rows = read(folder / "lines.json")
                    if chorus:
                        rows = repair(stem, rows, C["engines"]["chorus"])
                    output = (
                        trial
                        / "validation"
                        / (key + ("-chorus" if chorus else ""))
                        / song["id"]
                    )
                    output.mkdir(parents=True, exist_ok=True)
                    save(output / "lines.json", rows)
                    metrics = verify_lines(root, output, song)
                    results.append(
                        {"language": lang, "id": song["id"], "metrics": metrics}
                    )
                edits = sum(count(r["metrics"]) for r in results)
                options.append(
                    {
                        "name": key,
                        "model": model,
                        "chorus": chorus,
                        "edits": edits,
                        "songs": results,
                    }
                )
        best = min(options, key=lambda r: (r["edits"], r["chorus"]))
        comparison[lang] = options
        save(trial / f"validation-{lang}.json", options)
        print(
            lang,
            [(opt["name"], opt["chorus"], opt["edits"]) for opt in options],
            flush=True,
        )
        if (
            best["name"] != expected[lang]
            or not best["chorus"]
            or best["model"] != spec["model"]
        ):
            raise ValueError(
                f"Deployment differs from best validation option for {lang}"
            )
        profiles[lang] = best["name"]
        winners.extend(best["songs"])
    words = sum(r["metrics"]["reference_words"] for r in winners)
    edits = sum(count(r["metrics"]) for r in winners)
    winner = {
        "tuned": False,
        "beam": 1,
        "adapter_sha256": "",
        "songs": winners,
        "edits": edits,
        "words": words,
        "wer": edits / words,
    }
    decision = {
        "model": spec["model"],
        "manifest_sha256": digest(root / "manifest.jsonl"),
        "profiles": profiles,
        "routes": frozen_routes(profiles),
        "validation": comparison,
        "winner": winner,
        "options": [winner],
    }
    target = trial / "choice.json"
    if target.exists() and read(target) != decision:
        raise ValueError("Use a separate trial for new language profiles")
    save(target, decision)
    print("frozen", profiles, edits, words)
    return decision
