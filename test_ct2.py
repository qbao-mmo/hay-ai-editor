import sys
import types
import unittest
from unittest.mock import patch

import numpy as np


class FakeWord:
    def __init__(self, word, start, end, probability):
        self.word, self.start, self.end, self.probability = word, start, end, probability


class FakeSegment:
    def __init__(self):
        self.start, self.end, self.text = 1.0, 2.0, " xin chào"
        self.avg_logprob, self.no_speech_prob = -0.2, 0.01
        self.words = [FakeWord(" xin", 1.0, 1.4, 0.9), FakeWord(" chào", 1.4, 2.0, 0.8)]


class FakeModel:
    calls = []

    def __init__(self, name, **kwargs):
        self.name = name

    def transcribe(self, audio, **kwargs):
        FakeModel.calls.append(kwargs)
        return iter([FakeSegment()]), types.SimpleNamespace(language="vi")

    def detect_language(self, audio=None, **kwargs):
        return "vi", 0.7, [("vi", 0.7), ("en", 0.2)]


class CT2Backend(unittest.TestCase):
    def setUp(self):
        sys.modules["faster_whisper"] = types.SimpleNamespace(WhisperModel=FakeModel)
        from lyrics import ct2

        ct2.model.cache_clear()
        self.ct2 = ct2

    def test_shape_matches_openai_whisper(self):
        cfg = {"asr_backend": "ctranslate2", "ct2_compute_type": "int8"}
        with patch.dict(self.ct2.C, cfg):
            self.assertEqual(self.ct2.tags({}), ["ct2:int8"])
            self.assertEqual(self.ct2.tags({"adapter": "x.pt"}), [])
            m = self.ct2.Model("large-v3", 2)
            r = m.transcribe(np.zeros(16000, np.float32), language="vi")
            self.assertEqual(r["language"], "vi")
            self.assertEqual(r["segments"][0]["words"][1]["word"], " chào")
            self.assertEqual(r["text"], " xin chào")
            # Greedy decoding when no beam is given, as in openai-whisper.
            self.assertEqual(FakeModel.calls[-1]["beam_size"], 1)
            self.assertFalse(FakeModel.calls[-1]["vad_filter"])
            self.assertEqual(m.language_probs(np.zeros(10)), {"vi": 0.7, "en": 0.2})

    def test_default_path_unchanged(self):
        with patch.dict(self.ct2.C, {"asr_backend": "openai"}):
            self.assertEqual(self.ct2.tags({}), [])
            self.assertFalse(self.ct2.enabled({}))


if __name__ == "__main__":
    unittest.main()
