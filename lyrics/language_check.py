"""Audit the two-way language switch on separated recordings, independently of WER."""

from pathlib import Path

from .audio import detect_song_language
from .common import C, digest, read, save
from .engines import engine_config
from .ingest import select_language


def measure(root, config):
    items = []
    songs = read(root / "songs.json")
    seen = set()
    for song in songs:
        key = song["id"]
        folder = root / key
        wav = folder / "vocals.wav"
        source, separator = read(folder / "separation.state.json")
        if source[:16] != key or separator != config["separator"] or key in seen:
            raise ValueError("Unexpected recording or separator")
        seen.add(key)
        hint = select_language(read(folder / "metadata.json"), config)
        evidence = detect_song_language(wav, hint, config)
        lang = evidence["language"]
        items.append(
            {
                "id": key,
                "vocals_sha256": digest(wav),
                "selected": lang,
                "hint": hint,
                "evidence": evidence,
            }
        )
        print(key, lang, flush=True)
    # Only compare against folder language labels after inference.
    for row, song in zip(items, songs, strict=True):
        row["expected"] = song["language"]
        row["correct"] = row["selected"] == song["language"]
    counts = {}
    for lang in ("vi", "en"):
        group = [r for r in items if r["expected"] == lang]
        counts[lang] = {
            "correct": sum(r["correct"] for r in group),
            "total": len(group),
        }
    report = {"model": config["model"], "songs": items, "counts": counts}
    save(root / "language-check.json", report)
    return report


if __name__ == "__main__":
    print(measure(Path(C["batch"]["output"]), engine_config("auto"))["counts"])
