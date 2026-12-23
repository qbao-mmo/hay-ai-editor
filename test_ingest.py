"""Local-only checks for metadata, LRC and candidate selection."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lyrics.common import C
from lyrics.ingest import discover, identity, parse


class IngestTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.audio = Path(tmp.name) / "Track.wav"
        self.local = self.audio.with_suffix(".txt")
        self.lrc = self.audio.with_suffix(".lrc")
        self.meta = {
            "title": "Track",
            "artist": "Artist",
            "duration": 100,
            "name": self.audio.name,
        }
        self.item = {
            "id": 1,
            "trackName": "Track",
            "artistName": "Artist",
            "duration": 100,
        }

    def find(self, **fields):
        with patch("lyrics.ingest.search", return_value=[dict(self.item, **fields)]):
            return discover(self.audio, self.meta, C, True)

    def test_clean_metadata_preserves_words(self):
        self.assertEqual(
            identity("Artist - Happy Birthday (HD) [Official Music Video]", {}),
            ("Artist", "Happy Birthday"),
        )
        self.assertEqual(
            identity("Track", {"TITLE": "Happy Birthday [1080p]", "ARTIST": "Singer"}),
            ("Singer", "Happy Birthday"),
        )
        self.assertEqual(identity("A - 4Kids [HD]", {}), ("A", "4Kids"))

    def test_offset_applies_once_to_all_repeated_lines(self):
        rows = parse("[ti:Song]\n[00:05.20][00:30]<00:05.2>Xin chào\n[OFFSET:+1500]")
        self.assertEqual(
            rows,
            [{"start": 3.7, "text": "Xin chào"}, {"start": 28.5, "text": "Xin chào"}],
        )
        self.assertEqual(parse("[offset:-300]\n[00:01.08]hi")[0]["start"], 1.38)
        self.assertEqual(parse("[Verse 1]\nhello"), [{"start": None, "text": "hello"}])

    def test_invalid_timing_cannot_become_plain_text(self):
        for tag in (
            "[00:76]",
            "[00:xx]",
            "[00:01",
            "[00:10]<00:60>",
            "[offset:abc]",
            "[offset:+1001][00:01]",
            "[offset:1][offset:1]",
        ):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                parse(tag + "hello")
        self.lrc.write_text(encoding="utf-8", newline="\n", data="No line timestamps")
        self.assertIn("timing", discover(self.audio, self.meta, C, False)["flags"])

    def test_malformed_synced_variants_fall_back_to_plain(self):
        for bad in ("[00:60]bad", "[00:xx]bad", "no timestamps", "[00:02]one\ntwo"):
            with self.subTest(bad=bad):
                result = self.find(syncedLyrics=bad, plainLyrics="right words")
                self.assertEqual(result["lines"], parse("right words"))
                self.assertTrue(result["errors"])
                self.assertFalse(result["flags"])
        self.lrc.write_text(encoding="utf-8", newline="\n", data="[00:60]bad")
        self.local.write_text(encoding="utf-8", newline="\n", data="local words")
        result = discover(self.audio, self.meta, C, False)
        self.assertEqual(result["source"], str(self.local))
        self.assertTrue(result["errors"])

    def test_remote_metadata_cannot_override_conflicting_local(self):
        self.local.write_text(encoding="utf-8", newline="\n", data="Mùa hè năm ấy")
        result = self.find(syncedLyrics="[00:01]entirely different lyrics")
        self.assertEqual(result["source"], str(self.local))
        self.assertIn("source conflict", result["flags"])
        self.assertEqual(result["score"], 0)
        self.assertEqual(result["conflicts"][0]["candidate"], "lrclib:1")
        self.assertEqual(result["conflicts"][0]["similarity"], 0)

    def test_second_search_can_supply_compatible_synced_words(self):
        self.local.write_text(encoding="utf-8", newline="\n", data="Mùa hè\nnăm ấy")
        first = dict(self.item, syncedLyrics="[00:01]wrong")
        second = dict(self.item, id=2, syncedLyrics="[00:09]MÙA HÈ, năm ấy!")
        with patch("lyrics.ingest.search", side_effect=[[first], [second]]):
            result = discover(self.audio, self.meta, C, True)
        self.assertEqual(result["source"], "lrclib:2")
        self.assertEqual(result["lines"][0]["start"], 9)
        self.assertEqual(result["flags"], [])
        self.assertEqual(result["conflicts"][0]["candidate"], "lrclib:1")

    def test_inconsistent_synced_and_plain_sources_require_review(self):
        result = self.find(syncedLyrics="[00:02]hello", plainLyrics="goodbye")
        self.assertIn("source conflict", result["flags"])
        self.local.write_text(encoding="utf-8", newline="\n", data="goodbye")
        self.lrc.write_text(encoding="utf-8", newline="\n", data="[00:02]hello")
        with patch("lyrics.ingest.search", side_effect=AssertionError):
            result = discover(self.audio, self.meta, C, True)
        self.assertIn("source conflict", result["flags"])
        self.assertEqual(result["source"], str(self.lrc))

    def test_threshold_uses_normalized_words(self):
        self.local.write_text(encoding="utf-8", newline="\n", data="Xin chào em")
        item = dict(self.item, syncedLyrics="[00:02]xin chào anh")
        with patch("lyrics.ingest.search", return_value=[item]):
            allowed = discover(self.audio, self.meta, dict(C, min_similarity=0.6), True)
            rejected = discover(
                self.audio, self.meta, dict(C, min_similarity=0.7), True
            )
        self.assertEqual(allowed["source"], "lrclib:1")
        self.assertFalse(allowed["flags"])
        self.assertEqual(rejected["source"], str(self.local))
        self.assertAlmostEqual(rejected["score"], 2 / 3)
