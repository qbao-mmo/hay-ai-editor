"""Create provisional training chunks from supplied lyrics and acoustic anchors."""

import json
import wave
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from .common import C, digest, read, save
from .ingest import norm, parse
from .provenance import pcm_id
from .sync import evaluate, tokens


def anchors(lines, hyp, c):
    # Align globally to disambiguate repeated verses, then verify each line locally.
    text = tokens(lines)
    words = [
        (token, w["start"], w["end"])
        for segment in hyp
        for w in segment["words"]
        for token in norm(w["word"]).split()
    ]
    emitted = [w[0] for w in words]
    mapping = {}
    for kind, a, b, i, j in Levenshtein.opcodes(text, emitted):
        if kind in ("equal", "replace"):
            for k in range(min(b - a, j - i)):
                mapping[a + k] = i + k
    pos = 0
    matched = []
    for line_no, line in enumerate(lines):
        n = len(tokens([line]))
        indices = [mapping[k] for k in range(pos, pos + n) if k in mapping]
        if indices:
            start, end = indices[0], indices[-1]
            q = Levenshtein.normalized_similarity(
                text[pos : pos + n], emitted[start : end + 1]
            )
            if (
                q >= c["min_match"]
                and pos in mapping
                and pos + n - 1 in mapping
                and words[end][2] > words[start][1]
                and words[end][2] - words[start][1] <= c["max_seconds"]
            ):
                matched.append(
                    {
                        "line": line_no,
                        "text": line["text"],
                        "start": words[start][1],
                        "end": words[end][2],
                        "i": start,
                        "j": end,
                        "similarity": q,
                    }
                )
        pos += n
    chunks = []
    for r in matched:
        if chunks:
            last = chunks[-1]
            if (
                r["line"] == last["last"] + 1
                and r["i"] == last["j"] + 1
                and r["end"] - last["start"] <= c["max_seconds"]
                and r["start"] - last["end"] <= c["max_pause"]
            ):
                last.update(
                    last=r["line"],
                    end=r["end"],
                    j=r["j"],
                    text=last["text"] + " " + r["text"],
                )
                continue
        chunks.append(dict(r, last=r["line"]))
    result = []
    for chunk in chunks:
        i, j = chunk["i"], chunk["j"]
        if len(norm(chunk["text"]).split()) < c["min_words"]:
            continue
        a = max(0, chunk["start"] - c["pad"], words[i - 1][2] if i else 0)
        b = min(
            chunk["end"] + c["pad"],
            words[j + 1][1] if j + 1 < len(words) else chunk["end"] + c["pad"],
        )
        if b - a < 1 or b - a > 30:
            continue
        result.append(
            {
                "start": a,
                "end": b,
                "text": chunk["text"],
                "lines": [chunk["line"], chunk["last"]],
                "similarity": Levenshtein.normalized_similarity(
                    norm(chunk["text"]).split(), emitted[i : j + 1]
                ),
            }
        )
    return result


def checked_alignment(folder, song):
    """Do not cut new vocals against timestamps from an older file or language."""
    complete = folder / "alignment/complete.json"
    if not complete.is_file():
        raise ValueError("Incomplete song alignment")
    vocal_hash, settings, _ = read(complete)
    if digest(folder / "vocals.wav") != vocal_hash:
        raise ValueError("Vocals changed after alignment")
    separation = folder / "separation.state.json"
    if separation.is_file() and read(separation)[0][:16] != song["id"]:
        raise ValueError("Separation belongs to a different recording")
    if digest(folder / "reference.txt") != song["reference_sha256"]:
        raise ValueError("Changed source")
    prediction = read(folder / "alignment/asr.json")
    if any(item.get("language") != song["language"] for item in (settings, prediction)):
        raise ValueError("Alignment language mismatch")
    return prediction["lines"]


def generate(root, c, partial=False):
    data = []
    stats = []
    development = []
    for song in read(root / "songs.json"):
        row = dict(song)
        if row["split"] == "test":
            continue
        d = root / row["id"]
        if partial and not (d / "alignment/complete.json").exists():
            continue
        hyp = checked_alignment(d, row)
        lines = parse((d / "reference.txt").read_text(encoding="utf-8"))
        score = evaluate(lines, hyp, C["tolerance"])
        rows = anchors(lines, hyp, c)
        used = {i for r in rows for i in range(r["lines"][0], r["lines"][1] + 1)}
        if score["wer"] > c["max_pair_wer"] or len(used) < c["min_pair_lines"]:
            row["split"] = "quarantine"
            rows = []
            used = set()
        development.append((row, rows))
        stats.append(
            {
                "group": row["group"],
                "split": row["split"],
                "chunks": len(rows),
                "used": len(used),
                "total": len(lines),
                "seconds": round(sum(r["end"] - r["start"] for r in rows), 1),
                "wer": score["wer"],
            }
        )
        if partial:
            print(row["id"], stats[-1], flush=True)
        save(
            d / "alignment/selection.json",
            {
                "selected": rows,
                "excluded": [i for i in range(len(lines)) if i not in used],
            },
        )
    if partial:
        return stats
    for lang in {row["language"] for row, rows in development if rows}:
        eligible = [
            row for row, rows in development if rows and row["language"] == lang
        ]
        if len(eligible) > 1 and not any(r["split"] == "validation" for r in eligible):
            eligible[-1]["split"] = "validation"
    for stat, (row, rows) in zip(stats, development, strict=True):
        stat["split"] = row["split"]
        print(row["id"], stat, flush=True)
        if not rows:
            continue
        d = root / row["id"]
        mix = pcm_id(d / "mix.wav")
        (d / "chunks").mkdir(exist_ok=True)
        with wave.open(str(d / "vocals.wav")) as source:
            for index, r in enumerate(rows):
                dst = d / "chunks" / f"{index:03}.wav"
                rate = source.getframerate()
                start = round(rate * r["start"])
                end = min(source.getnframes(), round(rate * r["end"]))
                if end <= start:
                    raise ValueError("Timing outside recording")
                source.setpos(start)
                with wave.open(str(dst), "wb") as out:
                    out.setparams(source.getparams())
                    out.writeframes(source.readframes(end - start))
                data.append(
                    dict(
                        r,
                        audio=dst.relative_to(root).as_posix(),
                        sha256=digest(dst),
                        mix_pcm=mix,
                        group=row["group"],
                        language=row["language"],
                        split=row["split"],
                        source="user-docx-auto-aligned",
                    )
                )
    if not partial:
        save(
            root / "manifest.jsonl",
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data),
        )
        save(root / "selection.json", stats)
    return stats


if __name__ == "__main__":
    generate(Path(C["batch"]["output"]), C["batch"])
