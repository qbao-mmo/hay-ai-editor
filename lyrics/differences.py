"""Build an offline listening queue for transcription errors after scoring."""

import argparse
import html
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from .common import C, digest, read, save, trial_spec
from .ingest import norm, parse
from .sync import tokens


def differences(reference, rows, duration, context):
    a = tokens(reference)
    timed = [
        (token, w["start"], w["end"])
        for row in rows
        for w in row["words"]
        for token in norm(w["word"]).split()
    ]
    b = [w[0] for w in timed]
    if b != tokens(rows):
        raise ValueError("Word timestamps and text disagree")
    result = []
    for op, i, j, k, m in Levenshtein.opcodes(a, b):
        if op == "equal":
            continue
        # Missing words have no predicted boundaries. Include the gap and
        # neighboring words instead of inventing a timestamp for the lyric.
        left = timed[k - 1][2] if k else 0.0
        right = timed[m][1] if m < len(timed) else duration
        if k < m:
            left = min(left, timed[k][1])
            right = max(right, timed[m - 1][2])
        start = max(0, left - context)
        end = min(duration, right + context)
        result.append(
            {
                "operation": op,
                "edits": max(j - i, m - k),
                "start": start,
                "end": end,
                "reference": " ".join(a[i:j]),
                "prediction": " ".join(b[k:m]),
                "before": " ".join(a[max(0, i - 5) : i]),
                "after": " ".join(a[j : j + 5]),
            }
        )
    return sorted(result, key=lambda r: (-r["edits"], r["start"]))


def clock(t):
    minutes, seconds = divmod(round(t), 60)
    return f"{minutes}:{seconds:02d}"


def render(title, items):
    esc = html.escape
    names = {"insert": "Thêm", "delete": "Thiếu", "replace": "Khác chữ"}
    cards = []
    for row in items:
        a, b = row["start"], row["end"]
        ref = esc(row["reference"] or "∅")
        pred = esc(row["prediction"] or "∅")
        cards.append(f"""<article>
<button data-start="{a:.3f}" data-end="{b:.3f}">▶ {clock(a)} – {clock(b)}</button>
<strong>{names[row["operation"]]} · {row["edits"]}</strong>
<p><b>Word</b> {esc(row["before"])} <mark>{ref}</mark> {esc(row["after"])}</p>
<details><summary>Xem phần máy nhận diện tại đây</summary><p>{pred}</p></details>
</article>""")
    return (
        Path(__file__)
        .with_name("differences.html")
        .read_text(encoding="utf-8")
        .replace("SONG_TITLE", esc(title))
        .replace("ERROR_CARDS", "\n".join(cards))
    )


def build(root, name):
    trial, _ = trial_spec(root, name)
    out = trial / "held-out"
    choice = read(trial / "choice.json")
    report = read(out / "evaluation.json")
    if report["choice_sha256"] != digest(trial / "choice.json"):
        raise ValueError("Stale evaluation")
    known = {r["id"]: r for r in read(root / "songs.json") if r["split"] == "test"}
    for item in report["songs"]:
        song = known[item["id"]]
        d = root / song["id"]
        pred = out / str(choice["winner"]["beam"]) / song["id"]
        if (
            digest(d / "reference.txt") != song["reference_sha256"]
            or digest(d / "vocals.wav") != read(pred / "state.json")[0]
        ):
            raise ValueError("Changed recording or reference")
        ref = parse((d / "reference.txt").read_text(encoding="utf-8"))
        meta = read(d / "metadata.json")
        items = differences(
            ref,
            read(pred / "lines.json"),
            meta["duration"],
            C["review"]["context_seconds"],
        )
        errors = sum(item["export"][k] for k in ("insert", "delete", "replace"))
        if sum(r["edits"] for r in items) != errors:
            raise ValueError("Error count differs from evaluation")
        target = d / f"review-{name}.html"
        save(target, render(meta["title"], items))
        save(pred / "differences.json", items)
        print(target, len(items), "spans", errors, "edits")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name", choices=sorted(C["trials"]))
    build(Path(C["batch"]["output"]), parser.parse_args().name)
