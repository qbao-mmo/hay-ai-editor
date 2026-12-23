"""Freeze a whole-song validation choice before transcribing any held-out audio."""

import argparse
import json
from pathlib import Path

from .batch import config, inference_settings
from .common import C, digest, read, save, trial_spec
from .decoder_eval import current, decode, measure, validation_songs
from .export_check import check
from .ingest import parse
from .provenance import group_id, membership, pcm_id
from .sync import export, tokens


def settings_for(trial, settings, tuned, beam):
    cfg = dict(
        config(str(trial / "best.pt") if tuned else ""),
        model=settings["model"],
        beam=beam,
        device=settings["device"],
        threads=settings["threads"],
        retry_relative_db=settings.get("retry_relative_db", C["retry_relative_db"]),
    )
    for key in ("retry_break_seconds", "overlap"):
        if key in settings:
            cfg[key] = settings[key]
    return cfg


def verify_lines(root, directory, song):
    folder = root / song["id"]
    ref = folder / "reference.txt"
    if digest(ref) != song["reference_sha256"]:
        raise ValueError("Changed reference")
    rows = read(directory / "lines.json")
    export(directory, rows)
    actual = check(directory, folder / "mix.wav")
    if tokens(actual) != tokens(rows):
        raise ValueError("Export lost words")
    return measure(parse(ref.read_text(encoding="utf-8")), actual)


def controls(settings):
    cfg = inference_settings(settings)
    for k in (
        "adapter",
        "output",
        "downloads",
        "language",
        "endpoint",
        "timeout",
        "poll_seconds",
        "extensions",
        "stable_seconds",
    ):
        cfg.pop(k, None)
    cfg["output_filter"] = settings["output_filter"]
    return cfg


def choose(options):
    if not options:
        raise ValueError("No complete validation results")
    return min(options, key=lambda x: (x["edits"], x["tuned"], x["beam"]))


def freeze(root, name):
    trial, settings = trial_spec(root, name)
    if settings.get("profile_language"):
        raise ValueError("Validate language-specific profiles in a routed trial")
    if settings.get("routed"):
        from .engine_eval import freeze_routes

        return freeze_routes(root, name)
    if "source" in settings:
        from .retry_trial import compare_retry

        return compare_retry(root, name)
    manifest = digest(root / "manifest.jsonl")
    info = read(trial / "validation.json")
    if (
        manifest != digest(trial / "manifest.jsonl")
        or info["manifest_sha256"] != manifest
        or info["model"] != settings["model"]
        or digest(trial / "best.pt") != info["adapter_sha256"]
    ):
        raise ValueError("Invalid trial checkpoint or manifest")
    validation = validation_songs(root)
    options = []
    for tuned, folder in [(False, "base-validation"), (True, "decoder-validation")]:
        adapter = info["adapter_sha256"] if tuned else ""
        report = read(trial / folder / "scores.json")
        if (
            report["manifest_sha256"] != manifest
            or report["adapter_sha256"] != adapter
            or report["model"] != settings["model"]
        ):
            raise ValueError("Inconsistent validation data")
        for beam in settings["beams"]:
            c = settings_for(trial, settings, tuned, beam)
            summary = next(
                (entry for entry in report["trials"] if entry["beam"] == beam), None
            )
            if not summary:
                raise ValueError("Incomplete beam evaluation")
            items = []
            for song in validation:
                d = trial / folder / str(beam) / song["id"]
                identity = [
                    digest(root / song["id"] / "vocals.wav"),
                    adapter,
                    inference_settings(dict(c, language=song["language"])),
                ]
                if not current(d / "state.json", identity):
                    raise ValueError("Stale predictions")
                score = verify_lines(root, d, song)
                prior = next(
                    (r["final"] for r in summary["songs"] if r["id"] == song["id"]),
                    None,
                )
                if prior != score:
                    raise ValueError("Export differs from saved validation score")
                items.append(
                    {"id": song["id"], "language": song["language"], "metrics": score}
                )
            words = sum(row["metrics"]["reference_words"] for row in items)
            edits = sum(
                row["metrics"][op]
                for row in items
                for op in ["insert", "delete", "replace"]
            )
            options.append(
                {
                    "tuned": tuned,
                    "beam": beam,
                    "edits": edits,
                    "words": words,
                    "wer": edits / words,
                    "songs": items,
                    "adapter_sha256": adapter,
                }
            )
    winner = choose(options)
    decision = {
        "model": settings["model"],
        "manifest_sha256": manifest,
        "controls": controls(
            settings_for(trial, settings, winner["tuned"], winner["beam"])
        ),
        "options": options,
        "winner": winner,
    }
    target = trial / "choice.json"
    if target.exists() and read(target) != decision:
        raise ValueError(
            "A different choice is already frozen. Use another trial name."
        )
    save(target, decision)
    print(
        "validation",
        name,
        winner["tuned"],
        winner["beam"],
        winner["edits"],
        winner["words"],
        flush=True,
    )
    return decision


def selected_config(root, name):
    trial, settings = trial_spec(root, name)
    decision = read(trial / "choice.json")
    if settings.get("routed"):
        from .engine_eval import check_routes

        return dict(
            check_routes(decision, settings.get("profiles")),
            output=str(trial / "inference"),
        )
    winner = decision["winner"]
    if (
        decision["model"] != settings["model"]
        or winner != choose(decision["options"])
        or decision.get("source") != settings.get("source")
    ):
        raise ValueError("Choice and model disagree")
    cfg = settings_for(trial, settings, winner["tuned"], winner["beam"])
    if controls(cfg) != decision["controls"]:
        raise ValueError("Configuration changed after model selection")
    if (digest(Path(cfg["adapter"])) if cfg["adapter"] else "") != winner[
        "adapter_sha256"
    ]:
        raise ValueError("Selected weights changed")
    return dict(cfg, output=str(trial / "inference"), separator_device=C["device"])


def evaluate_holdout(root, name):
    trial, spec = trial_spec(root, name)
    choice = read(trial / "choice.json")
    if digest(root / "manifest.jsonl") != choice["manifest_sha256"]:
        raise ValueError("Development data changed")
    c = selected_config(root, name)
    dev = membership(
        [json.loads(s) for s in (root / "manifest.jsonl").read_text(encoding="utf-8").splitlines()],
        root,
    )
    if c["adapter"]:
        import torch

        checkpoint = torch.load(c["adapter"], map_location="cpu", weights_only=True)
        if dev != checkpoint["development"]:
            raise ValueError("Checkpoint membership mismatch")
    groups = set(dev["groups"])
    pcm = set(dev["mix_pcm"] + dev["chunks"])
    ids = set(dev["recordings"])
    songs = [r for r in read(root / "songs.json") if r["split"] == "test"]
    if not songs:
        raise ValueError("Missing test songs")
    for song in songs:
        d = root / song["id"]
        g = group_id(song["group"])
        fingerprint = pcm_id(d / "mix.wav")
        if g in groups or song["id"] in ids or fingerprint in pcm:
            raise ValueError("Test overlap")
        groups.add(g)
        ids.add(song["id"])
        pcm.add(fingerprint)
    out = trial / "held-out"
    reuse = None
    if "source" in choice:
        source, _ = trial_spec(root, choice["source"])
        if digest(source / "choice.json") != choice["source_sha256"]:
            raise ValueError("Original trial selection changed")
        reuse = source / "held-out"
    results = []
    for song in songs:
        print("scoring", song["language"], flush=True)
        cfg = dict(c, language=song["language"])
        if "profiles" in choice:
            from .engines import route

            cfg = route(c, song["language"])
            source, _ = trial_spec(
                root, spec.get("reuse_trial", choice["profiles"][song["language"]])
            )
            reuse = source / "held-out"
            if not reuse.is_dir():
                # Raw and window decodes have separate input and weight checks.
                reuse = (
                    trial_spec(root, C["specialists"][song["language"]]["source"])[0]
                    / "held-out"
                )
        item = decode(
            root,
            out,
            cfg,
            song,
            reuse=reuse,
        )
        directory = out / str(c["beam"]) / song["id"]
        item["export"] = verify_lines(root, directory, song)
        results.append(item)
    words = sum(row["export"]["reference_words"] for row in results)
    errors = sum(
        row["export"][k] for row in results for k in ["insert", "delete", "replace"]
    )
    report = {
        "choice_sha256": digest(trial / "choice.json"),
        "model": c["model"],
        "songs": results,
        "words": words,
        "edits": errors,
        "wer": errors / words,
        "word_score": 1 - errors / words,
    }
    save(out / "evaluation.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["freeze", "evaluate"])
    p.add_argument("name", choices=sorted(C["trials"]))
    args = p.parse_args()
    run = freeze if args.action == "freeze" else evaluate_holdout
    run(Path(C["batch"]["output"]), args.name)
