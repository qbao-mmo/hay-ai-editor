"""Build a local-only lyric review page next to the normalized audio."""

import argparse
import html
import json

from .common import C, Path, read, save
from .sync import reflow


def build(folder, source, c):
    if source == "document":
        # Leave timing completely blank for independent human annotation.
        rows = [
            {"text": line, "start": None, "end": None}
            for line in (folder / "reference.txt").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    elif source == "blind":
        rows = reflow(read(folder / "timed.json")["lines"], c)
    else:
        rows = read(
            (folder / source if source in {"assisted", "recheck"} else folder)
            / "aligned.json"
        )
    if not rows:
        raise ValueError("No lines for review")
    title = read(folder / "metadata.json")["title"]
    data = [
        {
            "start": r["start"],
            "end": r["end"],
            "text": r["text"],
            "original": r.get("original", ""),
            "source": r.get("source", source),
        }
        for r in rows
    ]
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    target = folder / f"review-{source}.html"
    save(
        target,
        template.replace("TITLE_HERE", html.escape(title)).replace(
            "DATA_HERE", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
        ),
    )
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "source", choices=["blind", "assisted", "synced", "document", "recheck"]
    )
    args = parser.parse_args()
    print(build(args.folder, args.source, C))
