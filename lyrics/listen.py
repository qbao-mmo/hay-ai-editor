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
        if folder.parent.name == "guided":
            yield folder.parent.parent, folder
        else:
            yield folder, folder / "blind"


def captions(rows, *, previous=False, flagged=()):
    buttons = []
    for n, row in enumerate(rows, 1):
        a, b = row["start"], row["end"]
        warning = "<strong>Nghe lại · </strong>" if n in flagged else ""
        buttons.append(
            f'<button data-start="{a}" data-end="{b}"><small>{int(a) // 60:02d}:{int(a) % 60:02d}　</small>{warning}{escape(row["text"])}</button>'
        )
    prefix = "previous/" if previous else ""
    links = " · ".join(
        f'<a href="{prefix}lyrics.{ext}" download>{label}</a>'
        for ext, label in (
            ("txt", "TXT"),
            ("srt", "SRT"),
            ("lrc", "LRC theo câu"),
            ("words.lrc", "LRC theo từ"),
        )
    )
    return (
        ("<section hidden>" if previous else "<section>")
        + f"<p><small>{links}</small></p>"
        + "\n".join(buttons)
        + "</section>"
    )


def package(output, tracks, *, compare=None):
    template = Path(__file__).with_name("listen.html").read_text(encoding="utf-8")
    links = []
    if output.exists():
        raise FileExistsError(output)
    earlier = dict(sources(compare, [])) if compare else {}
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
                guided = pred.parent.name == "guided"
                flagged = []
                if guided:
                    info = read(pred / "complete.json")
                    if (
                        info["kind"] != "reference-aligned"
                        or info["inputs"][1] != digest(src / "vocals.wav")
                        or info["inputs"][2] != pred.name
                        or info["lines"] != len(rows)
                    ):
                        raise ValueError("Stale guided alignment")
                    flagged = info["review_lines"]
                    archive.write(pred / "complete.json", folder + "alignment.json")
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
                if guided:
                    review = f"Lời đã cung cấp · {len(flagged)} câu cần nghe lại"
                lines = captions(rows, flagged=flagged)
                comparison = ""
                if src in earlier and not guided:
                    previous = inspect(earlier[src], durations[0])
                    if previous != rows:
                        for ext in ("txt", "lrc", "words.lrc", "srt"):
                            name = "lyrics." + ext
                            archive.write(
                                earlier[src] / name, folder + "previous/" + name
                            )
                        lines += captions(previous, previous=True)
                        comparison = (
                            '<select id="version" aria-label="Bản nhận diện">'
                            "<option>Bản mới</option><option>Bản trước</option></select>"
                        )
                page = Template(template).substitute(
                    title=escape(title),
                    review=review,
                    lines=lines,
                    comparison=comparison,
                )
                archive.writestr(folder + "index.html", page)
                links.append(
                    f'<p><a href="{n:02}/index.html">{escape(title)}</a> · {len(rows)} câu · '
                    + ("Căn lời có sẵn" if guided else "Máy nhận diện")
                    + "</p>"
                )
            if not links:
                raise ValueError("No recordings")
            archive.writestr(
                "Nghe-thu/index.html",
                template.split("<header>")[0]
                + "<h1>HAY · Nghe thử lời và mốc thời gian</h1>"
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
    p.add_argument("--compare", choices=sorted(C["trials"]))
    args = p.parse_args()
    if args.compare and not args.trial:
        p.error("Use --compare with --trial")
    package(args.output, sources(args.trial, args.folders), compare=args.compare)
