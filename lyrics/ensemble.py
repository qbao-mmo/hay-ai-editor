"""Confidence-weighted voting between several recognizers of the same recording.

Each view is one complete, independent transcription (a different model, or the
same model hearing the mix instead of the vocal stem). Views never see lyrics.
Voting happens per word on a time-constrained confusion network, so one view can
fix a misheard word or supply a line that the primary recognizer dropped.
"""

from collections import defaultdict

import numpy as np

from .ingest import norm
from .overlap import RATE, accepted_words, add_view, midpoint

VERSION = "ensemble-v1"


def in_gap(word, primary, seconds):
    """True when the primary transcript is silent for a while around this word."""
    t = midpoint(word)
    left = max((w["end"] for w in primary if w["start"] <= t), default=0.0)
    right = min((w["start"] for w in primary if w["start"] > t), default=float("inf"))
    return left <= t and right - left >= seconds


def dropped_lines(columns, primary, opts):
    """Columns in runs of extra words long enough to be a line, not a stray word."""
    marked, run = set(), []
    for i, column in enumerate([*columns, [primary]]):
        if column[0] is None and in_gap(column[1], primary, opts["gap_seconds"]):
            run.append(i)
            continue
        if len(run) >= opts["gap_words"]:
            marked.update(run)
        run = []
    return marked


def choose(column, weights, opts, dropped=False):
    """Return the winning word of one column, or None when silence wins."""
    base = column[0]
    votes = defaultdict(float)
    best = {}
    seen = set()
    for w in column:
        if w is None or w["view"] in seen:
            continue
        seen.add(w["view"])
        label = norm(w["word"])
        votes[label] += weights[w["view"]] * w["probability"]
        if label not in best or w["probability"] > best[label]["probability"]:
            best[label] = w
    label = max(votes, key=votes.get)
    # Views without a word here vote for silence.
    silent = opts["silence"] * sum(v for k, v in weights.items() if k not in seen)
    if base is not None:
        if votes[label] <= votes[norm(base["word"])] + opts["margin"]:
            label = norm(base["word"])
        if silent > votes[label] and opts.get("delete", False):
            return None
        return dict(base, word=best[label]["word"], probability=best[label]["probability"])
    if dropped:
        # The primary missed the whole line, so its silence is not evidence.
        silent -= opts["silence"] * weights[0]
    return best[label] if votes[label] > silent else None


def combine(rows, views, stem, c):
    """Vote between primary rows (view 0) and views, returning ordered words."""
    opts = c["ensemble"]
    if opts["time_tolerance"] <= 0:
        raise ValueError("Need a positive timing tolerance")
    weights = {0: opts.get("primary_weight", 1.0)}
    primary = [dict(w, view=0) for r in rows for w in r["words"] if norm(w["word"])]
    columns = [[w] for w in primary]
    for i, view in enumerate(views, 1):
        weights[i] = view.get("weight", 1.0)
        words = sorted(accepted_words(view, stem, c), key=midpoint)
        add_view(columns, [dict(w, view=i) for w in words], opts["time_tolerance"])
    result, changed, inserted, deleted = [], 0, 0, 0
    dropped = dropped_lines(columns, primary, opts)
    for i, column in enumerate(columns):
        word = choose(column, weights, opts, i in dropped)
        if word is None:
            deleted += column[0] is not None
            continue
        if column[0] is None:
            inserted += 1
        elif norm(word["word"]) != norm(column[0]["word"]):
            changed += 1
        result.append({k: v for k, v in word.items() if k != "view"})
    # Views disagree slightly on timing. Keep starts ordered and words inside the song.
    clean, limit = [], len(stem) / RATE
    for w in result:
        start = max(w["start"], clean[-1]["start"] if clean else 0.0)
        if start >= limit:
            continue
        if clean and clean[-1]["end"] > start:
            clean[-1] = dict(clean[-1], end=start)
        clean.append(dict(w, start=start, end=min(limit, max(start + 0.02, w["end"]))))
    return {
        "lines": [{"words": clean}] if clean else [],
        "changed": changed, "inserted": inserted, "deleted": deleted,
    }
