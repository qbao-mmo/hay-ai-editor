"""Read back the four emitted formats. Structural checks don't measure singing accuracy."""

import argparse
import re
import wave
from pathlib import Path

from .common import save
from .ingest import norm

_LINE = re.compile(r"^\[(\d+):([0-5]\d\.\d{2})\](.*)$")
_WORD = re.compile(r"<(\d+):([0-5]\d\.\d{2})>([^<]*)")
_SRT = re.compile(r"(\d+):([0-5]\d):([0-5]\d),(\d{3})")


def timestamp(value):
    match = _SRT.fullmatch(value)
    if not match:
        raise ValueError("Invalid SRT time")
    h, m, s, ms = map(int, match.groups())
    return h * 3600 + m * 60 + s + ms / 1000


# LRC rounds to 10 ms, SRT to 1 ms. Their rounding errors can add.
ROUNDING_TOLERANCE = 0.0055 + 1e-9


def inspect(folder, duration):
    def read(ext):
        return (folder / f"lyrics.{ext}").read_text(encoding="utf-8-sig").strip()

    texts = read("txt").splitlines()
    lrc = read("lrc").splitlines()
    enhanced = read("words.lrc").splitlines()
    srt = read("srt")
    blocks = srt.split("\n\n") if srt else []
    rows = []
    end = 0
    previous_word = 0
    for n, (text, line, tagged, block) in enumerate(
        zip(texts, lrc, enhanced, blocks, strict=True), 1
    ):
        number, interval, caption = block.split("\n", 2)
        a, b = map(timestamp, interval.split(" --> "))
        if number != str(n) or not end <= a < b <= duration + 0.001:
            raise ValueError(f"Invalid SRT interval at line {n}")
        end = b
        simple, rich = _LINE.fullmatch(line), _LINE.fullmatch(tagged)
        if not simple or not rich or simple.groups()[:2] != rich.groups()[:2]:
            raise ValueError(f"LRC time mismatch at line {n}")
        start = 60 * int(simple[1]) + float(simple[2])
        if abs(start - a) > ROUNDING_TOLERANCE:
            raise ValueError(f"SRT and LRC disagree at line {n}")
        words = []
        cursor = 0
        for match in _WORD.finditer(rich[3]):
            if match.start() != cursor:
                raise ValueError(f"Invalid word tags at line {n}")
            cursor = match.end()
            t = int(match[1]) * 60 + float(match[2])
            if not max(start, previous_word) <= t <= end + ROUNDING_TOLERANCE:
                raise ValueError(f"Invalid word time at line {n}")
            previous_word = t
            words.append({"word": match[3].strip(), "start": t})
        if cursor != len(rich[3]) or not words:
            raise ValueError(f"Missing word timing at line {n}")
        if any(
            norm(value) != norm(text)
            for value in (simple[3], caption, " ".join(w["word"] for w in words))
        ):
            raise ValueError(f"Exported text mismatch at line {n}")
        rows.append({"text": text, "start": a, "end": b, "words": words})
    return rows


def check(folder, wav):
    (folder / "export-check.json").unlink(missing_ok=True)
    with wave.open(str(wav)) as audio:
        duration = audio.getnframes() / audio.getframerate()
    rows = inspect(folder, duration)
    save(
        folder / "export-check.json",
        {
            "duration": duration,
            "lines": len(rows),
            "word_starts": sum(len(row["words"]) for row in rows),
        },
    )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("wav", type=Path)
    args = parser.parse_args()
    print(len(check(args.folder, args.wav)), "verified lines")
