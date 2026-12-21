"""Evaluate optional decoding stages against a frozen validation winner."""

import shutil

from .common import digest, read, save, trial_spec
from .decoder_eval import decode, validation_songs
from .selection import prepare
from .trial import controls, selected_config, settings_for, verify_lines


def compare_retry(root, name):
    trial, spec = trial_spec(root, name)
    source_name = spec["source"]
    source, _ = trial_spec(root, source_name)
    if trial == source:
        raise ValueError("Recovery trial needs a separate directory")
    baseline = selected_config(root, source_name)
    choice = source / "choice.json"
    decision = read(choice)
    original = decision["winner"]
    if digest(root / "manifest.jsonl") != decision["manifest_sha256"]:
        raise ValueError("Development data changed")
    tuned, beam = original["tuned"], original["beam"]
    cfg = settings_for(trial, spec, tuned, beam)
    expected = dict(decision["controls"], retry_relative_db=spec["retry_relative_db"])
    for key in ("retry_break_seconds", "overlap"):
        if key in spec:
            expected[key] = spec[key]
    if controls(cfg) != expected:
        raise ValueError("Unrelated model or inference settings changed")
    prepare(root, trial)
    if tuned:
        dest = trial / "best.pt"
        if not dest.exists():
            shutil.copyfile(baseline["adapter"], dest)
        if digest(dest) != original["adapter_sha256"]:
            raise ValueError("Mismatched LoRA weights")
    folder = "decoder-validation" if tuned else "base-validation"
    items = []
    for song in validation_songs(root):
        result = decode(
            root,
            trial / folder,
            dict(cfg, language=song["language"]),
            song,
            reuse=source / folder,
        )
        target = trial / folder / str(beam) / song["id"]
        metrics = verify_lines(root, target, song)
        if metrics != result["final"]:
            raise ValueError("Export changed validation score")
        items.append(
            {"id": song["id"], "language": song["language"], "metrics": metrics}
        )
    if {r["id"] for r in items} != {r["id"] for r in original["songs"]}:
        raise ValueError("Different validation songs")
    words = sum(r["metrics"]["reference_words"] for r in items)
    if words != original["words"]:
        raise ValueError("Different validation reference size")
    edits = sum(
        r["metrics"][key] for r in items for key in ("insert", "delete", "replace")
    )
    winner = dict(original, edits=edits, wer=edits / words, songs=items)
    result = {
        "source": source_name,
        "source_sha256": digest(choice),
        "model": spec["model"],
        "manifest_sha256": decision["manifest_sha256"],
        "controls": controls(cfg),
        "options": [winner],
        "winner": winner,
        "baseline_edits": original["edits"],
    }
    path = trial / "choice.json"
    if path.exists() and read(path) != result:
        raise ValueError("Start a separate trial for changed results")
    save(trial / "recovery-validation.json", result)
    if edits >= original["edits"]:
        print("Retained", source_name, original["edits"], "vs", edits, "on", words)
        return decision
    save(path, result)
    print("Improved", name, original["edits"], "to", edits, "on", words)
    return result
