"""Reject degenerate decoder loops and re-decode only affected intervals."""

from .ingest import norm

REPAIR_VERSION = "bounded-loop-retry-v2"


def repaired_segment(words, cfg):
    """Accept bounded words only, after re-decoding a known repetition loop."""
    if not words:
        return None
    start, end = words[0]["start"], words[-1]["end"]
    text = " ".join(w["word"].strip() for w in words)
    units = len(norm(text).split())
    if not units or end <= start:
        return None
    if units > max(1, (end - start) * cfg["phrase_min_rate"]):
        return None
    return {
        "text": text,
        "start": start,
        "end": end,
        "words": words,
        "loop_retry": True,
    }


def looping(row, settings):
    words = norm(row["text"]).split()
    return (
        len(words) >= settings["loop_min_words"]
        and len(set(words)) / len(words) < settings["loop_max_diversity"]
    )


def repair(wav, result, c):
    from .audio import configured, decode

    settings = c["batch"]
    rows = result["lines"]
    if not any(looping(r, settings) for r in rows):
        return result
    x = decode(wav, 16000, 1)[0]
    net = configured(c)
    cleaned = []
    for row in rows:
        if not looping(row, settings):
            cleaned.append(row)
            continue
        start = row["start"]
        while start + 0.3 < row["end"]:
            stop = min(row["end"], start + settings["retry_window"])
            y = x[round(start * 16000) : round(stop * 16000)]
            if len(y) and (y * y).mean() >= 10 ** (c["min_db"] / 10):
                decoded = net.transcribe(
                    y,
                    language=result["language"],
                    fp16=False,
                    temperature=0.0,
                    condition_on_previous_text=False,
                    word_timestamps=True,
                )
                for s in decoded["segments"]:
                    if (
                        not s["words"]
                        or looping(s, settings)
                        or any(p in s["text"].casefold() for p in c["promo"])
                    ):
                        continue
                    if (
                        sum(w["probability"] for w in s["words"]) / len(s["words"])
                        < c["min_probability"]
                    ):
                        continue
                    words = [
                        dict(
                            w, start=start + w["start"], end=min(stop, start + w["end"])
                        )
                        for w in s["words"]
                        if start + w["start"] < stop
                    ]
                    segment = repaired_segment(words, c["output_filter"])
                    if segment:
                        cleaned.append(segment)
            start = stop
    return dict(result, lines=cleaned)


def collapse_fast_repeats(rows, cfg):
    """Reject implausibly fast periodic text even across segment boundaries."""
    words = [w for r in rows for w in r["words"]]
    labels = [norm(w["word"]) for w in words]
    drop = set()
    i = 0
    while i < len(words):
        next_index = i + 1
        for period in range(1, cfg["phrase_max_words"] + 1):
            phrase = labels[i : i + period]
            if len(phrase) != period or not all(phrase):
                break
            end = i + period
            while labels[end : end + period] == phrase:
                end += period
            n = end - i
            if n < max(cfg["phrase_min_words"], period * cfg["phrase_min_repeats"]):
                continue
            duration = words[end - 1]["end"] - words[i]["start"]
            if duration * cfg["phrase_min_rate"] >= n:
                continue
            # Keep one copy at either end without inventing timing in the middle.
            drop.update(range(i + period, end - period))
            next_index = end
            break
        i = next_index
    if not drop:
        return rows
    kept = []
    offset = 0
    for row in rows:
        part = [w for j, w in enumerate(row["words"], offset) if j not in drop]
        offset += len(row["words"])
        if len(part) == len(row["words"]):
            kept.append(row)
        elif part and part[-1]["end"] > part[0]["start"]:
            kept.append(
                dict(
                    row,
                    words=part,
                    text=" ".join(w["word"].strip() for w in part),
                    start=part[0]["start"],
                    end=part[-1]["end"],
                    repeat_trimmed=True,
                )
            )
    return kept


def clean_output(wav, timed, c):
    """Keep raw predictions intact and shorten extreme runs in subtitle text."""
    import re

    cfg = c["output_filter"]
    threshold, keep = cfg["repeat_threshold"], cfg["repeat_keep"]
    if not 0 < keep < threshold:
        raise ValueError("Invalid repeated letter limits")
    pattern = re.compile(rf"([^\W\d_])\1{{{threshold - 1},}}")

    def shorten(text):
        return pattern.sub(lambda match: match[1] * keep, text)

    result = repair(wav, timed, c)
    rows = []
    for row in result["lines"]:
        words = [dict(w, word=shorten(w["word"])) for w in row["words"]]
        rows.append(dict(row, text=shorten(row["text"]), words=words))
    return dict(result, lines=collapse_fast_repeats(rows, cfg))
