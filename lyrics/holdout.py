"""Validate user-supplied held-out song pairs before running blind evaluation."""

import argparse
import json
from pathlib import Path

from .common import C, digest, save
from .ingest import norm, parse


def prepare(folder, c):
    index = folder / "test.jsonl"
    records = []
    errors = []
    seen = set()
    for language in ("vi", "en"):
        source = folder / language
        for audio in sorted(source.glob("*")):
            if (
                not audio.is_file()
                or audio.name.startswith(".")
                or audio.suffix.lower()[1:] not in c["extensions"]
            ):
                continue
            refs = [
                f
                for f in source.iterdir()
                if f.is_file()
                and f.suffix.lower() in {".txt", ".lrc"}
                and norm(f.stem) == norm(audio.stem)
            ]
            if not refs:
                errors.append(f"Thiếu lời · {audio.name}")
                continue
            ref = min(refs, key=lambda f: f.suffix.lower() != ".lrc")
            lines = parse(ref.read_text(encoding="utf-8-sig"))
            times = [r["start"] for r in lines if r["start"] is not None]
            key = digest(audio)
            if key in seen or not audio.stat().st_size:
                errors.append(f"Trùng hoặc trống · {audio.name}")
            if not lines or any(
                s in r["text"].casefold() for s in c["promo"] for r in lines
            ):
                errors.append(f"Kiểm tra lời · {ref.name}")
            if ref.suffix.lower() == ".lrc" and (
                len(times) != len(lines) or len(times) != len(set(times))
            ):
                errors.append(f"Kiểm tra mốc · {ref.name}")
            seen.add(key)
            records.append(
                {
                    "audio": str(audio.relative_to(folder)),
                    "reference": str(ref.relative_to(folder)),
                    "language": language,
                    "group": norm(audio.stem),
                }
            )
    if errors or not records:
        raise ValueError("\n".join(errors) or "Chưa có bản thu để kiểm tra")
    save(index, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    return len(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(prepare(args.folder, C), "cặp nhạc và lời")
