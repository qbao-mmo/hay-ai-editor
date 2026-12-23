import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from lyrics.common import C
from lyrics.engines import profile
from lyrics.overlap import consensus
from lyrics.rescore import score
from lyrics.sync import export
from lyrics.tempo import RATE, level, original_times, views

OVERLAP = C["trials"]["vi_tempo"]["overlap"]
OPTS = OVERLAP["tempo"]


def line(label="mưa", t=0.5, p=0.9):
    word = {"word": label, "start": t, "end": t + 0.4, "probability": p}
    return {"text": label, "start": t, "end": t + 0.4, "words": [word]}


class TempoTests(unittest.TestCase):
    def test_gain_and_silence(self):
        quiet = np.full(RATE, 0.01, dtype=np.float32)
        louder = level(quiet, OPTS)
        self.assertTrue(np.all(louder > quiet))
        self.assertTrue(
            np.all(louder <= quiet * (10 ** (OPTS["max_gain_db"] / 20)) + 1e-7)
        )
        self.assertTrue(np.allclose(level(quiet * 0.01, OPTS), quiet * 0.01))
        self.assertFalse(np.any(level(np.zeros(13), OPTS)))
        transient = np.r_[quiet, -1.0, quiet]
        self.assertTrue(np.all(np.abs(level(transient, OPTS)) <= 1))
        with self.assertRaises(ValueError):
            level(quiet, dict(OPTS, frame_seconds=0))

    def test_restore_original_clock(self):
        raw = [line(), line("gió", t=2)]
        result = original_times(raw, 1.5, 1)
        self.assertEqual(len(result), 1)
        self.assertEqual((result[0]["start"], result[0]["end"]), (0.75, 1))
        self.assertEqual(result[0]["words"][0]["end"], 1)
        self.assertEqual(raw[0]["start"], 0.5)
        self.assertAlmostEqual(original_times(raw, 0.8, 3)[1]["words"][0]["start"], 1.6)

    def test_cached_per_speed(self):
        with (
            TemporaryDirectory() as tmp,
            patch("lyrics.tempo.decode", return_value=np.ones((1, RATE))) as load,
            patch("lyrics.tempo.transcribe", return_value={"lines": [line()]}) as model,
        ):
            folder = Path(tmp)
            wav = folder / "stem.wav"
            wav.write_bytes(b"source")
            cfg = dict(
                profile("vi"),
                overlap=dict(OVERLAP, tempo=dict(OPTS, speeds=[1.0, 1.2])),
            )
            first = list(views(wav, folder, cfg))
            self.assertEqual(first, list(views(wav, folder, cfg)))
            self.assertEqual(load.call_count, 1)
            self.assertEqual(model.call_count, 2)
            self.assertAlmostEqual(first[1]["segments"][0]["start"], 0.6)
            cfg["overlap"]["tempo"]["speeds"] = [1.0, 0.9]
            list(views(wav, folder, cfg))
            self.assertEqual(model.call_count, 3)
            wav.write_bytes(b"changed")
            list(views(wav, folder, cfg))
            self.assertEqual(model.call_count, 5)
            for speeds in [[], [1, 1.0], [0.2], [3.0]]:
                cfg["overlap"]["tempo"]["speeds"] = speeds
                with self.assertRaises(ValueError):
                    list(views(wav, folder, cfg))

    def test_preserve_confident_word(self):
        cfg = dict(C, overlap=OVERLAP)
        extra = [{"segments": [line("mơ")]}] * 2
        for confidence, changed in [(0.96, 0), (0.7, 1)]:
            result = consensus([line(p=confidence)], extra, np.ones(RATE), cfg)
            self.assertEqual(result["changed"], changed)


class RescoreTests(unittest.TestCase):
    def test_compare_archive_only_for_changed_transcripts(self):
        from lyrics.listen import package

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "metadata.json").write_text(encoding="utf-8", newline="\n", data='{"title": "<title>"}')
            for src in ("mix.wav", "vocals.wav"):
                with wave.open(str(d / src), "wb") as wav:
                    wav.setparams((1, 2, RATE, 0, "NONE", ""))
                    wav.writeframes(bytes(4 * RATE))
            export(d / "new", [line()])
            with patch("lyrics.listen.sources", return_value=[(d, d / "old")]):
                for name, changed in [("gió", True), ("mưa", False)]:
                    export(d / "old", [line(name)])
                    target = d / (name + ".zip")
                    package(target, [(d, d / "new")], compare="old")
                    with ZipFile(target) as archive:
                        page = archive.read("Nghe-thu/01/index.html").decode()
                        self.assertIn("&lt;title&gt;", page)
                        self.assertEqual('id="version"' in page, changed)
                        self.assertEqual(
                            "Nghe-thu/01/previous/lyrics.lrc" in archive.namelist(),
                            changed,
                        )
                        self.assertEqual(page.count("<audio "), 1)
                        self.assertEqual(page.count("<section"), 1 + int(changed))

    def test_reviewed_timestamps_and_self_reference(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with wave.open(str(folder / "mix.wav"), "wb") as wav:
                wav.setparams((1, 2, RATE, 0, "NONE", ""))
                wav.writeframes(bytes(4 * RATE))
            export(folder, [line(), line("gió", 1.5)])
            ref = folder / "review.lrc"
            ref.write_text(encoding="utf-8", newline="\n", data="[00:00.60]mưa\n[00:00.85]gió\n")
            result = score(folder, ref)
            self.assertEqual(result["hits"], 1)
            self.assertEqual(result["wer"], 0)
            for invalid in ["mưa", "[00:02.0]mưa", "[00:00.2]mưa\n[00:00.2]gió"]:
                ref.write_text(encoding="utf-8", newline="\n", data=invalid)
                with self.assertRaises(ValueError):
                    score(folder, ref)
            for ext in ["lrc", "words.lrc"]:
                ref.write_bytes((folder / ("lyrics." + ext)).read_bytes())
                with self.assertRaisesRegex(ValueError, "prediction"):
                    score(folder, ref)
