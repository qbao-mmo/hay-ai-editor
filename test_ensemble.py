import unittest

import numpy as np

from lyrics.common import C
from lyrics.ensemble import combine


def view(text, start=10.0, step=0.5, p=0.9):
    words = [
        dict(word=t, start=start + i * step, end=start + i * step + 0.4, probability=p)
        for i, t in enumerate(text.split())
    ]
    return {"segments": [dict(words=words, text=text, start=words[0]["start"], end=words[-1]["end"])]}


class EnsembleTest(unittest.TestCase):
    stem = np.full(16000 * 40, 0.1, dtype=np.float32)
    c = dict(C, ensemble=dict(time_tolerance=1.2, silence=0.5, margin=0.05, gap_seconds=5.0, gap_words=3))

    def run_vote(self, base, views):
        out = combine(view(*base)["segments"], [view(*v) for v in views], self.stem, self.c)
        words = [w for r in out["lines"] for w in r["words"]]
        self.assertTrue(all(a["start"] <= b["start"] for a, b in zip(words, words[1:])))
        self.assertTrue(all(w["end"] >= w["start"] and "view" not in w for w in words))
        return " ".join(w["word"] for w in words), out

    def test_majority_fixes_misheard_word(self):
        text, out = self.run_vote(("anh vùng trốn đi",), [("anh vùi chôn đi",), ("anh vùi chôn đi",)])
        self.assertEqual(text, "anh vùi chôn đi")
        self.assertEqual(out["changed"], 2)

    def test_single_equal_view_cannot_override_primary(self):
        text, _ = self.run_vote(("anh vùi chôn đi",), [("anh vùng trốn đi",)])
        self.assertEqual(text, "anh vùi chôn đi")

    def test_supplies_line_the_primary_dropped(self):
        text, _ = self.run_vote(("câu hai đây", 20.0), [("câu đầu tiên", 10.0), ("câu đầu tiên", 10.1)])
        self.assertEqual(text, "câu đầu tiên câu hai đây")

    def test_lone_extra_word_is_rejected(self):
        text, _ = self.run_vote(("anh đi xa",), [("anh đi xa rồi",), ("anh đi xa",)])
        self.assertEqual(text, "anh đi xa")


if __name__ == "__main__":
    unittest.main()
