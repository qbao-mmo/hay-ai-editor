"""Input integrity checks without network, model weights or real recordings."""

import json
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from lyrics.benchmark import benchmark, records
from lyrics.common import C, digest, read, save
from lyrics.holdout import prepare
from lyrics.sync import export


class HoldoutIntegrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.index = self.root / "test.jsonl"
        self.report = self.root / "results/benchmark.json"
        self.cfg = dict(C, output=str(self.report.parent), adapter="")
        for n, name in enumerate(("vi/Một", "en/Two")):
            audio = self.root / (name + ".wav")
            audio.parent.mkdir()
            with wave.open(str(audio), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", ""))
                stream.writeframes(bytes([n, 0]) * 16000)
            audio.with_suffix(".txt").write_text(encoding="utf-8", newline="\n", data="song")
        self.assertEqual(prepare(self.root, self.cfg), 2)
        self.items = records(self.index)

    def write_index(self):
        save(self.index, "".join(json.dumps(row) + "\n" for row in self.items))

    def fake_infer(self, audio, mode, online, c):
        self.assertEqual(mode, "infer")
        self.assertFalse(online)
        folder = Path(c["output"]) / digest(audio)[:16]
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(audio, folder / "mix.wav")
        lines = [
            {
                "start": 0,
                "end": 0.5,
                "text": "song",
                "words": [{"word": "song", "start": 0, "end": 0.5}],
            }
        ]
        export(folder / "blind", lines)
        save(folder / "timed.json", {"lines": lines})
        return folder

    def test_hashes_recorded_and_groups_editable(self):
        for row in self.items:
            for field in ("audio", "reference"):
                self.assertEqual(row[field + "_sha256"], digest(self.root / row[field]))
        self.items[0]["group"] = "corrected"
        self.write_index()
        with patch("lyrics.benchmark.process", side_effect=self.fake_infer):
            benchmark(self.index, self.cfg)
        report = read(self.report)
        self.assertEqual(report["input_integrity"], "pinned")
        self.assertEqual(report["songs"][0]["group"], "corrected")
        self.assertEqual(report["index_sha256"], digest(self.index))

    def test_automatic_evaluation_counts_wrong_routes_without_using_answer(self):
        cfg = dict(self.cfg, engine="auto", language="auto")

        def automatic(audio, mode, online, c):
            self.assertEqual(c["language"], "auto")
            folder = self.fake_infer(audio, mode, online, c)
            timed = read(folder / "timed.json")
            timed["language"] = "en"
            save(folder / "timed.json", timed)
            save(folder / "language.json", {"language": "en"})
            return folder

        with patch("lyrics.benchmark.process", side_effect=automatic):
            benchmark(self.index, cfg, auto_language=True)
        self.assertFalse(self.report.exists())
        report = read(self.report.with_name("benchmark-auto.json"))
        self.assertEqual(report["language_detection"]["accuracy"], 0.5)
        self.assertEqual(
            report["language_detection"]["counts_by_true_then_predicted"]["vi"]["en"], 1
        )
        self.assertEqual(report["summary"]["total_songs"], 2)
        self.assertEqual(report["by_language"]["vi"]["total_songs"], 1)
        self.assertNotIn("line_hits", report["summary"])

    def test_auto_evaluation_preflight_requires_labels_and_detector(self):
        with patch("lyrics.benchmark.process") as run:
            with self.assertRaisesRegex(ValueError, "routed"):
                benchmark(self.index, self.cfg, auto_language=True)
            del self.items[-1]["language"]
            self.write_index()
            with self.assertRaisesRegex(ValueError, "ground-truth"):
                benchmark(self.index, dict(self.cfg, engine="auto"), auto_language=True)
            run.assert_not_called()

    def test_same_reference_under_another_name_rejected_before_trial(self):
        from lyrics.provenance import membership

        duplicate = self.root / self.items[1]["reference"]
        duplicate.write_text(encoding="utf-8", newline="\n", data="[00:00.25] SONG!")
        prepare(self.root, self.cfg)
        excluded = dict(membership([]), lyrics=[])
        with (
            patch(
                "lyrics.benchmark.fresh_trial",
                return_value=(self.cfg, excluded, "test"),
            ),
            patch("lyrics.benchmark.process") as run,
            self.assertRaisesRegex(ValueError, "Repeated full lyrics"),
        ):
            benchmark(self.index, self.cfg, trial="bilingual_v2")
        run.assert_not_called()
        self.assertFalse(self.report.exists())

    def test_manual_and_mixed_indexes_report_unpinned_rows(self):
        with patch("lyrics.benchmark.process", side_effect=self.fake_infer):
            for i, expected in enumerate(("mixed", "unpinned")):
                del self.items[i]["audio_sha256"]
                del self.items[i]["reference_sha256"]
                self.write_index()
                benchmark(self.index, self.cfg)
                report = read(self.report)
                self.assertEqual(report["input_integrity"], expected)
                self.assertFalse(report["songs"][i]["pinned"])
                self.assertEqual(
                    report["songs"][i]["audio_sha256"],
                    digest(self.root / self.items[i]["audio"]),
                )

    def test_partial_pins_rejected(self):
        del self.items[-1]["reference_sha256"]
        self.write_index()
        with patch("lyrics.benchmark.process") as run:
            with self.assertRaisesRegex(ValueError, "unpinned evaluation reference"):
                benchmark(self.index, self.cfg)
            run.assert_not_called()

    def test_modified_last_pair_rejected_before_first_inference(self):
        with patch("lyrics.benchmark.process") as run:
            for field in ("audio", "reference"):
                with self.subTest(field=field):
                    path = self.root / self.items[-1][field]
                    contents = path.read_bytes()
                    path.write_bytes(contents + b"changed")
                    with self.assertRaisesRegex(ValueError, "Changed"):
                        benchmark(self.index, self.cfg)
                    path.write_bytes(contents)
                    run.assert_not_called()
                    self.assertFalse(self.report.exists())

    def test_changes_during_inference_prevent_publication(self):
        for i in (0, 1):
            for field in ("audio", "reference"):
                with self.subTest(item=i, field=field):
                    path = self.root / self.items[i][field]
                    contents = path.read_bytes()

                    def mutate_other(audio, *args, index=i, target=path):
                        if audio == self.root / self.items[1 - index]["audio"]:
                            target.write_bytes(b"changed")
                        return self.fake_infer(audio, *args)

                    with patch(
                        "lyrics.benchmark.process", side_effect=mutate_other
                    ) as run:
                        with self.assertRaisesRegex(ValueError, "Changed"):
                            benchmark(self.index, self.cfg)
                        self.assertEqual(run.call_count, 2 - i)
                    path.write_bytes(contents)
                    self.assertFalse(self.report.exists())

    def test_failed_regeneration_blocks_previous_index_until_rebuilt(self):
        original = self.index.read_bytes()
        broken = self.root / "vi/incomplete.wav"
        broken.write_bytes(b"new")
        with self.assertRaisesRegex(ValueError, "Thiếu lời"):
            prepare(self.root, self.cfg)
        self.assertEqual(self.index.read_bytes(), original)
        with patch("lyrics.benchmark.process", side_effect=self.fake_infer) as run:
            with self.assertRaisesRegex(ValueError, "Incomplete holdout"):
                benchmark(self.index, self.cfg)
            run.assert_not_called()
            broken.unlink()
            prepare(self.root, self.cfg)
            benchmark(self.index, self.cfg)
            self.assertTrue(self.report.is_file())

    def test_changed_reference_during_preparation_blocks_scoring(self):
        def read_and_change(path):
            old = path.read_text(encoding="utf-8")
            path.write_text(encoding="utf-8", newline="\n", data="updated")
            return old

        with (
            patch("lyrics.holdout.read_lyrics", side_effect=read_and_change),
            self.assertRaisesRegex(ValueError, "Changed"),
        ):
            prepare(self.root, self.cfg)
        with self.assertRaisesRegex(ValueError, "Incomplete holdout"):
            benchmark(self.index, self.cfg)

    def test_index_changed_during_run_is_not_published(self):
        def mutate_index(*args):
            self.index.write_text(encoding="utf-8", newline="\n", data=self.index.read_text(encoding="utf-8") + "\n")
            return self.fake_infer(*args)

        with (
            patch("lyrics.benchmark.process", side_effect=mutate_index),
            self.assertRaisesRegex(ValueError, "index changed"),
        ):
            benchmark(self.index, self.cfg)
        self.assertFalse(self.report.exists())
