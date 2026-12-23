"""Routing, validation and clean-install checks for the two song engines."""

import os
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from integration.vocal_bridge import ENGINE_LABELS, is_experiment, run_backend
from lyrics.common import C, save
from lyrics.engine_eval import check_routes, frozen_routes
from lyrics.engines import engine_config, route
from lyrics.specialist import prepare_language


class Engines(unittest.TestCase):
    def test_editor_reports_current_language_and_tempo(self):
        command = [
            sys.executable,
            "-c",
            'print("engine vi large-v3\\nprivate.wav first_pass\\noverlap vi 70.0 3\\ntempo vi 0.9")',
        ]
        lines = []
        run_backend(command, Path.cwd(), os.environ, lines.append)
        self.assertEqual(
            lines,
            [
                ENGINE_LABELS["engine:vi"],
                "Đang nghe chồng đoạn từ 01:10",
                "Nhạc Việt · Đang nghe lại ở tốc độ 0,9×",
            ],
        )
        command[-1] = (
            'import sys; sys.stderr.write("!" * 65536); sys.exit("error detail")'
        )
        with self.assertRaisesRegex(RuntimeError, "error detail"):
            run_backend(command, Path.cwd(), os.environ, None)

    def test_language_routing_without_local_trials(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(C["batch"], output=tmp):
            cfg = engine_config("auto")
            en = route(cfg, "en")
            vi = route(cfg, "vi")
            self.assertIn("overlap", en)
            self.assertIn("tempo", vi["overlap"])
            self.assertNotIn("tempo", en["overlap"])
            self.assertEqual(en["language"], "en")
            self.assertEqual(vi["language"], "vi")
            self.assertIn("tempo", cfg["overlap"])
            self.assertEqual(cfg["language"], "auto")
            self.assertNotEqual(
                engine_config("vi")["output"], engine_config("en")["output"]
            )
            for name in ("en", "vi", "auto"):
                self.assertTrue(is_experiment("engine:" + name))
            self.assertFalse(is_experiment("engine:../vi"))
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_incompatible_options(self):
        with self.assertRaises(ValueError):
            engine_config("vi", "en")
        with self.assertRaises(ValueError):
            engine_config("auto", "es")
        self.assertEqual(engine_config("vi", "auto")["language"], "vi")
        self.assertEqual(engine_config("auto", "en")["language"], "en")

    def test_historical_routes_are_independent_of_new_profile(self):
        profiles = C["trials"]["bilingual"]["profiles"]
        choice = {"profiles": profiles, "routes": frozen_routes(profiles)}
        cfg = check_routes(choice, profiles)
        self.assertNotIn("overlap", route(cfg, "vi"))
        self.assertNotIn("tempo", route(cfg, "en")["overlap"])
        with self.assertRaisesRegex(ValueError, "changed"):
            check_routes(choice)
        with self.assertRaisesRegex(ValueError, "disagree"):
            route(dict(cfg, engine_profiles={"en": "vi_tempo"}), "en")

    def test_reject_changed_profiles(self):
        cfg = {
            "routes": deepcopy(frozen_routes()),
            "profiles": {k: C["engines"][k] for k in ("vi", "en")},
        }
        check_routes(cfg)
        cfg["routes"]["vi"]["chorus"]["min_gain"] = 42
        with self.assertRaisesRegex(ValueError, "changed"):
            check_routes(cfg)

    def test_train_subset_cannot_include_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save(
                root / "manifest.jsonl",
                '{"language":"vi","split":"test","group":"test"}',
            )
            with self.assertRaises(ValueError):
                prepare_language(root, root / "dest", "vi")
            self.assertFalse((root / "dest").exists())

    def test_reject_alignment_after_voice_or_language_change(self):
        from lyrics.common import digest
        from lyrics.pilot_data import checked_alignment

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "alignment").mkdir()
            ref = folder / "reference.txt"
            wav = folder / "vocals.wav"
            ref.write_text(encoding="utf-8", newline="\n", data="xin chào")
            wav.write_bytes(b"first")
            song = {"language": "vi", "id": "a" * 16, "reference_sha256": digest(ref)}
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                checked_alignment(folder, song)
            save(
                folder / "alignment/complete.json",
                [digest(wav), {"language": "vi"}, ""],
            )
            save(folder / "alignment/asr.json", {"language": "vi", "lines": []})
            self.assertEqual(checked_alignment(folder, song), [])
            with self.assertRaisesRegex(ValueError, "language"):
                checked_alignment(folder, dict(song, language="en"))
            wav.write_bytes(b"second")
            with self.assertRaisesRegex(ValueError, "Vocals changed"):
                checked_alignment(folder, song)

    def test_language_detection_does_not_use_folder_language(self):
        from lyrics.language_check import measure

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            key = "a" * 16
            song = root / key
            song.mkdir()
            cfg = engine_config("auto")
            save(root / "songs.json", [{"id": key, "language": "vi"}])
            save(song / "metadata.json", {"title": "Track"})
            save(song / "separation.state.json", [key, cfg["separator"]])
            (song / "vocals.wav").write_bytes(b"audio")
            with patch(
                "lyrics.language_check.detect_song_language",
                return_value={"language": "en"},
            ) as detect:
                result = measure(root, cfg)
                detect.assert_called_once_with(song / "vocals.wav", "auto", cfg)
                self.assertEqual(result["counts"]["vi"], {"correct": 0, "total": 1})
