"""Match an alternate arrangement to local text. Never feed this into blind scoring."""

import argparse

from rapidfuzz.fuzz import ratio

from .common import C, Path, digest, read, save
from .ingest import norm, parse
from .sync import align, export


def match(rows, reference, c):
    """Monotone dynamic programming with free skipped lines and many-to-one segments."""
    cfg = c["reference"]
    n, m = len(rows), len(reference)
    score = [[0.0] * (m + 1) for _ in range(n + 1)]
    prev = {}
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            best = max(
                (score[i - 1][j], i - 1, j, 0.0), (score[i][j - 1], i, j - 1, 0.0)
            )
            target = norm(reference[j - 1]["text"])
            for k in range(i - 1, max(-1, i - 1 - cfg["max_segments"]), -1):
                if k < i - 1 and rows[k + 1]["start"] - rows[k]["end"] > cfg["max_gap"]:
                    break
                if rows[i - 1]["end"] - rows[k]["start"] > c["chunk"]:
                    break
                source = norm(" ".join(r["text"] for r in rows[k:i]))
                sim = ratio(source, target) / 100
                if sim < cfg["context_similarity"]:
                    continue
                reward = (sim - cfg["context_similarity"] + 0.05) * min(
                    len(source), len(target)
                )
                best = max(best, (score[k][j - 1] + reward, k, j - 1, sim))
            score[i][j], a, b, conf = best
            prev[i, j] = (a, b, conf)
    i, j = n, m
    pairs = []
    while i and j:
        a, b, conf = prev[i, j]
        if conf:
            pairs.append((a, i, b, conf))
        i, j = a, b
    pairs.reverse()
    matches = {}
    for index, (a, i, b, conf) in enumerate(pairs):
        supported = (
            0 < index < len(pairs) - 1
            and pairs[index - 1][1] == a
            and pairs[index + 1][0] == i
            and pairs[index - 1][2] + 1 == b == pairs[index + 1][2] - 1
        )
        if conf >= cfg["min_similarity"] or supported:
            matches[a] = (i, b, conf)
    result = []
    i = 0
    while i < n:
        if i not in matches:
            result.append(dict(rows[i], source="asr", review=True))
            i += 1
            continue
        end, j, sim = matches[i]
        result.append(
            {
                "start": rows[i]["start"],
                "end": rows[end - 1]["end"],
                "text": reference[j]["text"],
                "source": "reference",
                "line": j + 1,
                "similarity": sim,
                "review": True,
                "original": " ".join(r["text"] for r in rows[i:end]),
                "segments": [i, end],
            }
        )
        i = end
    return result


def refine(folder, reference, c, *, asr_path=None, output="assisted", parts=None):
    asr_path = asr_path or folder / "asr.json"
    asr = read(asr_path)
    ref = parse(reference.read_text(encoding="utf-8-sig"))
    out = folder / output
    out.mkdir(exist_ok=True)
    if parts:
        result = []
        i = j = 0
        for part in parts:
            n, m = part["segments"], part["references"]
            block = match(asr["lines"][i : i + n], ref[j : j + m], c)
            for r in block:
                if r["source"] == "reference":
                    r["segments"] = [i + k for k in r["segments"]]
                    r["line"] += j
            result.extend(block)
            i += n
            j += m
        if i != len(asr["lines"]) or j != len(ref):
            raise ValueError("Unaccounted recording sections")
    else:
        result = match(asr["lines"], ref, c)
    identity = [digest(asr_path), digest(folder / "vocals.wav")] + [
        digest(reference),
        c["model"],
        c["reference"],
        c["chunk"],
        c["min_db"],
        c["padding"],
        digest(Path(c["adapter"])) if c["adapter"] else "",
    ]
    cache = out / "progress.json"
    state = read(cache) if cache.exists() else {}
    # Word timing for an explicitly bounded line depends only on its own
    # window, tokens, language and model. Never reuse a fallback recognition.
    prior = state.get("identity", [])
    language = state.get("language")

    def key(line):
        return line["start"], line["end"], line["text"]

    reuse = {}
    if prior[1:] == identity[1:] and (prior == identity or language == asr["language"]):
        for old, aligned in zip(state.get("inputs", []), state.get("rows", [])):
            if aligned.get("source") == "reference":
                reuse[key(old)] = aligned
    save(out / "review.json", result)
    rows = []
    for r in result:
        if r["source"] == "asr":
            rows.append(r)
        else:
            a, b = r["segments"]
            # Honor both ends of the accepted region, including the final chorus.
            cached = reuse.get(key(r))
            if cached:
                rows.append(dict(r, words=cached["words"], end=cached["end"]))
                continue
            timing = align(folder / "vocals.wav", [r], asr, c)
            if timing:
                rows.append(dict(r, **timing[0]))
            else:
                rows.append({"fallback": asr["lines"][a:b]})
        save(
            cache,
            {
                "identity": identity,
                "rows": rows,
                "inputs": result,
                "language": asr["language"],
            },
        )
    save(
        cache,
        {
            "identity": identity,
            "rows": rows,
            "inputs": result,
            "language": asr["language"],
        },
    )
    final = [x for row in rows for x in row.get("fallback", [row])]
    save(out / "aligned.json", final)
    export(out, final)
    print(
        sum(r.get("source") == "reference" for r in final),
        "matched lines of",
        len(final),
        "for review",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    refine(args.folder, args.reference, C)
