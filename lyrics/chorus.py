"""Compare repeated passages within a single vocal recording, without lyrics."""

import wave
from difflib import SequenceMatcher
from statistics import mean

import numpy as np

from .ingest import norm

DEFAULTS = {
    "max_confidence": 0.85,
    "min_gain": 0.05,
    "min_similarity": 0.30,
    "context_seconds": 1.5,
    "separation_seconds": 8.0,
    "anchor_tolerance": 0.45,
    "min_anchors": 3,
    "protected_confidence": 0.95,
    "min_overlap": 0.5,
}

RATE = 16000
WINDOW = 1024
HOP = 320
FPS = RATE // HOP


def _features(path):
    """Log spectral envelopes, 50 per second. Suppress DC and silent frames."""
    with wave.open(str(path), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("Expected a 16 kHz mono PCM16 vocal recording")
        n = max(0, 1 + (wav.getnframes() - WINDOW) // HOP)
        features = np.empty((n, 96), dtype=np.float32)
        if not n:
            return features
        window = np.hanning(WINDOW).astype(np.float32)
        # Bound temporary FFT storage independently of track length.
        for i in range(0, n, 512):
            count = min(n - i, 512)
            wav.setpos(i * HOP)
            raw = wav.readframes((count - 1) * HOP + WINDOW)
            x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
            frames = np.lib.stride_tricks.sliding_window_view(x, WINDOW)[::HOP]
            spectrum = np.abs(np.fft.rfft(frames * window, axis=1)[:, 2:386])
            power = np.mean(spectrum.reshape(count, 96, 4) ** 2, axis=2)
            features[i : i + count] = np.log1p(4 * np.sqrt(power))
    silent = features.max(axis=1) < 0.01
    features -= features.mean(axis=0)
    features -= features.mean(axis=1, keepdims=True)
    features /= np.maximum(np.linalg.norm(features, axis=1, keepdims=True), 1e-6)
    features[silent] = 0
    return features


def _nearest(features, start, end, cfg):
    """Find up to two nonoverlapping repeats of the target interval."""
    margin = cfg["context_seconds"]
    lo = max(0, round((start - margin) * FPS))
    hi = min(len(features), round((end + margin) * FPS))
    length = hi - lo
    if length < 1 or len(features) < 2 * length:
        return
    query = features[lo:hi]
    count = len(features) - length + 1
    scores = np.zeros(count, dtype=np.float32)
    # A full song-by-song similarity matrix can exceed host memory.
    for i in range(0, length, 32):
        dots = features @ query[i : i + 32].T
        for j in range(dots.shape[1]):
            scores += dots[i + j : i + j + count, j]
    separation = max(length, round(cfg["separation_seconds"] * FPS))
    scores[max(0, lo - separation + 1) : lo + separation] = -np.inf
    for _ in range(2):
        best = int(np.argmax(scores))
        similarity = float(scores[best]) / length
        if similarity < cfg["min_similarity"]:
            return
        yield (best - lo) / FPS, similarity
        scores[max(0, best - separation + 1) : best + separation] = -np.inf


def _midpoint(word):
    return (word["start"] + word["end"]) / 2


def _confidence(words):
    return mean(w["probability"] for w in words)


def _corroborated(row, words, keys, cfg):
    """A confident, independent occurrence protects the original phrase."""
    phrase = [norm(w["word"]) for w in row["words"]]
    n = len(phrase)
    for i, key in enumerate(keys):
        if key != phrase[0] or keys[i : i + n] != phrase:
            continue
        if abs(words[i]["start"] - row["start"]) < cfg["separation_seconds"]:
            continue
        sample = words[i : i + n]
        if (
            all(w.get("probability") is not None for w in sample)
            and _confidence(sample) >= cfg["max_confidence"]
        ):
            return True
    return False


def _restores_edge(original, first, second, cfg):
    """Use a second repeat only to restore a protected word at a cut."""
    if len(second) != len(first) + 1:
        return False
    a = [norm(w["word"]) for w in first]
    b = [norm(w["word"]) for w in second]
    for i, rest in [(0, b[1:]), (-1, b[:-1])]:
        if (
            a == rest
            and b[i] == norm(original[i]["word"])
            and original[i]["probability"] >= cfg["protected_confidence"]
        ):
            return True
    return False


def _agree(original, alternate, shift, cfg):
    """Reject different verses sung to the same tune and protect confident words."""
    if not alternate or any(w.get("probability") is None for w in alternate):
        return False
    if _confidence(alternate) - _confidence(original) < cfg["min_gain"]:
        return False
    a = [norm(w["word"]) for w in original]
    b = [norm(w["word"]) for w in alternate]
    if a == b:
        return False
    matched = set()
    for i, j, n in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(n):
            delta = _midpoint(alternate[j + k]) - _midpoint(original[i + k])
            if a[i + k] and abs(delta - shift) <= cfg["anchor_tolerance"]:
                matched.add(i + k)
    if len({a[i] for i in matched}) < cfg["min_anchors"]:
        return False
    if len(matched) < max(len(a), len(b)) * cfg["min_overlap"]:
        return False
    return all(
        i in matched or w["probability"] < cfg["protected_confidence"]
        for i, w in enumerate(original)
    )


def _project(row, alternate, shift, similarity):
    """Project the source words without changing the target subtitle interval."""
    words = []
    last = row["start"]
    for word in alternate:
        start = max(last, word["start"] - shift)
        end = min(row["end"], word["end"] - shift)
        if round(end, 2) <= round(start, 2):
            return row
        words.append(dict(word, start=start, end=end))
        last = end
    return dict(
        row,
        words=words,
        text=" ".join(w["word"].strip() for w in words),
        chorus={"shift_seconds": shift, "similarity": similarity},
    )


def repair(vocal_path, rows, config=None):
    """Return lines with corroborated repairs, always drawing from the original ASR."""
    cfg = {**DEFAULTS, **(config or {})}
    result = list(rows)
    targets = [
        (i, r)
        for i, r in enumerate(rows)
        if len(r["words"]) >= cfg["min_anchors"]
        and all(w.get("probability") is not None for w in r["words"])
        and _confidence(r["words"]) < cfg["max_confidence"]
        and "chorus" not in r
    ]
    if not targets:
        return result
    features = _features(vocal_path)
    words = [w for r in rows if "chorus" not in r for w in r["words"]]
    keys = [norm(w["word"]) for w in words]
    centers = [_midpoint(w) for w in words]
    for index, row in targets:
        if _corroborated(row, words, keys, cfg):
            continue
        first = None
        for shift, similarity in _nearest(features, row["start"], row["end"], cfg):
            alternate = [
                word
                for word, t in zip(words, centers)
                if row["start"] <= t - shift < row["end"]
            ]
            if first is not None and not _restores_edge(
                row["words"], first, alternate, cfg
            ):
                break
            first = alternate
            if _agree(row["words"], alternate, shift, cfg):
                result[index] = _project(row, alternate, shift, similarity)
                break
    return result
