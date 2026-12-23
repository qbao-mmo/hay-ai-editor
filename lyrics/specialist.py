"""Fit one language at a time and compare full validation tracks without test labels."""

import argparse
import json
import os
from pathlib import Path

from .common import C, digest, read, save
from .decoder_eval import decode, validation_songs
from .pilot import fit
from .provenance import membership
from .trial import selected_config, verify_lines


def link_folder(link, target):
    """Symlink a folder. Windows needs admin rights for that, so use a junction."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def prepare_language(root, dest, lang, *, speeds=()):
    records = [
        json.loads(s) for s in (root / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    membership(records, root)
    rows = [r for r in records if r["language"] == lang]
    if {r["split"] for r in rows} != {"train", "validation"}:
        raise ValueError(
            "Need both train and validation songs for the selected language"
        )
    manifest = dest / "manifest.jsonl"
    dest.mkdir(exist_ok=True, parents=True)
    for row in rows:
        chunk = Path(row["audio"])
        if len(chunk.parts) != 3 or chunk.parts[1] != "chunks":
            raise ValueError("Expected song/chunks/file")
        folder = dest / chunk.parent
        if not folder.exists():
            folder.parent.mkdir(exist_ok=True)
            link_folder(folder, (root / chunk.parent).resolve())
    membership(rows, dest)
    if speeds:
        from .augment import extend

        rows = extend(rows, dest, speeds)
        membership(rows, dest)
    contents = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    if manifest.exists() and manifest.read_text(encoding="utf-8") != contents:
        raise ValueError("Use a fresh output for changed recordings")
    save(manifest, contents)
    return rows


def run(root, lang, action, *, augmented=False):
    family = "augmentation" if augmented else "specialists"
    spec = C[family][lang]
    dest = root / family / lang / spec["model"]
    songs = [s for s in validation_songs(root) if s["language"] == lang]
    rows = prepare_language(root, dest, lang, speeds=spec.get("speeds", ()))
    if {r["audio"].split("/")[0] for r in rows if r["split"] == "validation"} != {
        s["id"] for s in songs
    }:
        raise ValueError("Validation language mismatch")
    if action == "train":
        settings = dict(C["batch"], **spec)
        if augmented:
            from .selection import baseline as score_base

            state = dest / "baseline.json"
            signature = [
                digest(dest / "manifest.jsonl"),
                spec["model"],
                settings["device"],
            ]
            if not state.exists() or read(state)["inputs"] != signature:
                save(
                    state, {"inputs": signature, "metrics": score_base(dest, settings)}
                )
            print(lang, "baseline clips", read(state)["metrics"], flush=True)
        fit(dest, settings)
        save(
            dest / "training.json",
            {
                "adapter_sha256": digest(dest / "best.pt"),
                "manifest_sha256": digest(dest / "manifest.jsonl"),
                "spec": spec,
                "language": lang,
            },
        )
        return
    baseline = selected_config(root, spec["source"])
    if "engine" in baseline:
        from .engines import route

        baseline = route(baseline, lang)
    adapter = ""
    if action == "lora":
        info = read(dest / "training.json")
        adapter = str(dest / "best.pt")
        if info != {
            "adapter_sha256": digest(Path(adapter)),
            "manifest_sha256": digest(dest / "manifest.jsonl"),
            "spec": spec,
            "language": lang,
        }:
            raise ValueError("Training inputs changed")
    cfg = dict(
        baseline,
        model=spec["model"],
        language=lang,
        adapter=adapter,
        output=str(dest / "inference"),
    )
    out = dest / action
    results = []
    for song in songs:
        result = decode(root, out, cfg, song)
        actual = verify_lines(root, out / str(cfg["beam"]) / song["id"], song)
        if actual != result["final"]:
            raise ValueError("Export mismatch")
        results.append(result)
        print(lang, action, actual, flush=True)
    save(
        out / "scores.json",
        {
            "manifest_sha256": digest(root / "manifest.jsonl"),
            "model": spec["model"],
            "songs": results,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["train", "base", "lora"])
    parser.add_argument("language", choices=sorted(C["specialists"]))
    parser.add_argument("--augmented", action="store_true")
    args = parser.parse_args()
    run(
        Path(C["batch"]["output"]), args.language, args.action, augmented=args.augmented
    )
