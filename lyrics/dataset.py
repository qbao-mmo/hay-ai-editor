import hashlib
import json
import wave

from .common import digest, read, save
from .ingest import norm
from .provenance import pcm_id


def signature(d):
    return [
        digest(d / name)
        for name in ("pair.json", "asr.json", "vocals.wav", "aligned.json", "mix.wav")
    ]


def approve(d, group, language, c):
    if not norm(group) or not language:
        raise ValueError("Need song ID and language")
    if not (d / "aligned.state.json").exists():
        raise ValueError("Align before review")
    if set(read(d / "pair.json")["flags"]) & {"promo", "timing", "missing"}:
        raise ValueError("Correct the source lyrics first")
    rows = read(d / "aligned.json")
    if not rows or len(rows) != len(read(d / "pair.json")["lines"]):
        raise ValueError("Incomplete alignment")
    save(
        d / "approved.json",
        {"group": norm(group), "language": language, "signature": signature(d)},
    )


def build(root, c):
    data = []
    for f in sorted(root.glob("*/approved.json")):
        d = f.parent
        review = read(f)
        if not (d / "aligned.state.json").exists() or review["signature"] != signature(
            d
        ):
            continue
        group = review["group"]
        ratio = int(hashlib.sha256(group.encode()).hexdigest()[:8], 16) / 2**32
        split = "validation" if ratio < c["train"]["validation"] else "train"
        mix_pcm = pcm_id(d / "mix.wav")
        folder = d / "chunks"
        folder.mkdir(exist_ok=True)
        with wave.open(str(d / "vocals.wav")) as source:
            rate = source.getframerate()
            prev = 0
            for i, r in enumerate(read(d / "aligned.json")):
                a, b = r["start"], r["end"]
                if (
                    a < prev
                    or not 0 < b - a <= min(c["chunk"], 30)
                    or round(rate * b) > source.getnframes()
                    or round(rate * a) >= round(rate * b)
                ):
                    raise ValueError(f"Invalid timing {d}:{i}")
                prev = b
                dest = folder / f"{i:04}.wav"
                source.setpos(round(rate * a))
                tmp = dest.with_suffix(".pending")
                with wave.open(str(tmp), "wb") as out:
                    out.setparams(source.getparams())
                    out.writeframes(
                        source.readframes(round(rate * b) - round(rate * a))
                    )
                tmp.replace(dest)
                data.append(
                    {
                        "audio": dest.relative_to(root).as_posix(),
                        "mix_pcm": mix_pcm,
                        "sha256": digest(dest),
                        "text": norm(r["text"]),
                        "language": review["language"],
                        "group": group,
                        "split": split,
                        "start": a,
                        "end": b,
                    }
                )
    save(
        root / "manifest.jsonl",
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data),
    )
    print(len(data), "approved lines")
