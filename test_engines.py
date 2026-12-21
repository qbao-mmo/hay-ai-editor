"""Routing, validation and clean-install checks for the two song engines."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from integration.vocal_bridge import is_experiment
from lyrics.common import C, save
from lyrics.engine_eval import check_routes, frozen_routes
from lyrics.engines import engine_config, route
from lyrics.specialist import prepare_language


class Engines(unittest.TestCase):
    def test_language_routing_without_local_trials(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(C["batch"], output=tmp):
            cfg = engine_config("auto")
            en = route(cfg, "en")
            vi = route(cfg, "vi")
            self.assertIn("overlap", en)
            self.assertNotIn("overlap", vi)
            self.assertEqual(en["language"], "en")
            self.assertEqual(vi["language"], "vi")
            self.assertNotIn("overlap", cfg)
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
