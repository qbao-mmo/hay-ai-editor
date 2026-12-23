"""Optional CTranslate2 (faster-whisper) backend for CPU-only machines.

Enabled per machine with ``asr_backend = "ctranslate2"`` in config.local.toml.
The shared config.toml never sets it, so Apple Silicon and CUDA hosts keep the
openai-whisper path that the validation numbers in KET_QUA.md were measured on.
Training, LoRA adapters and forced alignment of supplied lyrics still use
openai-whisper; this adapter only serves blind recognition.
"""

from functools import lru_cache

import numpy as np

from .common import C

# faster-whisper names that differ from the openai checkpoints.
NAMES = {"large-v3-turbo": "turbo"}


def backend():
    return C.get("asr_backend", "openai")


def enabled(c):
    return backend() == "ctranslate2" and not c.get("adapter")


def tags(c):
    """Cache-key marker so results from different backends never mix."""
    if not enabled(c):
        return []
    return ["ct2:" + C.get("ct2_compute_type", "int8")]


@lru_cache(1)
def model(name, threads, compute):
    from faster_whisper import WhisperModel

    root = C.get("ct2_root") or None
    # Local converted checkpoints, e.g. fine-tuned Vietnamese lyric models.
    local = C.get("ct2_models", {}).get(name)
    return WhisperModel(
        local or NAMES.get(name, name),
        device="cpu",
        compute_type=compute,
        cpu_threads=threads,
        download_root=root,
    )


class Model:
    """The subset of whisper.Whisper used by the recognition pipeline."""

    def __init__(self, name, threads):
        self.name = name
        self.net = model(name, threads, C.get("ct2_compute_type", "int8"))
        self.is_multilingual = not name.endswith(".en")

    def language_probs(self, audio):
        _, _, ranked = self.net.detect_language(
            audio=np.asarray(audio, dtype=np.float32), language_detection_segments=1
        )
        return dict(ranked)

    def transcribe(
        self,
        audio,
        language=None,
        word_timestamps=True,
        beam_size=None,
        temperature=0.0,
        fp16=False,
        condition_on_previous_text=False,
        no_speech_threshold=0.6,
        hallucination_silence_threshold=None,
    ):
        segments, info = self.net.transcribe(
            np.asarray(audio, dtype=np.float32),
            language=language,
            # openai-whisper decodes greedily when no beam size is given.
            beam_size=beam_size or 1,
            best_of=1,
            temperature=temperature,
            word_timestamps=word_timestamps,
            condition_on_previous_text=condition_on_previous_text,
            no_speech_threshold=no_speech_threshold,
            hallucination_silence_threshold=hallucination_silence_threshold,
            vad_filter=False,
        )
        out = []
        for s in segments:
            out.append(
                {
                    "start": s.start,
                    "end": s.end,
                    "text": s.text,
                    "avg_logprob": s.avg_logprob,
                    "no_speech_prob": s.no_speech_prob,
                    "words": [
                        {
                            "word": w.word,
                            "start": w.start,
                            "end": w.end,
                            "probability": w.probability,
                        }
                        for w in (s.words or [])
                    ],
                }
            )
        return {
            "text": "".join(s["text"] for s in out),
            "segments": out,
            "language": info.language,
        }
