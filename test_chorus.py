"""Synthetic, song-independent checks for acoustic chorus repair."""

import tempfile
import unittest
import wave
from copy import deepcopy
from pathlib import Path

import numpy as np

from lyrics.chorus import RATE, repair
from lyrics.export_check import inspect
from lyrics.sync import export, tokens


def line(start, text, probability):
    words = [
        {
            "word": token,
            "start": start + i * 0.5,
            "end": start + (i + 1) * 0.5,
            "probability": probability,
        }
        for i, token in enumerate(text.split())
    ]
    return {"start": start, "end": words[-1]["end"], "words": words, "text": text}


class ChorusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.wav = self.root / "vocals.wav"
        self.rows = [
            line(1.5, "trên cành xanh chim đang hót", 0.95),
            line(11.5, "trên cành xanh chim đang hát", 0.65),
        ]
        # A copied, quieter phrase in independently generated backgrounds.
        rng = np.random.default_rng(582)
        self.x = rng.normal(0, 1000, 16 * RATE)
        self.x[10 * RATE :] = self.x[: 6 * RATE] * 0.6
        self.write_audio()

    def write_audio(self, rate=RATE):
        with wave.open(str(self.wav), "wb") as wav:
            wav.setparams((1, 2, rate, 0, "NONE", ""))
            wav.writeframes(self.x.astype("<i2").tobytes())

    def test_correct_repeat_and_preserve_intervals(self):
        before = deepcopy(self.rows)
        corrected = repair(self.wav, self.rows)
        self.assertEqual(self.rows, before)
        self.assertEqual(corrected[1]["text"], before[0]["text"])
        self.assertEqual(corrected[1]["chorus"]["shift_seconds"], -10)
        self.assertEqual(corrected[0], before[0])
        self.assertEqual(repair(self.wav, corrected), corrected)
        for old, new in zip(before, corrected, strict=True):
            self.assertEqual((old["start"], old["end"]), (new["start"], new["end"]))
            cursor = new["start"]
            for word in new["words"]:
                self.assertLessEqual(cursor, word["start"])
                self.assertLess(word["start"], word["end"])
                cursor = word["end"]
            self.assertLessEqual(cursor, new["end"])
        export(self.root, corrected)
        self.assertEqual(tokens(inspect(self.root, 16)), tokens(corrected))

    def test_different_verse_with_same_audio_keeps_words(self):
        self.rows[1] = line(11.5, "trên đường về ta đang hát", 0.45)
        self.assertEqual(repair(self.wav, self.rows), self.rows)

    def test_unrelated_audio_and_silence_do_not_transfer_text(self):
        self.x[10 * RATE :] = np.random.default_rng(4).normal(0, 1000, 6 * RATE)
        self.write_audio()
        self.assertEqual(repair(self.wav, self.rows), self.rows)
        self.x.fill(0)
        self.write_audio()
        self.assertEqual(repair(self.wav, self.rows), self.rows)

    def test_anchor_timing_and_protected_words(self):
        self.rows[1]["words"][-1]["probability"] = 0.99
        self.assertEqual(repair(self.wav, self.rows), self.rows)
        self.rows[1] = line(12.5, self.rows[1]["text"], 0.55)
        self.assertEqual(repair(self.wav, self.rows), self.rows)

    def test_missing_confidence_or_insufficient_gain(self):
        self.assertEqual(repair(self.wav, self.rows, {"min_gain": 0.4}), self.rows)
        del self.rows[0]["words"][1]["probability"]
        self.assertEqual(repair(self.wav, self.rows), self.rows)

    def test_corroborated_original_wins(self):
        self.x = np.concatenate((self.x, np.zeros(RATE * 10)))
        self.write_audio()
        self.rows.append(line(21.5, self.rows[1]["text"], 0.99))
        self.assertEqual(repair(self.wav, self.rows), self.rows)

    def test_second_repeat_can_restore_a_protected_endpoint_only(self):
        self.x = np.concatenate((self.x, np.zeros(RATE * 4), self.x[: RATE * 6]))
        self.write_audio()
        target = line(21.5, "red blue stars shine so bright", 0.55)
        target["words"][-1]["probability"] = 0.99
        source = line(1.5, "red blue clouds shine so", 0.97)
        candidate = line(11.5, "red blue clouds shine so bright", 0.93)
        rows = [source, candidate, target]
        corrected = repair(self.wav, rows)
        self.assertEqual(corrected[-1]["text"], candidate["text"])
        self.assertAlmostEqual(corrected[-1]["chorus"]["shift_seconds"], -10)
        rows[1] = line(11.5, "red blue sparks shine so bright", 0.93)
        self.assertEqual(repair(self.wav, rows), rows)

    def test_empty_and_invalid_audio_format(self):
        self.assertEqual(repair(self.wav, []), [])
        self.write_audio(8000)
        with self.assertRaisesRegex(ValueError, "16 kHz"):
            repair(self.wav, self.rows)
