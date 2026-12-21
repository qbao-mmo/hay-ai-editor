"""Reject degenerate decoder loops and re-decode only affected intervals."""

from .ingest import norm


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
                    if words and words[-1]["end"] > words[0]["start"]:
                        cleaned.append(
                            {
                                "text": s["text"].strip(),
                                "start": words[0]["start"],
                                "end": words[-1]["end"],
                                "words": words,
                                "loop_retry": True,
                            }
                        )
            start = stop
    return dict(result, lines=cleaned)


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
    return dict(result, lines=rows)
