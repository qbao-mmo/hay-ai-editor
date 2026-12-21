import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from lyrics.common import C
from lyrics.overlap import RATE, consensus, decode_windows, windows

CFG = dict(C, overlap=C["trials"]["large_overlap"]["overlap"])


def word(text, t):
    return {"word": text, "start": t, "end": t + 0.15, "probability": 0.9}


def line(words):
    return {
        "text": " ".join(w["word"] for w in words),
        "words": words,
        "start": words[0]["start"],
        "end": words[-1]["end"],
    }


class Overlap(unittest.TestCase):
    def test_voting(self):
        original = [line([word("mưa", 1), word("lá", 2)])]
        view = {"segments": [line([word("mưa", 1), word("trên", 1.4), word("đá", 2)])]}
        stem = np.ones(RATE * 3)
        for views, signal in [([view], stem), ([view, view], stem * 0)]:
            out = consensus(original, views, signal, CFG)
            self.assertEqual(out["lines"][0]["words"], original[0]["words"])
        out = consensus(original, [view, view], stem, CFG)
        self.assertEqual(out["changed"], 1)
        self.assertEqual(out["inserted"], 1)
        self.assertEqual(
            [w["word"] for w in out["lines"][0]["words"]], ["mưa", "trên", "đá"]
        )
        self.assertEqual(original[0]["words"][-1]["word"], "lá")

    def test_short_tail(self):
        self.assertEqual(list(windows(1, CFG["overlap"])), [(0, 1)])
        parts = list(windows(43 * RATE, CFG["overlap"]))
        self.assertEqual(len(parts), 3)
        self.assertEqual(parts[-1][1], 43 * RATE)
        with self.assertRaises(ValueError):
            list(windows(RATE, dict(CFG["overlap"], stride=40)))

    def test_window_resume_and_input_change(self):
        with (
            TemporaryDirectory() as tmp,
            patch("lyrics.overlap.decode", return_value=np.ones((1, RATE))),
            patch("lyrics.overlap.configured") as model,
        ):
            net = model.return_value
            net.transcribe.return_value = {"segments": [line([word("xin", 0.3)])]}
            d = Path(tmp)
            wav = d / "vocals.wav"
            wav.write_bytes(b"vocals")
            (d / "mix.wav").write_bytes(b"mix")
            result = decode_windows(wav, d, CFG)
            self.assertEqual(result, decode_windows(wav, d, CFG))
            self.assertEqual(net.transcribe.call_count, 1)
            (d / "mix.wav").write_bytes(b"changed")
            decode_windows(wav, d, CFG)
            self.assertEqual(net.transcribe.call_count, 2)


class Boundaries(unittest.TestCase):
    def test_isolated_point_has_neighbors(self):
        from lyrics.sync import reflow, tokens

        words = [word("one", 0), word("two", 2), word("three", 4), word("four", 6)]
        words[1]["end"] = 2
        words[3]["end"] = 6
        result = reflow([line(words)], CFG)
        self.assertEqual(tokens(result), ["one", "two", "three", "four"])
        self.assertTrue(all(row["end"] > row["start"] for row in result))
        self.assertEqual(
            [w["start"] for row in result for w in row["words"]], [0, 2, 4, 6]
        )
