"""Regression checks for aligning a supplied lyric separately from blind ASR."""

import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from lyrics.__main__ import align_engine, main
from lyrics.common import C, digest, read, save
from lyrics.engines import engine_config, profile
from lyrics.guided import RATE, locate, plan, synchronize, voiced_span
from lyrics.ingest import parse
from lyrics.listen import package, sources
from lyrics.rescore import score
from lyrics.sync import tokens


def word(label, start):
    return {"word": label, "start": start, "end": start + 0.3, "probability": 0.95}


def hypothesis():
    words = [word("mây", 0.5), word("trắng", 0.8), word("gió", 3.2), word("về", 3.5)]
    return {
        "language": "vi",
        "lines": [
            {"text": "mây trắng gió về", "start": 0.5, "end": 3.8, "words": words}
        ],
    }


def force(wav, prompts, observed, c, *, samples):
    t = prompts[0]["start"]
    words = [word(label, t + i * 0.30) for i, label in enumerate(tokens(prompts))]
    return [{"words": words}]


class Guided(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = profile("vi")
        self.hyp = hypothesis()
        save(self.root / "timed.json", self.hyp)
        save(self.root / "metadata.json", {"title": "Mây"})
        self.reference = self.root / "input.lrc"
        self.reference.write_text(encoding="utf-8", newline="\n", data="[00:00.25]Mây-trắng!\n[00:03.00]Gió về?\n")
        for name in ["mix.wav", "vocals.wav"]:
            with wave.open(str(self.root / name), "wb") as wav:
                wav.setparams((1, 2, RATE, 0, "NONE", ""))
                wav.writeframes(bytes([35, 2]) * RATE * 5)

    def run_alignment(self):
        return synchronize(self.root, self.reference, self.hyp, self.cfg)

    def test_preserves_times_diacritics_and_hyphenated_spelling(self):
        with patch("lyrics.guided.align", side_effect=force):
            out = self.run_alignment()
        self.assertEqual(
            parse((out / "lyrics.words.lrc").read_text(encoding="utf-8")),
            parse(self.reference.read_text(encoding="utf-8")),
        )
        self.assertEqual(read(out / "complete.json")["pinned"], True)
        self.assertFalse((self.root / "blind").exists())
        self.assertEqual(read(self.root / "timed.json"), self.hyp)

    def test_interruption_resume_and_voice_invalidation(self):
        with (
            patch(
                "lyrics.guided.align",
                side_effect=[
                    force(
                        None,
                        parse(self.reference.read_text(encoding="utf-8"))[:1],
                        None,
                        None,
                        samples=None,
                    ),
                    RuntimeError("interrupt"),
                ],
            ),
            self.assertRaisesRegex(RuntimeError, "interrupt"),
        ):
            self.run_alignment()
        folder = self.root / "guided" / digest(self.reference)
        self.assertFalse((folder / "complete.json").exists())
        with patch("lyrics.guided.align", side_effect=force) as fn:
            self.run_alignment()
            self.run_alignment()
            self.assertEqual(fn.call_count, 1)
            with (self.root / "vocals.wav").open("r+b") as f:
                f.seek(-2, 2)
                f.write(bytes([8, 0]))
            self.run_alignment()
            self.assertEqual(fn.call_count, 3)

    def test_missing_middle_and_intro_use_voice_not_silence(self):
        cfg = dict(self.cfg, min_similarity=0.4)
        rows = parse("hát\nmây trắng\nlặng\ngió về\nnào")
        obs = hypothesis()["lines"]
        for idx, t in enumerate([3, 3.5, 11, 11.5]):
            obs[0]["words"][idx] = word(["mây", "trắng", "gió", "về"][idx], t)
        ref, _ = locate(rows, obs, 16, cfg)
        x = np.zeros(16 * RATE, dtype=np.float32)
        x[RATE : 2 * RATE] = x[7 * RATE : 8 * RATE] = x[14 * RATE : 15 * RATE] = 0.3
        blocks = list(plan(ref, 16, cfg, x))
        self.assertEqual(
            [(a, b) for a, b, _, _ in blocks], [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5)]
        )
        for block, t in zip(blocks[::2], [1, 7, 14], strict=True):
            self.assertLessEqual(block[2], t)
            self.assertGreaterEqual(block[3], t + 1)
        with self.assertRaises(ValueError):
            voiced_span(x, 4, 5, C)

    def test_mismatch_malformed_timing_and_promo_rejected(self):
        with patch("lyrics.guided.align") as fn:
            for text in (
                "",
                "sai bài",
                "[00:00.3]mây trắng\ngió về",
                "[00:00.4]mây trắng\n[00:00.4]gió về",
                "[00:08.1]mây trắng gió về",
                "mây trắng gió về subscribe",
            ):
                self.reference.write_text(encoding="utf-8", newline="\n", data=text)
                with self.assertRaises(ValueError):
                    self.run_alignment()
            fn.assert_not_called()

    def test_engine_runs_blind_before_explicit_alignment(self):
        cfg = engine_config("auto")
        with (
            patch("lyrics.__main__.process", return_value=self.root) as infer,
            patch("lyrics.guided.align", side_effect=force),
        ):
            output = align_engine(self.root / "mix.wav", cfg, self.reference)
        infer.assert_called_once_with(self.root / "mix.wav", "infer", False, cfg)
        self.assertEqual(read(output / "complete.json")["language"], "vi")
        with self.assertRaises(ValueError):
            align_engine(
                self.root / "mix.wav", cfg, refs=[self.reference, self.reference]
            )

    def test_listener_exports_are_not_accepted_for_blind_wer(self):
        with patch("lyrics.guided.align", side_effect=force):
            out = self.run_alignment()
        archive = self.root / "package.zip"
        package(archive, sources(None, [out]))
        with ZipFile(archive) as z:
            z.extractall(self.root)
        track = self.root / "Nghe-thu" / "01"
        self.assertIn("Lời đã cung cấp", (track / "index.html").read_text(encoding="utf-8"))
        with self.assertRaisesRegex(ValueError, "blind recognition"):
            score(track, self.reference)

    def test_automatic_downloads_keep_blind_and_guided_results_separate(self):
        inbox = self.root / "inbox"
        inbox.mkdir()
        audio = inbox / "test.wav"
        shutil.copyfile(self.root / "mix.wav", audio)
        shutil.copyfile(audio, inbox / "partial.crdownload.wav")
        output = self.root / "output"
        dest = output / digest(audio)[:16]
        ref = audio.with_suffix(".lrc")
        with (
            patch.dict(C, output=str(output), downloads=str(inbox), stable_seconds=0),
            patch("sys.argv", ["lyrics", "run", "--engine", "auto"]),
            patch(
                "lyrics.__main__.isolate",
                side_effect=lambda p, t, c: shutil.copyfile(p, t),
            ),
            patch(
                "lyrics.__main__.detect_song_language", return_value={"language": "vi"}
            ),
            patch("lyrics.__main__.transcribe", return_value=self.hyp) as recognize,
            patch("lyrics.__main__.recover", return_value=self.hyp),
            patch("lyrics.__main__.trim_silent_words", return_value=self.hyp),
            patch("lyrics.loops.clean_output", return_value=self.hyp),
            patch("lyrics.overlap.refine", return_value=self.hyp["lines"]) as refine,
            patch("lyrics.chorus.repair", side_effect=lambda path, lines, c: lines),
            patch("lyrics.guided.align", side_effect=force) as align,
        ):
            self.assertEqual(main(), 0)
            self.assertEqual(read(dest / "pair.json")["flags"], ["missing"])
            original = digest(dest / "blind/lyrics.txt")
            shutil.copyfile(self.reference, ref)
            self.assertEqual(main(), 0)
            self.assertEqual(read(dest / "comparison.json")["engine"], "vi")
            self.assertTrue((dest / "aligned.state.json").exists())
            self.assertFalse((dest / "approved.json").exists())
            notes = dest / "synced/lyrics.notes.txt"
            notes.write_text(encoding="utf-8", newline="\n", data="manual notes")
            self.assertEqual(
                (dest / "synced/lyrics.txt").read_text(encoding="utf-8").splitlines(),
                ["Mây-trắng!", "Gió về?"],
            )
            ref.write_text(encoding="utf-8", newline="\n", data="[00:01.0]Unrelated recording")
            self.assertEqual(main(), 0)
            self.assertIn("text mismatch", read(dest / "comparison.json")["flags"])
            self.assertFalse((dest / "aligned.state.json").exists())
            self.assertFalse((dest / "synced/lyrics.txt").exists())
            self.assertEqual(notes.read_text(encoding="utf-8"), "manual notes")
            self.assertEqual(original, digest(dest / "blind/lyrics.txt"))
            self.assertEqual(recognize.call_count, 1)
            self.assertEqual(refine.call_count, 1)
            self.assertEqual(align.call_count, 2)
            self.assertEqual(len((output / "events.jsonl").read_text(encoding="utf-8").splitlines()), 3)
