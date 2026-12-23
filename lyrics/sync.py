import itertools
import re
from math import ceil
from statistics import median

from rapidfuzz.distance import Levenshtein

from .common import save
from .ingest import SequenceMatcher, norm


def tokens(rows):
    return norm(" ".join(r["text"] for r in rows)).split()


def evaluate(ref, hyp, tolerance):
    a, b = tokens(ref), tokens(hyp)
    if not a:
        raise ValueError("Empty reference")
    dist = Levenshtein.distance
    x, y = "".join(a), "".join(b)
    result = {
        "wer": dist(a, b) / len(a),
        "cer": dist(x, y) / len(x),
        "reference_words": len(a),
    }
    # Align words independently of line breaks. Missing line starts count as misses.
    starts = {}
    pos = 0
    for row in ref:
        length = len(tokens([row]))
        if length and row["start"] is not None:
            starts[pos] = row["start"]
        pos += length
    words = [
        (w["start"], t)
        for r in hyp
        for w in r.get("words", [])
        for t in norm(w["word"]).split()
    ]
    if starts:
        offsets = []
        for tag, i, end, j, _ in Levenshtein.opcodes(a, [w[1] for w in words]):
            if tag == "equal":
                offsets.extend(
                    words[j + k - i][0] - starts[k]
                    for k in range(i, end)
                    if k in starts
                )
        errors = sorted(map(abs, offsets))
        hits = sum(e <= tolerance for e in errors)
        result.update(
            line_hits=hits / len(starts),
            hits=hits,
            matched=len(errors),
            unmatched=len(starts) - len(errors),
            median_absolute_seconds=median(errors) if errors else None,
            p90_absolute_seconds=errors[ceil(0.9 * len(errors)) - 1]
            if errors
            else None,
            median_offset_seconds=median(offsets) if errors else None,
            reference_lines=len(starts),
            tolerance=tolerance,
        )
    return result


def align(path, ref, asr, c, *, samples=None):
    import torch
    import whisper
    from whisper.timing import find_alignment
    from whisper.tokenizer import get_tokenizer

    from .audio import configured, decode

    torch.set_num_threads(c["threads"])
    model = configured(c, torch_only=True)
    tok = get_tokenizer(
        model.is_multilingual,
        language=asr["language"],
        task="transcribe",
        num_languages=model.num_languages,
    )
    x = decode(path, 16000, 1)[0] if samples is None else samples
    measured = [
        (t, w["start"], w["end"])
        for r in asr["lines"]
        for w in r["words"]
        for t in norm(w["word"]).split()
    ]
    anchors = {}
    for i, j, n in SequenceMatcher(
        None, tokens(ref), [w[0] for w in measured], autojunk=False
    ).get_matching_blocks():
        for k in range(n):
            anchors[i + k] = measured[j + k]
    pos = 0
    out = []
    for index, r in enumerate(ref):
        count = len(tokens([r]))
        hits = [anchors[k] for k in range(pos, pos + count) if k in anchors]
        pos += count
        start = r["start"]
        if start is None:
            if len(hits) < max(1, count * c["min_similarity"]):
                continue
            start = max(0, hits[0][1] - c["padding"])
            stop = hits[-1][2] + c["padding"]
        else:
            stop = r.get("end") or (
                ref[index + 1]["start"] if index + 1 < len(ref) else None
            )
            stop = stop if stop is not None else len(x) / 16000
            if "end" not in r and hits and start < hits[-1][2] < stop:
                stop = min(stop, hits[-1][2] + 0.4)
        if out and start < out[-1]["end"]:
            boundary = (start + out[-1]["end"]) / 2
            if boundary <= out[-1]["start"]:
                continue
            out[-1]["end"] = boundary
            for word in out[-1]["words"]:
                for key in ("start", "end"):
                    word[key] = min(word[key], boundary)
            start = boundary
        end = min(len(x) / 16000, stop)
        ids = tok.encode(" " + r["text"])
        if not 0.25 < end - start <= min(c["chunk"], 30) or len(ids) > 430:
            continue
        piece = x[int(start * 16000) : int(end * 16000)]
        if (piece**2).mean() < 10 ** (c["min_db"] / 10):
            continue
        mel = whisper.log_mel_spectrogram(
            whisper.pad_or_trim(piece), n_mels=model.dims.n_mels
        ).to(model.device)
        with torch.no_grad():
            times = find_alignment(model, tok, ids, mel, len(piece) // 160)
        words = [
            {
                "word": w.word.strip(),
                "start": start + float(w.start),
                "end": start + float(w.end),
                **(
                    {"probability": float(w.probability)} if samples is not None else {}
                ),
            }
            for w in times
        ]
        if words and words[-1]["end"] > start:
            out.append(
                {
                    "start": start,
                    "end": words[-1]["end"],
                    "text": r["text"],
                    "words": words,
                    "coverage": len(hits) / max(count, 1),
                }
            )
    return out


def stamp(t, srt=False):
    scale = 1000 if srt else 100
    sec, frac = divmod(round(t * scale), scale)
    minute, sec = divmod(sec, 60)
    if srt:
        return f"{minute // 60:02}:{minute % 60:02}:{sec:02},{frac:03}"
    return f"{minute:02}:{sec:02}.{frac:02}"


def merge_punctuation(words):
    joined = []
    for word in words:
        if joined and not norm(word["word"]):
            joined[-1]["word"] += word["word"].strip()
            joined[-1]["end"] = word["end"]
        else:
            joined.append(word.copy())
    return joined


def word_tags(row):
    words = merge_punctuation(row["words"])
    if not row.get("verbatim"):
        return " ".join(f"<{stamp(w['start'])}>{w['word'].strip()}" for w in words)
    # Insert timestamps into the supplied text, retaining the user's spaces,
    # apostrophes and hyphens even when Whisper splits a word into syllables.
    text = row["text"]
    offsets = [m.start() for m in re.finditer(r"[^\W_]+", text)]
    spans = []
    cursor = 0
    for word in words:
        size = len(norm(word["word"]).split())
        if not size:
            continue
        spans.append((offsets[cursor] if cursor else 0, stamp(word["start"])))
        cursor += size
    if cursor != len(offsets):
        raise ValueError("Mismatched karaoke tokens")
    spans.append((len(text), ""))
    return "".join(
        f"<{time}>{text[a:b]}" for (a, time), (b, _) in itertools.pairwise(spans)
    )


def export(folder, rows):
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "export-check.json").unlink(missing_ok=True)
    files = {k: [] for k in ["txt", "lrc", "words.lrc", "srt"]}
    for i, r in enumerate(rows):
        a, b = r["start"], r["end"]
        if i + 1 < len(rows):
            b = min(b, rows[i + 1]["start"])
        if b <= a:
            continue
        prefix = f"[{stamp(a)}]"
        files["txt"].append(r["text"])
        files["lrc"].append(prefix + r["text"])
        files["words.lrc"].append(prefix + word_tags(r))
        files["srt"].append(
            f"{len(files['srt']) + 1}\n{stamp(a, True)} --> {stamp(b, True)}\n{r['text']}\n"
        )
    for ext, lines in files.items():
        save(folder / ("lyrics." + ext), "\n".join(lines) + "\n")


# Stored with results that bake line breaks in (chorus repair runs after reflow).
REFLOW_VERSION = "capital-cue-v1"


def opens_line(word):
    """Whisper capitalises the first word of a sung phrase, often without
    punctuation in Vietnamese. English "I" is always upper case, so skip it."""
    w = word.strip().lstrip("\"'(“‘")
    if not w or not w[0].isupper():
        return False
    return w not in ("I",) and not w.startswith(("I'", "I’"))


def reflow(rows, c):
    """Balance karaoke line lengths using word gaps, punctuation and duration."""
    words = [w for row in rows for w in row["words"] if w["word"].strip()]
    n = len(words)
    cost = [float("inf")] * n + [0.0]
    cut = [n] * n
    limit = c["line_words"]
    for i in range(n - 1, -1, -1):
        for j in range(i + 1, min(n, i + limit) + 1):
            length = words[j - 1]["end"] - words[i]["start"]
            if j > i + 1 and length > c["line_seconds"]:
                break
            gap = words[j]["start"] - words[j - 1]["end"] if j < n else c["line_gap"]
            pause = gap >= c["line_gap"]
            punctuation = (
                words[j - 1]["word"].rstrip().endswith((".", "?", "!", ",", "…"))
            )
            penalty = ((j - i) / limit - 0.75) ** 2 + (
                0.0
                if pause
                else 0.06
                if j < n and opens_line(words[j]["word"])
                else 0.12
                if punctuation
                else 0.34
            )
            if cost[j] + penalty < cost[i]:
                cost[i] = cost[j] + penalty
                cut[i] = j
            if pause:
                break
    result = []
    i = 0
    while i < n:
        stop = cut[i]
        # An isolated point timestamp has no SRT duration. Keep its original
        # word onset by grouping it with an adjacent non-empty subtitle.
        while stop < n and words[stop - 1]["end"] <= words[i]["start"]:
            stop = cut[stop]
        part = words[i:stop]
        if result and part[-1]["end"] <= part[0]["start"]:
            part = result.pop()["words"] + part
        result.append(
            {
                "start": part[0]["start"],
                "end": part[-1]["end"],
                "words": part,
                "text": " ".join(w["word"].strip() for w in part),
            }
        )
        i = stop
    return result
