import json
import re
import ssl
import subprocess
import time
import unicodedata
import urllib.parse
import urllib.request
from difflib import SequenceMatcher

import certifi


def norm(s):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFC", s).casefold()))


variant = re.compile(
    r"\b(remix|live|cover|sped up|speed up|slowed|karaoke|instrumental|acoustic|nightcore|beat)\b",
    re.IGNORECASE,
)


def base_title(title):
    """Only broaden the search. Keep the recording variant for validation."""
    version = variant.search(title)
    if not version:
        return title
    prefix = title[: version.start()].rstrip()
    if version.group().lower() == "remix":
        prefix = re.sub(r"(?:^|(?<=\s)|(?<=[(\[]))[A-Z0-9]{2,3}$", "", prefix).rstrip()
    return prefix.rstrip("[( -–—|") or title


def identity(name, tags):
    tags = {k.lower(): v for k, v in tags.items()}
    raw = unicodedata.normalize("NFC", name.replace("_", " "))
    raw = re.sub(
        r"(?i)\s*[\[(]?(?:official\s*(?:music\s*)?(?:video|mv|audio)|lyrics? video|4k|1080p|hd|official lyrics?|mv chính thức)[\])]?",
        " ",
        raw,
    )
    parts = re.split(r"\s+[-–—|]\s+", raw.strip(), maxsplit=1)
    if len(parts) == 2 and (
        not variant.search(parts[1]) or base_title(parts[1]) != parts[1]
    ):
        artist, title = parts
    else:
        artist, title = "", raw
    return tags.get("artist") or artist.strip(), tags.get("title") or title.strip(" -|")


def select_language(meta, c):
    if c["language"] != "auto" or not c["vietnamese_hint"]:
        return c["language"]
    title = unicodedata.normalize("NFC", meta["title"]).casefold()
    return "vi" if re.search("[ăđơưạ-ỹ]", title) else "auto"


def eligible(p, c):
    return (
        p.is_file()
        and not p.name.startswith(".")
        and p.suffix.lower()[1:] in c["extensions"]
        and not re.search(
            r"\.(part|tmp|crdownload|download)(\.|$)", p.name, re.IGNORECASE
        )
        and p.stat().st_size > 0
        and time.time() - p.stat().st_mtime >= c["stable_seconds"]
    )


def ingest(p, d):
    info = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_format", "-of", "json", str(p)]
        )
    )["format"]
    artist, title = identity(p.stem, info.get("tags", {}))
    out = d / "mix.wav"
    if not out.exists():
        tmp = d / "mix.part.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-i",
                str(p),
                "-map",
                "0:a:0",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(tmp),
            ],
            check=True,
        )
        tmp.replace(out)
    return {
        "artist": artist,
        "title": title,
        "duration": float(info["duration"]),
        "name": p.name,
    }


def parse(text):
    rows = []
    for line in text.splitlines():
        times = re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", line)
        s = re.sub(r"\[.*?\]|<\d+:\d+(?:\.\d+)?>", "", line).strip()
        if not norm(s):
            continue
        for t in [60 * int(a) + float(b) for a, b in times] or [None]:
            rows.append({"start": t, "text": unicodedata.normalize("NFC", s)})
    if rows and all(r["start"] is not None for r in rows):
        rows.sort(key=lambda r: r["start"])
    return rows


def score(meta, item, c):
    def sim(a, b):
        return SequenceMatcher(None, norm(a), norm(b)).ratio() if a and b else 0

    delta = abs((item.get("duration") or 0) - meta["duration"])
    value = (
        0.5 * sim(meta["title"], item.get("trackName"))
        + 0.3 * sim(meta["artist"], item.get("artistName"))
        + 0.2 * max(0, 1 - delta / c["duration_error"])
    )
    flags = []
    if delta > c["duration_error"]:
        flags.append("duration")
    if not meta["artist"]:
        flags.append("unknown artist")
    if value < c["match"]:
        flags.append("metadata")
    if variant.search(item.get("trackName") or ""):
        flags.append("alternate recording")
    return value, flags


def search(params, c):
    url = (
        c["endpoint"]
        + "?"
        + urllib.parse.urlencode({k: v for k, v in params.items() if v})
    )
    req = urllib.request.Request(url, headers={"User-Agent": "HAY-AI-Editor/3.36"})
    with urllib.request.urlopen(
        req,
        context=ssl.create_default_context(cafile=certifi.where()),
        timeout=c["timeout"],
    ) as response:
        items = json.load(response)
    if not isinstance(items, list):
        raise TypeError("Expected a list of lyric matches")
    return [
        item for item in items if isinstance(item, dict) and item.get("id") is not None
    ]


def variants(item):
    """A malformed LRC must not hide valid plain lyrics from the same result."""
    for field in ("syncedLyrics", "plainLyrics"):
        text = item.get(field)
        if isinstance(text, str):
            lines = parse(text)
            if lines:
                yield lines, all(r["start"] is not None for r in lines)


def sidecar_key(stem):
    # Match differences in case, macOS Unicode composition and trailing spaces.
    return unicodedata.normalize("NFC", stem.strip()).casefold()


def sidecar_index(files):
    result = {}
    priority = {".lrc": 0, ".txt": 1, ".docx": 2}
    for f in files:
        ext = f.suffix.lower()
        if ext not in priority or f.name.startswith((".", "~$")) or not f.is_file():
            continue
        stem = (
            re.sub(r"(?i)\.(?:lr[sc]|txt)$", "", f.stem) if ext == ".docx" else f.stem
        )
        result.setdefault(sidecar_key(stem), []).append(f)
    for paths in result.values():
        paths.sort(key=lambda f: (priority[f.suffix.lower()], f.name))
    return result


def sidecars(audio):
    return sidecar_index(audio.parent.iterdir()).get(sidecar_key(audio.stem), [])


def read_lyrics(path):
    if path.suffix.lower() != ".docx":
        return path.read_text(encoding="utf-8-sig")
    from zipfile import BadZipFile

    from docx import Document
    from docx.opc.exceptions import PackageNotFoundError
    from lxml.etree import XMLSyntaxError

    try:
        document = Document(path)
    except (
        BadZipFile,
        PackageNotFoundError,
        KeyError,
        XMLSyntaxError,
        ValueError,
    ) as exc:
        raise ValueError(f"Unreadable Word document: {path.name}") from exc
    lines = []
    for par in document.paragraphs:
        for line in par.text.splitlines():
            line = unicodedata.normalize("NFC", line).replace("’", "'").strip()
            if norm(line) and not re.fullmatch(r"\[.*?\]", line):
                lines.append(line)
    return "\n".join(lines)


def discover(p, meta, c, online, refs=None):
    flags = ["version"] if variant.search(meta["name"] + " " + meta["title"]) else []

    def validate(lines):
        issues = []
        if any(v in row["text"].casefold() for row in lines for v in c["promo"]):
            issues.append("promo")
        times = [r["start"] for r in lines if r["start"] is not None]
        if times and (
            len(times) != len(lines)
            or max(times) >= meta["duration"]
            or len(set(times)) != len(times)
        ):
            issues.append("timing")
        return issues

    options = []
    errors = []
    for side in sidecars(p) if refs is None else refs:
        try:
            lines = parse(read_lyrics(side))
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
            continue
        if lines:
            issues = validate(lines)
            options.append(
                (
                    0.0 if issues else 1.0,
                    all(r["start"] is not None for r in lines),
                    str(side),
                    lines,
                    issues,
                )
            )
    if online and not any(not o[-1] and o[1] for o in options):
        queries = [
            {"track_name": meta["title"], "artist_name": meta["artist"]},
            {"q": meta["title"]},
        ]
        base = base_title(meta["title"])
        if base != meta["title"]:
            queries.append({"q": base})
        for params in queries:
            try:
                for item in search(params, c):
                    value, issues = score(meta, item, c)
                    if params.get("q") == base and base != meta["title"]:
                        value, _ = score(dict(meta, title=base), item, c)
                        issues.append("alternate recording")
                    for lines, synced in variants(item):
                        options.append(
                            (
                                value,
                                synced,
                                f"lrclib:{item['id']}",
                                lines,
                                issues + validate(lines),
                            )
                        )
                if any(not o[-1] and o[1] for o in options):
                    break
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append(str(exc))
    if not options:
        return {
            "source": None,
            "score": 0,
            "flags": flags + ["missing"],
            "lines": [],
            "errors": errors,
        }
    value, _sync, source, lines, issues = max(
        options, key=lambda o: (not o[-1], o[1] if not o[-1] else False, o[0])
    )
    return {
        "source": source,
        "score": value,
        "flags": flags + issues,
        "lines": lines,
        "errors": errors,
    }
