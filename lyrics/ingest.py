import json
import re
import ssl
import subprocess
import time
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass
from decimal import Decimal
from difflib import SequenceMatcher

import certifi
from rapidfuzz.distance import Levenshtein

INGEST_VERSION = "metadata-lrc-agreement-v2"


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


def clean_title(value):
    raw = unicodedata.normalize("NFC", value.replace("_", " "))
    # HD and similar labels must not match inside a word such as Birthday.
    raw = re.sub(
        r"(?i)[\[(]?(?<!\w)(?:official\s*(?:music\s*)?(?:video|mv|audio)|lyrics? video|4k|1080p|hd|official lyrics?|mv chính thức)(?!\w)[\])]?",
        " ",
        raw,
    )
    return " ".join(raw.split()).strip(" -|")


def identity(name, tags):
    tags = {k.lower(): v for k, v in tags.items()}
    raw = clean_title(name)
    parts = re.split(r"\s+[-–—|]\s+", raw, maxsplit=1)
    if len(parts) == 2 and (
        not variant.search(parts[1]) or base_title(parts[1]) != parts[1]
    ):
        artist, title = parts
    else:
        artist, title = "", raw
    artist = (tags.get("artist") or "").strip() or artist
    return unicodedata.normalize("NFC", artist), clean_title(
        tags.get("title") or ""
    ) or title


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


_OFFSET = re.compile(r"\[offset:\s*([+-]?\d{1,12})\s*\]", re.IGNORECASE)
_TIME = re.compile(r"\[(\d{1,6}):([0-5]?\d(?:\.\d+)?)\]")
_WORD_TIME = re.compile(r"<\d{1,6}:[0-5]?\d(?:\.\d+)?>")
_BAD_TIME = re.compile(r"[\[<]\s*(?:[+-]?\d+\s*[:.,]|:\d+|offset\b)", re.IGNORECASE)


def parse(text):
    """Read plain lyrics or LRC. Positive global offsets advance the display."""
    offsets = _OFFSET.findall(text)
    if len(offsets) > 1:
        raise ValueError("Multiple LRC offsets")
    advance = Decimal(offsets[0]) / 1000 if offsets else 0
    rows = []
    for number, line in enumerate(_OFFSET.sub("", text).splitlines(), 1):
        times = _TIME.findall(line)
        plain = _WORD_TIME.sub("", _TIME.sub("", line))
        if _BAD_TIME.search(plain):
            raise ValueError(f"Malformed LRC timestamp at line {number}")
        s = re.sub(r"\[.*?\]", "", plain).strip()
        if not norm(s):
            continue
        starts = [float(60 * int(a) + Decimal(b) - advance) for a, b in times]
        if starts and min(starts) < 0:
            raise ValueError(f"LRC offset precedes audio at line {number}")
        for t in starts or [None]:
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


def variants(item, errors=None):
    """A malformed LRC must not hide valid plain lyrics from the same result."""
    for field in ("syncedLyrics", "plainLyrics"):
        text = item.get(field)
        if isinstance(text, str):
            try:
                lines = parse(text)
                if field == "syncedLyrics" and any(
                    row["start"] is None for row in lines
                ):
                    raise ValueError("Missing LRC timestamp")
            except ValueError as exc:
                if errors is not None:
                    errors.append(f"lrclib:{item['id']} {field}: {exc}")
                continue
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


@dataclass
class _Candidate:
    source: str
    lines: list
    score: float
    issues: list

    @property
    def synced(self):
        return all(row["start"] is not None for row in self.lines)

    @property
    def priority(self):
        return not self.issues, not self.issues and self.synced, self.score

    def tokens(self):
        return norm(" ".join(row["text"] for row in self.lines)).split()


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
    conflicts = {}

    def disagrees(first, second):
        similarity = Levenshtein.normalized_similarity(first.tokens(), second.tokens())
        if similarity >= c["min_similarity"]:
            return False
        key = first.source, second.source, second.synced
        conflicts[key] = {
            "reference": first.source,
            "candidate": second.source,
            "synced": second.synced,
            "similarity": similarity,
        }
        return True

    for side in sidecars(p) if refs is None else refs:
        try:
            lines = parse(read_lyrics(side))
        except (OSError, ValueError) as exc:
            errors.append(f"{side.name}: {exc}")
            continue
        if lines:
            issues = validate(lines)
            if side.suffix.lower() == ".lrc" and not any(
                r["start"] is not None for r in lines
            ):
                issues.append("timing")
            options.append(_Candidate(str(side), lines, 0.0 if issues else 1.0, issues))
    # Compare only otherwise usable sources. A bad timestamp or a promo should
    # not disqualify a clean fallback, and metadata alone cannot verify a lyric.
    local = max(
        (o for o in options if not o.issues), key=lambda o: o.priority, default=None
    )
    if local:
        for other in options:
            if other is not local and not other.issues:
                disagrees(local, other)
    local_conflict = bool(conflicts)
    if online and not (local and local.synced):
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
                    for lines, _ in variants(item, errors):
                        candidate = _Candidate(
                            f"lrclib:{item['id']}",
                            lines,
                            value,
                            issues + validate(lines),
                        )
                        if (
                            local
                            and not candidate.issues
                            and disagrees(local, candidate)
                        ):
                            candidate.issues.append("source conflict")
                        options.append(candidate)
                if any(not o.issues and o.synced for o in options):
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
            "conflicts": [],
        }
    selected = max(options, key=lambda o: o.priority)
    if not local and not selected.issues:
        for other in options:
            if other is not selected and not other.issues:
                disagrees(selected, other)
    value = selected.score
    # A matching synced candidate can still win after an earlier bad lookup.
    # Without corroboration, retain the local text for manual review.
    if conflicts and (local_conflict or not local or selected is local):
        flags.append("source conflict")
        value = min(value, min(entry["similarity"] for entry in conflicts.values()))
    return {
        "source": selected.source,
        "score": value,
        "flags": flags + selected.issues,
        "lines": selected.lines,
        "errors": errors,
        "conflicts": list(conflicts.values()),
    }
