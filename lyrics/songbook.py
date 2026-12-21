"""Import one recording plus a lyric document per folder, without changing sources."""

import argparse
import re
import unicodedata
from pathlib import Path

from .common import C, digest, save
from .ingest import ingest, norm
from .review import build as review_page


def import_folder(source, root, separate=False):
    from docx import Document

    root.mkdir(parents=True, exist_ok=True)
    index = []
    keys = set()
    for folder, language in [("Usuk", "en"), ("Việt", "vi")]:
        parent = next(p for p in source.iterdir() if norm(p.name) == norm(folder))
        songs = sorted(parent.glob("*/*.[wW][aA][vV]"))
        if len(songs) != 5:
            raise ValueError(f"Expected five WAVs in {parent}")
        for audio, split in zip(
            songs, ["train"] * 3 + ["validation", "test"], strict=True
        ):
            docs = list(audio.parent.glob("*.docx"))
            if len(docs) != 1 or norm(
                re.sub(r"(?i)\.lr[sc]$", "", docs[0].stem)
            ) != norm(audio.stem):
                raise ValueError(f"Check pair in {audio.parent}")
            key = digest(audio)[:16]
            if key in keys:
                raise ValueError("Duplicate recording")
            keys.add(key)
            d = root / key
            d.mkdir(parents=True, exist_ok=True)
            lines = []
            for par in Document(docs[0]).paragraphs:
                for s in par.text.splitlines():
                    s = unicodedata.normalize("NFC", s).replace("’", "'").strip()
                    if not s or re.fullmatch(r"\[.*?\]", s):
                        continue
                    if norm(s):
                        lines.append(s)
            if not lines or any(p in s.casefold() for s in lines for p in C["promo"]):
                raise ValueError("Invalid reference")
            save(d / "reference.txt", "\n".join(lines) + "\n")
            meta = ingest(audio, d)
            if separate:
                from .audio import isolate
                from .common import read

                state = d / "separation.state.json"
                identity = [digest(audio), C["separator"]]
                if (
                    not state.exists()
                    or read(state) != identity
                    or not (d / "vocals.wav").exists()
                ):
                    isolate(audio, d / "part.wav", C)
                    (d / "part.wav").replace(d / "vocals.wav")
                    save(state, identity)
            save(d / "metadata.json", meta)
            review_page(d, "document", C)
            index.append(
                {
                    "id": key,
                    "group": norm(audio.stem),
                    "language": language,
                    "split": split,
                    "duration": meta["duration"],
                    "reference_sha256": digest(d / "reference.txt"),
                    "document_sha256": digest(docs[0]),
                }
            )
            print(key, language, split, len(lines), round(meta["duration"]))
    save(root / "songs.json", index)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--separate", action="store_true")
    args = parser.parse_args()
    import_folder(args.source, Path(C["batch"]["output"]), args.separate)
