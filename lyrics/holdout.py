"""Validate user-supplied held-out song pairs before running blind evaluation."""

import argparse
import json
from pathlib import Path

from .common import C, digest, save
from .ingest import norm, parse, read_lyrics, sidecar_index, sidecar_key


def pending_path(index):
    return index.with_name(f".{index.name}.pending")


def snapshot(folder, item):
    """Check both pins when present. Legacy manual rows get run-local hashes."""
    pinned = "audio_sha256" in item or "reference_sha256" in item
    result = item.copy()
    for field in ("audio", "reference"):
        key = field + "_sha256"
        path = folder / item[field]
        try:
            value = digest(path)
        except OSError as exc:
            raise ValueError(f"Unavailable evaluation {field}: {path}") from exc
        if pinned and item.get(key) != value:
            raise ValueError(f"Changed or unpinned evaluation {field}: {path}")
        result[key] = value
    return result


def prepare(folder, c):
    index = folder / "test.jsonl"
    # Leave the last index (including any hand-edited groups) intact on failure,
    # but never let a failed or interrupted rebuild silently score that old list.
    pending = pending_path(index)
    save(pending, "Incomplete holdout preparation. Run lyrics.holdout again.\n")
    records = []
    errors = []
    seen = set()
    for language in ("vi", "en"):
        source = folder / language
        files = sorted(source.glob("*"))
        index_by_name = sidecar_index(files)
        for audio in files:
            if (
                not audio.is_file()
                or audio.name.startswith(".")
                or audio.suffix.lower()[1:] not in c["extensions"]
            ):
                continue
            refs = index_by_name.get(sidecar_key(audio.stem), [])
            if not refs:
                errors.append(f"Thiếu lời · {audio.name}")
                continue
            ref = refs[0]
            item = snapshot(
                folder,
                {
                    "audio": audio.relative_to(folder).as_posix(),
                    "reference": ref.relative_to(folder).as_posix(),
                    "language": language,
                    "group": norm(audio.stem),
                },
            )
            try:
                lines = parse(read_lyrics(ref))
            except (OSError, ValueError) as exc:
                errors.append(f"Kiểm tra lời · {ref.name} · {exc}")
                continue
            times = [r["start"] for r in lines if r["start"] is not None]
            key = item["audio_sha256"]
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
            records.append(item)
    if errors or not records:
        raise ValueError("\n".join(errors) or "Chưa có bản thu để kiểm tra")
    for item in records:
        snapshot(folder, item)
    save(index, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    pending.unlink()
    return len(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(prepare(args.folder, C), "cặp nhạc và lời")
