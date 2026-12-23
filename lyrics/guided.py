"""Align a supplied lyric after blind recognition. Never use this output for WER."""

import itertools
from statistics import mean

import numpy as np
from rapidfuzz.distance import Levenshtein

from .audio import decode
from .common import Path, digest, read, save
from .export_check import check
from .ingest import norm, parse, read_lyrics
from .sync import align, export, merge_punctuation, tokens

VERSION = "guided-1"
RATE = 16000


def locate(reference, observed, duration, cfg):
    """Find monotone exact anchors globally, including across repeated verses."""
    if not reference or any(not tokens([r]) for r in reference):
        raise ValueError("Không có lời để căn.")
    if any(p in r["text"].casefold() for p in cfg["promo"] for r in reference):
        raise ValueError("Hãy bỏ dòng quảng bá khỏi lời chuẩn.")
    times = [r["start"] for r in reference if r["start"] is not None]
    if times and (
        len(times) != len(reference)
        or any(not 0 <= t < duration for t in times)
        or any(b <= a for a, b in itertools.pairwise(times))
    ):
        raise ValueError("Cần mốc LRC riêng cho từng câu trong thời lượng bài hát.")
    words = [
        (token, w["start"], w["end"])
        for row in observed
        for w in row["words"]
        for token in norm(w["word"]).split()
    ]
    a, b = tokens(reference), [w[0] for w in words]
    similarity = 1 - Levenshtein.distance(a, b) / len(a)
    if similarity < cfg["min_similarity"]:
        raise ValueError(
            "Lời không khớp đủ với giọng hát. Kiểm tra phiên bản, ngôn ngữ và các đoạn lặp."
        )
    anchors = {}
    for tag, i, j, k, _ in Levenshtein.opcodes(a, b):
        if tag == "equal":
            for n in range(i, j):
                anchors[n] = words[k + n - i][1:]
    if not anchors:
        raise ValueError("Không tìm được từ trùng để định vị lời.")
    rows = []
    pos = 0
    for idx, line in enumerate(reference):
        size = len(tokens([line]))
        hits = [(k - pos, *anchors[k]) for k in range(pos, pos + size) if k in anchors]
        pos += size
        rows.append(
            dict(line, index=idx, coverage=len(hits) / size, hits=hits, size=size)
        )
    return rows, similarity


def voiced_span(samples, start, stop, c):
    """Trim silence on either side of a gap without manufacturing word times."""
    step = round(RATE * c["timing"]["frame_ms"] / 1000)
    region = samples[round(start * RATE) : round(stop * RATE)]
    if not len(region) or step < 1:
        raise ValueError("Không có khoảng trống để căn lời.")
    offsets = np.arange(0, len(region), step)
    power = np.add.reduceat(region**2, offsets) / np.minimum(
        step, len(region) - offsets
    )
    active = np.flatnonzero(power >= 10 ** (c["min_db"] / 10))
    if not len(active):
        raise ValueError("Không có giọng trong đoạn thiếu mốc. Kiểm tra lại lời.")
    a = start + int(active[0]) * step / RATE
    b = start + (int(active[-1]) + 1) * step / RATE
    return max(start, a - c["padding"]), min(stop, b + c["padding"])


def plan(rows, duration, c, samples):
    """Bound each forced-alignment pass. Low-coverage lines share nearby anchors."""
    opt = c["engines"]["guided"]
    limit = min(c["chunk"], 30)
    span = opt["window_seconds"]
    edge = opt["edge_seconds"]
    if not 0 < span <= limit or not 0 <= edge or opt["max_gap"] < 0:
        raise ValueError("Invalid guided window")
    if rows[0]["start"] is not None:
        for i, row in enumerate(rows):
            start = row["start"]
            stop = rows[i + 1]["start"] if i + 1 < len(rows) else duration
            hits = [end for _, t, end in row["hits"] if start <= t < stop]
            # Do not let a long instrumental outro absorb the last word.
            if hits and row["hits"][-1][0] == row["size"] - 1:
                stop = min(stop, hits[-1] + edge)
            yield i, i + 1, start, min(stop, start + limit)
        return
    # Cut between neighboring supported lines, never inside an unsupported run.
    groups = []
    first = next(i for i, r in enumerate(rows) if r["hits"])
    if first:
        groups.append((0, first))
    first_anchor = None
    previous = None
    previous_index = None
    for i, row in enumerate(rows):
        if not row["hits"]:
            continue
        left, right = row["hits"][0][1], row["hits"][-1][2]
        if previous is not None and (
            right - first_anchor > span or left - previous > opt["max_gap"]
        ):
            if i > previous_index + 1 and left - previous > opt["max_gap"] + 2 * edge:
                # A whole phrase was missed. Keep the entire acoustic gap, not
                # just the tail of the previous window.
                groups.extend([(first, previous_index + 1), (previous_index + 1, i)])
            else:
                groups.append((first, i))
            first = i
            first_anchor = None
        if first_anchor is None:
            first_anchor = left
        previous = right
        previous_index = i
    last_known = max(i for i, r in enumerate(rows) if r["hits"]) + 1
    groups.append((first, last_known))
    if last_known < len(rows):
        groups.append((last_known, len(rows)))
    previous_stop = 0.0
    for first, last in groups:
        found = [h for row in rows[first:last] for h in row["hits"]]
        if not found:
            boundary = rows[last]["hits"][0][1] if last < len(rows) else duration
            start, stop = voiced_span(samples, previous_stop, boundary, c)
            if stop - start > limit:
                raise ValueError(
                    f"Thiếu mốc gần câu {first + 1}. Hãy bổ sung LRC đã kiểm tra."
                )
            yield first, last, start, stop
            previous_stop = stop
            continue
        t0, t1 = found[0][1], found[-1][2]
        next_time = (
            rows[last]["hits"][0][1]
            if last < last_known and rows[last]["hits"]
            else duration
        )
        missing_left = not rows[first]["hits"] or found[0][0] > 0
        missing_right = (
            not rows[last - 1]["hits"] or found[-1][0] < rows[last - 1]["size"] - 1
        )
        start = max(previous_stop, t0 - edge)
        if missing_left:
            start = max(previous_stop, min(start, t0 - opt["max_gap"]))
        stop = min(duration, t1 + edge, (t1 + next_time) / 2)
        if missing_right:
            stop = min(next_time, t1 + opt["max_gap"])
        if stop - start > limit:
            raise ValueError(
                f"Thiếu mốc gần câu {first + 1}. Hãy bổ sung LRC đã kiểm tra."
            )
        yield first, last, start, stop
        previous_stop = stop


def split_lines(rows, words, c):
    """Keep source line breaks and spelling, taking only the clock from Whisper."""
    words = merge_punctuation(words)
    result = []
    pos = 0
    for row in rows:
        start = pos
        size = 0
        while size < row["size"] and pos < len(words):
            size += len(norm(words[pos]["word"]).split())
            pos += 1
        section = words[start:pos]
        if not section or " ".join(
            norm(w["word"]) for w in section if norm(w["word"])
        ) != norm(row["text"]):
            raise ValueError(f"Không tách được từ ở câu {row['index'] + 1}.")
        a = row["start"] if row["start"] is not None else section[0]["start"]
        b = section[-1]["end"]
        if b - a < 0.001:
            raise ValueError(
                f"Không tìm được thời lượng câu {row['index'] + 1}. Kiểm tra lại lời hoặc mốc."
            )
        flags = []
        if row["coverage"] < c["min_similarity"]:
            flags.append("few anchors")
        if mean(w["probability"] for w in section) < c["min_probability"]:
            flags.append("low confidence")
        if any(w["end"] <= w["start"] for w in section):
            flags.append("short word")
        measured = [w["start"] for w in section for _ in norm(w["word"]).split()]
        if any(
            abs(measured[k] - t) > c["engines"]["guided"]["max_anchor_offset"]
            for k, t, _ in row["hits"]
        ):
            flags.append("offset")
        result.append(
            {
                "start": a,
                "end": b,
                "text": row["text"],
                "words": section,
                "verbatim": True,
                "coverage": row["coverage"],
                "review": flags,
            }
        )
    if pos != len(words):
        raise ValueError("Unconsumed aligned words")
    return result


def synchronize(folder, reference, observed, c, *, paired=False):
    """Cache each completed block by voice, reference, anchors and model settings."""
    sha = digest(reference)
    ref = read(reference)["lines"] if paired else parse(read_lyrics(reference))
    if sha != digest(reference):
        raise ValueError("Lời chuẩn thay đổi khi đang đọc.")
    out = folder / "guided" / sha
    out.mkdir(parents=True, exist_ok=True)
    completion = out / "complete.json"
    completion.unlink(missing_ok=True)
    stem = folder / "vocals.wav"
    audio_hash = digest(stem)
    x = decode(stem, RATE, 1)[0]
    rows, similarity = locate(ref, observed["lines"], len(x) / RATE, c)
    blocks = list(plan(rows, len(x) / RATE, c, x))
    inputs = [
        VERSION,
        audio_hash,
        sha,
        observed["language"],
        c["model"],
        c["device"],
        digest(Path(c["adapter"])) if c.get("adapter") else "",
        c["chunk"],
        c["min_db"],
    ]
    output = []
    for index, (first, last, start, end) in enumerate(blocks, 1):
        print("guided", index, len(blocks), flush=True)
        group = rows[first:last]
        state = out / f"block-{first}-{last}.json"
        key = [inputs, start, end]
        prior = read(state) if state.exists() else {}
        if prior.get("inputs") == key:
            words = prior["words"]
        else:
            prompt = {
                "start": start,
                "end": end,
                "text": " ".join(r["text"] for r in group),
            }
            aligned = align(stem, [prompt], observed, c, samples=x)
            if not aligned:
                raise ValueError(
                    f"Không có giọng đủ rõ ở câu {first + 1}–{last}. Kiểm tra lời hoặc mốc."
                )
            words = aligned[0]["words"]
            save(state, {"inputs": key, "words": words})
        output.extend(split_lines(group, words, c))
    if digest(stem) != audio_hash or sha != digest(reference):
        raise ValueError("Bản thu hoặc lời chuẩn đã thay đổi.")
    export(out, output)
    actual = check(out, folder / "mix.wav")
    karaoke = parse((out / "lyrics.words.lrc").read_text(encoding="utf-8"))
    if any(
        [r["text"] for r in rows] != [r["text"] for r in ref]
        for rows in (actual, karaoke)
    ):
        raise ValueError("Bản xuất không giữ đủ lời.")
    save(out / "lines.json", output)
    report = {
        "kind": "reference-aligned",
        "inputs": inputs,
        "language": observed["language"],
        "lines": len(output),
        "blocks": len(blocks),
        "pinned": ref[0]["start"] is not None,
        "blind_similarity": similarity,
        "review_lines": [i for i, r in enumerate(output, 1) if r["review"]],
    }
    save(completion, report)
    return out
