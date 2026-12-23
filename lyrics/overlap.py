"""Decode staggered windows of the vocal stem with some backing-track context."""

from pathlib import Path

import numpy as np

from .audio import configured, decode
from .common import digest, read, save
from .ingest import norm

RATE = 16000
VERSION = "overlap-v1"


def windows(size, settings):
    width = round(settings["seconds"] * RATE)
    hop = round(settings["stride"] * RATE)
    if not 0 < hop < width <= 30 * RATE:
        raise ValueError("Invalid Whisper window or stride")
    for start in range(0, size, hop):
        end = min(size, start + width)
        yield start, end
        if end == size:
            break


def decode_windows(wav, out, c, *, reuse=None):
    """No text/labels are loaded. A completed window can be reused after interruption."""
    opts = c["overlap"]
    mix = wav.with_name("mix.wav")
    weight = opts["mix_weight"]
    if not 0 <= weight <= 1:
        raise ValueError("Invalid mix weight")
    stem = decode(wav, RATE, 1)[0]
    x = stem
    if weight:
        original = decode(mix, RATE, 1)[0]
        if abs(len(original) - len(x)) > RATE * 0.05:
            raise ValueError("Inconsistent vocal and mix durations")
        x = (1 - weight) * stem + weight * np.pad(
            original[: len(x)], (0, max(0, len(x) - len(original)))
        )
    settings = {
        k: c[k]
        for k in ("model", "language", "beam", "device", "min_db", "max_silence")
    }
    from .ct2 import tags

    if tags(c):
        settings["backend"] = tags(c)
    identity = [
        VERSION,
        digest(wav),
        digest(mix) if weight else "",
        digest(Path(c["adapter"])) if c.get("adapter") else "",
        settings,
        weight,
    ]
    output = []
    out.mkdir(exist_ok=True, parents=True)
    for start, end in windows(len(x), opts):
        cache = out / f"{start}-{end}.json"
        prior = cache
        if not prior.exists() and reuse is not None:
            prior = reuse / cache.name
        if prior.is_file():
            state = read(prior)
            if state["inputs"] == identity:
                if prior != cache:
                    save(cache, state)
                output.append(state["window"])
                continue
        segments = []
        if np.mean(stem[start:end] ** 2) >= 10 ** (c["min_db"] / 10):
            import torch

            torch.set_num_threads(c["threads"])
            result = configured(c).transcribe(
                x[start:end],
                language=c["language"],
                word_timestamps=True,
                beam_size=c["beam"],
                temperature=0.0,
                fp16=False,
                condition_on_previous_text=False,
                no_speech_threshold=c["max_silence"],
            )
            for r in result["segments"]:
                words = [
                    dict(
                        w,
                        start=w["start"] + start / RATE,
                        end=min(end / RATE, w["end"] + start / RATE),
                    )
                    for w in r["words"]
                    if 0 <= w["start"] < (end - start) / RATE
                ]
                if words:
                    segments.append(
                        {
                            "words": words,
                            "text": r["text"].strip(),
                            "start": words[0]["start"],
                            "end": words[-1]["end"],
                        }
                    )
        item = {"start": start / RATE, "end": end / RATE, "segments": segments}
        save(cache, {"inputs": identity, "window": item})
        output.append(item)
        print(
            "overlap", c["language"], round(start / RATE, 2), len(segments), flush=True
        )
    return output


def midpoint(word):
    return (word["start"] + word["end"]) * 0.5


def add_view(columns, words, tolerance):
    """Align one view to a word confusion network, constrained by recording time.

    A column includes at most one word per view. Its first entry is the baseline
    word or None for a possible insertion. Preserve monotone order within views.
    """
    if not words:
        return
    lo = next(
        (
            i
            for i, col in enumerate(columns)
            if midpoint(col[-1]) >= midpoint(words[0]) - tolerance
        ),
        len(columns),
    )
    hi = lo
    while (
        hi < len(columns)
        and midpoint(columns[hi][-1]) <= midpoint(words[-1]) + tolerance
    ):
        hi += 1
    left = columns[lo:hi]
    n, m = len(left), len(words)
    labels = [norm(w["word"]) for w in words]
    times = [midpoint(w) for w in words]
    previous = list(range(m + 1))
    trace = [bytearray([2] * (m + 1))]
    for i, col in enumerate(left, 1):
        center = midpoint(col[0] or col[1])
        choices = {norm(w["word"]) for w in col if w}
        row = [i]
        moves = bytearray(m + 1)
        for j, (label, t) in enumerate(zip(labels, times), 1):
            move = 0
            cost = previous[j] + 1
            if row[-1] + 1 < cost:
                move, cost = 2, row[-1] + 1
            delta = abs(center - t)
            if delta <= tolerance:
                both = (
                    previous[j - 1]
                    + (0 if label in choices else 1.18)
                    + 0.7 * delta / tolerance
                )
                if both <= cost:
                    move, cost = 1, both
            row.append(cost)
            moves[j] = move
        trace.append(moves)
        previous = row
    i, j = n, m
    merged = []
    while i or j:
        move = trace[i][j]
        if move == 2:
            j -= 1
            merged.append([None, words[j]])
        else:
            i -= 1
            col = left[i]
            if move == 1:
                j -= 1
                col.append(words[j])
            merged.append(col)
    columns[lo:hi] = reversed(merged)


def accepted_words(view, stem, c):
    from .loops import looping

    for row in view["segments"]:
        words = row["words"]
        if (
            not words
            or looping(row, c["batch"])
            or any(p in row["text"].casefold() for p in c["promo"])
        ):
            continue
        if np.mean([w["probability"] for w in words]) < c["min_probability"]:
            continue
        if len(norm(row["text"]).split()) > max(
            1, (row["end"] - row["start"]) * c["output_filter"]["phrase_min_rate"]
        ):
            continue
        for w in words:
            a, b = round(w["start"] * RATE), round(w["end"] * RATE)
            if b <= a or a >= len(stem) or not norm(w["word"]):
                continue
            if np.mean(stem[a:b] ** 2) >= 10 ** (c["min_db"] / 10):
                yield w


def consensus(rows, views, stem, c):
    cfg = c["overlap"]
    if cfg["min_support"] < 2 or cfg["time_tolerance"] <= 0:
        raise ValueError("Need at least two views and a positive timing tolerance")
    columns = [[w] for row in rows for w in row["words"]]
    for view in views:
        words = list(accepted_words(view, stem, c))
        add_view(columns, words, cfg["time_tolerance"])
    result = []
    inserted = changed = 0
    pending = []
    for col in [*columns, [None]]:
        base = col[0]
        candidates = {}
        for w in col[1:]:
            candidates.setdefault(norm(w["word"]), []).append(w)
        if candidates:
            votes = max(candidates.values(), key=len)
            if len(votes) >= cfg["min_support"] and len(votes) * 2 > len(col) - 1:
                voted = max(votes, key=lambda w: w["probability"])
                if base is None:
                    pending.append(voted)
                    continue
                if norm(voted["word"]) != norm(base["word"]) and (
                    "min_gain" not in cfg
                    or voted["probability"] >= base["probability"] + cfg["min_gain"]
                ):
                    base = dict(
                        base, word=voted["word"], probability=voted["probability"]
                    )
                    changed += 1
        if not base and len(col) > 1:
            continue
        if pending:
            left = result[-1]["start"] if result else 0.0
            right = base["start"] if base else len(stem) / RATE
            for w in pending:
                a, b = max(left, w["start"]), min(right, w["end"])
                if b <= a or (result and a <= result[-1]["start"]):
                    continue
                if result and result[-1]["end"] > a:
                    result[-1] = dict(result[-1], end=a)
                result.append(dict(w, start=a, end=b))
                inserted += 1
                left = b
            pending = []
        if base:
            result.append(base)
    return {"lines": [{"words": result}], "inserted": inserted, "changed": changed}


def refine(wav, out, rows, c, *, reuse=None):
    from .sync import reflow

    views = decode_windows(wav, out / "windows", c, reuse=reuse)
    if "tempo" in c["overlap"]:
        from .tempo import views as tempo_views

        views.extend(tempo_views(wav, out / "tempo", c))
    data = consensus(rows, views, decode(wav, RATE, 1)[0], c)
    data["lines"] = reflow(data["lines"], c)
    save(out / "consensus.json", data)
    return data["lines"]
