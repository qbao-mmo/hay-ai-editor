import json
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from lyrics.augment import extend
from lyrics.common import digest
from lyrics.specialist import prepare_language


class Augment(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.out = self.root / "experiment"
        self.rows = []
        for n, split in enumerate(("train", "validation"), 1):
            f = self.root / split / "chunks" / "001.wav"
            f.parent.mkdir(parents=True)
            with wave.open(str(f), "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", ""))
                x = np.sin(2 * np.pi * 330 * n * np.arange(32000) / 16000)
                wav.writeframes((x * 10000).astype("<i2").tobytes())
            self.rows.append(
                {
                    "audio": str(f.relative_to(self.root)),
                    "group": split,
                    "language": "vi",
                    "split": split,
                    "text": "mưa",
                    "sha256": digest(f),
                }
            )
        self.manifest = self.root / "manifest.jsonl"
        self.manifest.write_text(encoding="utf-8", newline="\n", data="".join(json.dumps(r) + "\n" for r in self.rows))

    def prepare(self):
        return prepare_language(self.root, self.out, "vi", speeds=[0.9, 1.05])

    def test_split_and_resume(self):
        sha = digest(self.manifest)
        rows = self.prepare()
        self.assertEqual(self.rows, rows[:2])
        self.assertEqual(len(rows), 4)
        for row in rows[2:]:
            self.assertEqual(row["source_audio"], rows[0]["audio"])
            self.assertEqual(row["group"], "train")
            self.assertEqual(row["split"], "train")
            self.assertAlmostEqual(row["clip_seconds"], 2 / row["speed"], delta=0.1)
            self.assertFalse((self.root / row["audio"]).exists())
        self.assertFalse((self.out / "validation" / "augmented").exists())
        with patch("lyrics.augment.subprocess.run") as launch:
            self.assertEqual(rows, self.prepare())
            launch.assert_not_called()
        self.assertEqual(digest(self.manifest), sha)
        (self.out / rows[-1]["audio"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Changed tempo"):
            self.prepare()

    def test_forbidden_data_and_speeds(self):
        for speeds in ([1.0], [0.4], [1.1, 1.1]):
            with self.assertRaises(ValueError):
                extend(self.rows, self.out, speeds)
        for changes in ({"split": "test"}, {"source_audio": "already augmented"}):
            with self.assertRaisesRegex(ValueError, "development clips"):
                extend([dict(self.rows[0], **changes)], self.out, [0.9])
        self.assertFalse(self.out.exists())

    def test_wrong_or_missing_source(self):
        (self.root / self.rows[0]["audio"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Changed audio"):
            self.prepare()
        self.assertFalse(self.out.exists())
