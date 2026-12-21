"""Package blind exports as an offline listening archive."""

import argparse
import wave
from html import escape
from pathlib import Path
from string import Template
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from .common import C, digest, read, trial_spec
from .differences import render
from .export_check import inspect


def sources(trial_name, folders):
    if trial_name:
        root = Path(C["batch"]["output"])
        trial, _ = trial_spec(root, trial_name)
        report = read(trial / "held-out/evaluation.json")
        choice = trial / "choice.json"
        if digest(choice) != report["choice_sha256"]:
            raise ValueError("Stale evaluation")
        beam = str(read(choice)["winner"]["beam"])
        for item in report["songs"]:
            src = root / item["id"]
            pred = trial / "held-out" / beam / item["id"]
            if digest(src / "vocals.wav") != read(pred / "state.json")[0]:
                raise ValueError("Changed vocals")
            yield src, pred
    for folder in folders:
        yield folder, folder / "blind"


def package(output, tracks):
    template = Path(__file__).with_name("listen.html").read_text()
    links = []
    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp) / "listen.zip"
        with ZipFile(path, "w", ZIP_DEFLATED) as archive:
            for n, (src, pred) in enumerate(tracks, 1):
                folder = f"Nghe-thu/{n:02}/"
                title = read(src / "metadata.json")["title"] or src.name
                durations = []
                for name in ("mix.wav", "vocals.wav"):
                    with wave.open(str(src / name)) as audio:
                        durations.append(audio.getnframes() / audio.getframerate())
                    archive.write(src / name, folder + name)
                if abs(durations[0] - durations[1]) > 0.05:
                    raise ValueError("Mix and vocals differ in duration")
                rows = inspect(pred, durations[0])
                for ext in ("txt", "lrc", "words.lrc", "srt"):
                    name = "lyrics." + ext
                    archive.write(pred / name, folder + name)
                review = ""
                if (pred / "differences.json").is_file():
                    archive.writestr(
                        folder + "doi-chieu.html",
                        render(title, read(pred / "differences.json")),
                    )
                    review = '<a href="doi-chieu.html">Nghe đoạn khác Word</a>'
                lines = []
                for row in rows:
                    a, b = row["start"], row["end"]
                    lines.append(
                        f"""<button data-start="{a}" data-end="{b}"><small>{int(a) // 60:02d}:{int(a) % 60:02d}　</small>{escape(row["text"])}</button>"""
                    )
                page = Template(template).substitute(
                    title=escape(title), review=review, lines="\n".join(lines)
                )
                archive.writestr(folder + "index.html", page)
                links.append(
                    f'<p><a href="{n:02}/index.html">{escape(title)}</a> · {len(rows)} câu</p>'
                )
            if not links:
                raise ValueError("No recordings")
            archive.writestr(
                "Nghe-thu/index.html",
                template.split("<header>")[0]
                + "<h1>HAY · Nghe thử lời nhận diện</h1>"
                + "".join(links)
                + "</html>",
            )
        with ZipFile(path) as archive:
            if archive.testzip():
                raise ValueError("Damaged archive")
        output.hardlink_to(path)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    p.add_argument("folders", nargs="*", type=Path)
    p.add_argument("--trial", choices=sorted(C["trials"]))
    args = p.parse_args()
    package(args.output, sources(args.trial, args.folders))
