"""Look up candidate titles and check their words against separate vocal passages."""

import argparse
import hashlib
import itertools
import json
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from .common import C, digest, read, save
from .ingest import norm, search, variants
from .sync import tokens


def lookup(out, hints, c, online, refresh):
    catalog = {}
    errors = []
    for artist, title in hints:
        params = {"track_name": title, "artist_name": artist}
        key = hashlib.sha256(json.dumps([c["endpoint"], params]).encode()).hexdigest()
        cache = out / f"{key}.json"
        if online and (refresh or not cache.exists()):
            try:
                items = search(params, c)
                if items:
                    save(cache, items)
                else:
                    errors.append(f"No match for {title}")
            except (OSError, ValueError, TypeError) as exc:
                errors.append(str(exc))
        if not cache.exists():
            if not online:
                errors.append(f"No cached results for {title}")
            continue
        for item in read(cache):
            for lines, synced in variants(item):
                if any(p in r["text"].casefold() for p in c["promo"] for r in lines):
                    continue
                sequence = tuple(tokens(lines))
                if sequence and (sequence not in catalog or synced):
                    catalog[sequence] = {
                        "id": item["id"],
                        "artist": item.get("artistName") or "",
                        "title": item.get("trackName") or "",
                        "synced": synced,
                        "lines": lines,
                        "duration": item.get("duration"),
                    }
    return catalog, errors


def rank(rows, catalog, cfg):
    heard = tokens(rows)
    if len(heard) < cfg["min_words"] or not catalog:
        return None

    def quality(seq):
        return (Levenshtein.normalized_similarity(seq, heard), catalog[seq]["synced"])

    key = max(catalog, key=quality)
    best = catalog[key]
    similarity = quality(key)[0]
    return dict(
        best,
        start=rows[0]["start"],
        end=rows[-1]["end"],
        similarity=similarity,
        segments=len(rows),
        references=len(best["lines"]),
        asr_words=len(heard),
        reference_words=len(key),
        accepted=similarity >= cfg["min_similarity"],
    )


def choose(rows, catalog, cfg):
    whole = rank(rows, catalog, cfg)
    if not whole:
        return []
    cuts = (
        [0]
        + [
            i
            for i in range(1, len(rows))
            if rows[i]["start"] - rows[i - 1]["end"] >= cfg["gap"]
        ]
        + [len(rows)]
    )
    if len(cuts) > 2:
        parts = [rank(rows[i:j], catalog, cfg) for i, j in itertools.pairwise(cuts)]
        if all(p and p["accepted"] for p in parts):
            identities = {(norm(p["artist"]), norm(p["title"])) for p in parts}
            score = sum(p["similarity"] * p["asr_words"] for p in parts) / sum(
                p["asr_words"] for p in parts
            )
            if len(identities) > 1 and score >= whole["similarity"] + cfg["split_gain"]:
                return parts
    return [whole]


def recheck(folder, hints, c, online=False, refresh=False, align=False):
    out = folder / "recheck"
    out.mkdir(exist_ok=True)
    asr = folder / "timed.json"
    if not asr.exists():
        asr = folder / "alignment/asr.json"
    catalog, errors = lookup(out, hints, c, online, refresh)
    rows = read(asr)["lines"]
    selected = choose(rows, catalog, c["recheck"])
    usable = bool(selected) and all(r["accepted"] for r in selected)
    report = {
        "review_required": True,
        "queries": hints,
        "errors": errors,
        "asr_sha256": digest(asr),
        "settings": c["recheck"],
        "distinct_texts": len(catalog),
        "parts": [{k: v for k, v in p.items() if k != "lines"} for p in selected],
        "draft": usable,
    }
    # Catalog timestamps belong to a different recording and may include offsets.
    draft = out / "draft.txt"
    if usable:
        save(draft, "".join(r["text"] + "\n" for p in selected for r in p["lines"]))
        report["draft_sha256"] = digest(draft)
    else:
        draft.unlink(missing_ok=True)
    old = read(out / "report.json") if (out / "report.json").exists() else {}
    report["vocals_sha256"] = digest(folder / "vocals.wav")
    if not usable or any(
        old.get(k) != report[k]
        for k in ("asr_sha256", "vocals_sha256", "draft_sha256", "parts")
    ):
        for path in [
            folder / "review-recheck.html",
            out / "aligned.json",
            *(out / ("lyrics." + ext) for ext in ("txt", "lrc", "words.lrc", "srt")),
        ]:
            path.unlink(missing_ok=True)
    save(out / "report.json", report)
    if usable and align:
        from .reference import refine
        from .review import build

        settings = dict(c, device=c["batch"]["device"], threads=c["batch"]["threads"])
        refine(
            folder,
            draft,
            settings,
            asr_path=asr,
            output="recheck",
            parts=report["parts"],
        )
        build(folder, "recheck", c)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument(
        "--candidate",
        nargs=2,
        metavar=("ARTIST", "TITLE"),
        action="append",
        required=True,
    )
    p.add_argument("--online", action="store_true")
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--align", action="store_true")
    args = p.parse_args()
    result = recheck(
        args.folder, args.candidate, C, args.online, args.refresh, args.align
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["draft"] else 1)
