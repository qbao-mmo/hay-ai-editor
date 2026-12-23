import subprocess
from functools import lru_cache

import numpy as np

RECOVERY_VERSION = "bounded-recovery-v2"


def decode(path, rate, channels):
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-ac",
            str(channels),
            "-ar",
            str(rate),
            "-f",
            "f32le",
            "-",
        ]
    )
    return np.frombuffer(raw, "<f4").reshape(-1, channels).T.copy()


@lru_cache(1)
def separator(name):
    from demucs.pretrained import get_model

    return get_model(name)


def release(*caches):
    """On low-memory hosts (lean_cpu), keep only one large model resident."""
    from .common import C

    if not C.get("lean_cpu"):
        return
    import gc

    for cache in caches:
        cache.cache_clear()
    gc.collect()


def isolate(path, out, c):
    import torch
    from demucs.apply import apply_model

    from . import ct2

    release(backbone, ct2.model)
    torch.set_num_threads(c["threads"])
    m = separator(c["separator"])
    x = torch.from_numpy(decode(path, m.samplerate, m.audio_channels))
    ref = x.mean(0)
    scale = ref.std().clamp_min(1e-6)
    with torch.no_grad():
        y = (
            apply_model(
                m,
                ((x - ref.mean()) / scale)[None],
                device=c["device"],
                shifts=0,
                split=True,
            )[0, m.sources.index("vocals")]
            * scale
        )
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "f32le",
            "-ar",
            str(m.samplerate),
            "-ac",
            "1",
            "-i",
            "-",
            "-ar",
            "16000",
            str(out),
        ],
        input=y.mean(0).cpu().numpy().tobytes(),
        check=True,
    )
    del m, x, y
    release(separator)


@lru_cache(1)
def backbone(model, device, adapter="", revision=""):

    from .metal import load

    net = load(model, device, lean=not adapter)
    if adapter:
        from .train import restore

        restore(net, adapter, model)
    return net


def configured(c, *, torch_only=False):
    from .common import Path, digest

    if not torch_only:
        from . import ct2

        if ct2.enabled(c):
            return ct2.Model(c["model"], c["threads"])
    path = c.get("adapter", "")
    return backbone(c["model"], c["device"], path, digest(Path(path)) if path else "")


def language_vote(samples, hint, c):
    if not samples:
        return {"language": hint, "windows": []}
    scores = {k: sum(p.get(k, 0.0) for p in samples) / len(samples) for k in samples[0]}
    if hint in scores:
        scores[hint] += c["language_hint_weight"]
    return {
        "language": max(scores, key=scores.get),
        "windows": [
            dict(sorted(p.items(), key=lambda item: -item[1])[:3]) for p in samples
        ],
    }


def detect_song_language(path, hint, c):
    if c["model"].endswith(".en"):
        return {"language": "en", "windows": []}
    x = decode(path, 16000, 1)[0]
    width = 30 * 16000
    candidates = sorted(
        (
            (float(np.sum(x[i : i + width] ** 2)), i)
            for i in range(0, len(x), width // 2)
        ),
        reverse=True,
    )
    starts = []
    samples = []
    for energy, i in candidates:
        if energy <= 0 or energy < candidates[0][0] * 10 ** (
            -c["language_dynamic_range_db"] / 10
        ):
            break
        if any(abs(i - j) < width for j in starts):
            continue
        if energy / min(width, len(x) - i) < 10 ** (c["min_db"] / 10):
            continue
        import torch
        import whisper

        torch.set_num_threads(c["threads"])
        model = configured(c)
        if hasattr(model, "language_probs"):
            probs = model.language_probs(x[i : i + width])
        else:
            mel = whisper.log_mel_spectrogram(
                whisper.pad_or_trim(x[i : i + width]), n_mels=model.dims.n_mels
            )
            _, probs = model.detect_language(mel.to(model.device))
        if c.get("engine") == "auto":
            probs = {lang: probs.get(lang, 0.0) for lang in ("en", "vi")}
        starts.append(i)
        samples.append(probs)
        if len(samples) >= c["language_windows"]:
            break
    return dict(
        language_vote(samples, hint, c), starts=[i / 16000 for i in starts], hint=hint
    )


def transcribe(path, c):
    import torch

    torch.set_num_threads(c["threads"])
    x = decode(path, 16000, 1)[0]
    m = configured(c)
    language = c["language"]
    result = m.transcribe(
        x,
        language=None if language == "auto" else language,
        word_timestamps=True,
        beam_size=c["beam"],
        temperature=0.0,
        fp16=False,
        condition_on_previous_text=False,
        no_speech_threshold=c["max_silence"],
        hallucination_silence_threshold=c["silence_gap"],
    )
    lines = []
    for s in result["segments"]:
        clip = x[int(s["start"] * 16000) : int(s["end"] * 16000)]
        if not clip.size or np.mean(clip**2) < 10 ** (c["min_db"] / 10):
            continue
        if (
            not s["words"]
            or np.mean([w["probability"] for w in s["words"]]) < c["min_probability"]
        ):
            continue
        if any(v in s["text"].casefold() for v in c["promo"]):
            continue
        lines.append(
            {
                "start": s["start"],
                "end": s["end"],
                "text": s["text"].strip(),
                "words": s["words"],
            }
        )
    return {"language": result["language"], "lines": lines}


def retry_windows(a, b, active, loose, c):
    """Split at sustained silence on the isolated track, keeping each retry bounded."""
    gap = c.get("retry_break_seconds")
    if gap is not None and gap <= 0:
        raise ValueError("Expected positive retry_break_seconds")
    if not len(loose) or not len(active):
        return
    cuts = np.flatnonzero((np.diff(loose) - 1) * 0.5 >= gap) + 1 if gap else []
    for group in np.split(loose, cuts):
        strong = active[(active >= group[0]) & (active <= group[-1])]
        if not len(strong):
            continue
        pad = min(c["retry_padding"], gap / 2) if gap else c["retry_padding"]
        narrow = min(c["padding"], gap / 2) if gap else c["padding"]
        wide_start = max(a, a + strong[0] * 0.5 - pad)
        wide_end = min(b, a + (strong[-1] + 1) * 0.5 + pad)
        tight_start = max(a, a + group[0] * 0.5 - narrow)
        tight_end = min(b, a + (group[-1] + 1) * 0.5 + narrow)
        context_end = wide_end if gap else np.ceil(wide_end)
        yield (wide_start, wide_end, context_end), (tight_start, tight_end, tight_end)


def recover(path, asr, c):
    """Retry only strong uncovered passages, keeping original accepted words intact."""
    import torch

    torch.set_num_threads(c["threads"])
    x = decode(path, 16000, 1)[0]
    rows = asr["lines"]
    gaps = zip(
        [0.0] + [r["end"] for r in rows], [r["start"] for r in rows] + [len(x) / 16000]
    )
    # A loud remix can leave strong residual percussion in the vocal stem.
    # Demand several seconds within the dynamic range of the singer.
    full = x[: len(x) // 8000 * 8000].reshape(-1, 8000)
    if not len(full):
        return asr
    power = np.mean(full**2, axis=1)
    floor = max(
        10 ** (c["retry_db"] / 10),
        np.percentile(power, c["retry_percentile"])
        * 10 ** (-c["retry_relative_db"] / 10),
    )
    recovered = []
    for a, b in gaps:
        if b - a < c["retry_seconds"]:
            continue
        clip = x[round(a * 16000) : round(b * 16000)]
        frames = clip[: len(clip) // 8000 * 8000].reshape(-1, 8000)
        active = np.flatnonzero(np.mean(frames**2, axis=1) > floor)
        if len(active) < c["retry_seconds"] * 2:
            continue
        # Detect with a relative floor. Retry with tighter boundaries only
        # if the first window failed to produce a usable segment.
        loose = np.flatnonzero(np.mean(frames**2, axis=1) > 10 ** (c["retry_db"] / 10))
        for windows in retry_windows(a, b, active, loose, c):
            before = len(recovered)
            for offset, stop, context_end in windows:
                y = x[round(offset * 16000) : round(context_end * 16000)]
                result = configured(c).transcribe(
                    y,
                    language=asr["language"],
                    word_timestamps=True,
                    beam_size=c["beam"],
                    temperature=0.0,
                    fp16=False,
                    condition_on_previous_text=False,
                    no_speech_threshold=None,
                )
                for s in result["segments"]:
                    if not s["words"] or s["end"] <= s["start"]:
                        continue
                    if (
                        np.mean([w["probability"] for w in s["words"]])
                        < c["min_probability"]
                    ):
                        continue
                    if any(v in s["text"].casefold() for v in c["promo"]):
                        continue
                    words = [
                        dict(
                            w,
                            start=float(offset + w["start"]),
                            end=float(min(stop, offset + w["end"])),
                        )
                        for w in s["words"]
                        if offset + w["start"] < stop
                    ]
                    if not words:
                        continue
                    recovered.append(
                        {
                            "start": words[0]["start"],
                            "end": words[-1]["end"],
                            "words": words,
                            "text": " ".join(w["word"].strip() for w in words),
                            "decoder_text": s["text"].strip(),
                            "retry": True,
                        }
                    )
                if len(recovered) > before:
                    break
    return dict(asr, lines=sorted(rows + recovered, key=lambda r: r["start"]))


def trim_silent_words(path, asr, c):
    """Move starts out of long quiet spans without changing recognized text."""
    from copy import deepcopy

    cfg = c["timing"]
    step = round(16000 * cfg["frame_ms"] / 1000)
    x = decode(path, 16000, 1)[0]
    data = deepcopy(asr)
    for row in data["lines"]:
        for word in row["words"]:
            a, b = word["start"], word["end"]
            if b - a <= cfg["max_leading_silence"]:
                continue
            clip = x[round(a * 16000) : round(b * 16000)]
            frames = clip[: len(clip) // step * step].reshape(-1, step)
            active = np.flatnonzero(
                np.mean(frames**2, axis=1) > 10 ** (cfg["min_active_db"] / 10)
            )
            if not active.size:
                continue
            quiet = float(active[0]) * step / 16000
            if quiet > cfg["max_leading_silence"]:
                word["start"] = max(a, a + quiet - cfg["preroll"])
        if row["words"]:
            row["start"] = row["words"][0]["start"]
    return data
