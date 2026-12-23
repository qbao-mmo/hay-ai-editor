import unittest

from lyrics.common import C
from lyrics.sync import opens_line, reflow


def words(text, step=0.3):
    return [
        {"word": " " + w, "start": i * step, "end": i * step + step, "probability": 0.9}
        for i, w in enumerate(text.split())
    ]


class Reflow(unittest.TestCase):
    def test_breaks_before_capitalised_phrase(self):
        # Continuous singing, no pauses or punctuation: the capital letter marks
        # where Whisper started a new phrase.
        text = (
            "chiếc thuyền nhỏ trôi qua dòng sông "
            "Buổi sáng trời trong ta ra vườn hái quả"
        )
        lines = [r["text"] for r in reflow([{"words": words(text)}], C)]
        self.assertIn("Buổi sáng trời trong ta ra vườn hái quả", lines)
        self.assertTrue(all(not line.endswith(" Buổi") for line in lines))

    def test_english_pronoun_is_not_a_phrase_start(self):
        self.assertFalse(opens_line(" I"))
        self.assertFalse(opens_line(" I'm"))
        self.assertTrue(opens_line(" Picture"))
        self.assertTrue(opens_line(" “Mưa"))
        self.assertFalse(opens_line(" anh"))

    def test_keeps_every_word(self):
        text = "Con mèo vàng nằm ngủ bên hiên nhà suốt buổi trưa hè Tiếng ve kêu vang"
        rows = reflow([{"words": words(text)}], C)
        self.assertEqual(" ".join(r["text"] for r in rows), text)


if __name__ == "__main__":
    unittest.main()
