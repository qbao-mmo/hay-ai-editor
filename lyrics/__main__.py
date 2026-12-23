import argparse
import datetime
import sys
import time
import traceback

from .audio import (
    RECOVERY_VERSION,
    detect_song_language,
    isolate,
    recover,
    transcribe,
    trim_silent_words,
)
from .common import C, Path, digest, json, read, save
from .ingest import (
    INGEST_VERSION,
    discover,
    eligible,
    ingest,
    select_language,
    sidecar_index,
    sidecar_key,
    sidecars,
)
from .metal import load_tags
from .sync import align, evaluate, export, reflow


def process(p, mode="run", online=False, c=C, *, refs=None):
    key = digest(p)
    root = Path(c["output"]).expanduser() / key[:16]
    root.mkdir(exist_ok=True, parents=True)

    def clear_exports(folder):
        for name in (
            "lyrics.txt",
            "lyrics.lrc",
            "lyrics.words.lrc",
            "lyrics.srt",
            "export-check.json",
        ):
            (root / folder / name).unlink(missing_ok=True)

    def invalidate_alignment():
        (root / "aligned.state.json").unlink(missing_ok=True)
        clear_exports("synced")

    def stage(name, inputs, compute, artifact=None):
        state = root / (name + ".state.json")
        out = root / (artifact or name + ".json")
        signature = json.dumps(inputs, sort_keys=True)
        if out.exists() and state.exists() and read(state) == inputs:
            return out if artifact else read(out)
        state.unlink(missing_ok=True)
        if name == "aligned":
            clear_exports("synced")
        if name in ("pair", "asr", "separation", "timed"):
            invalidate_alignment()
            (root / "comparison.json").unlink(missing_ok=True)
            if name != "pair":
                clear_exports("blind")
        print(p.name, name, flush=True)
        if artifact:
            temp = root / ("part-" + artifact)
            compute(temp)
            temp.replace(out)
        else:
            save(out, compute())
        save(state, signature)
        return out if artifact else read(out)

    def params(*names):
        return {k: c[k] for k in names}

    meta = stage(
        "metadata",
        [
            INGEST_VERSION,
            key,
            p.name,
            (root / "mix.wav").exists() or not (root / "metadata.json").exists(),
        ],
        lambda: ingest(p, root),
    )
    if mode != "infer":
        if not (root / "pair.state.json").exists():
            invalidate_alignment()
        refs = sidecars(p) if refs is None else refs
        sides = [[str(f), digest(f)] for f in refs]
        pair = stage(
            "pair",
            [
                INGEST_VERSION,
                meta,
                sides,
                online,
                params(
                    "endpoint", "match", "duration_error", "promo", "min_similarity"
                ),
            ],
            lambda: discover(p, meta, c, online, refs),
        )
        if pair["errors"] and not pair["source"]:
            (root / "pair.state.json").unlink()
        if mode == "pair":
            return root
    load_mode = load_tags(c)
    hint = select_language(meta, c)
    vocals = stage(
        "separation",
        [key, c["separator"]],
        lambda tmp: isolate(
            p, tmp, dict(c, device=c.get("separator_device", c["device"]))
        ),
        "vocals.wav",
    )
    language = hint
    if c["language"] == "auto" and c["active_language_window"]:
        evidence = stage(
            "language",
            [
                digest(vocals),
                hint,
                *load_mode,
                *([c["engine"]] if "engine" in c else []),
                params(
                    "model",
                    "language_windows",
                    "language_dynamic_range_db",
                    "language_hint_weight",
                    "min_db",
                ),
                digest(Path(c["adapter"])) if c["adapter"] else "",
            ],
            lambda: detect_song_language(vocals, hint, c),
        )
        language = evidence["language"]
    if "engine" in c:
        from .engines import route

        c = route(c, language)
        print("engine", language, c["model"], flush=True)
        load_mode = load_tags(c)
    else:
        c = dict(c, language=language)
    raw = stage(
        "first_pass",
        [
            digest(vocals),
            *load_mode,
            digest(Path(c["adapter"])) if c["adapter"] else "",
            params(
                "model",
                "language",
                "beam",
                "min_db",
                "min_probability",
                "max_silence",
                "promo",
                "silence_gap",
                "active_language_window",
            ),
        ],
        lambda: transcribe(vocals, c),
    )
    asr = stage(
        "asr",
        [
            RECOVERY_VERSION,
            *([c["retry_break_seconds"]] if "retry_break_seconds" in c else []),
            digest(root / "first_pass.json"),
            digest(root / "first_pass.state.json"),
            params(
                "retry_seconds",
                "retry_db",
                "retry_padding",
                "retry_relative_db",
                "retry_percentile",
                "padding",
            ),
        ],
        lambda: recover(vocals, raw, c),
    )
    from .loops import REPAIR_VERSION, clean_output

    def finish():
        final = clean_output(vocals, trim_silent_words(vocals, asr, c), c)
        if "overlap" in c:
            from .overlap import refine

            final["lines"] = refine(
                vocals, root, final["lines"], dict(c, language=final["language"])
            )
        if "chorus" in c:
            from .chorus import repair

            final["lines"] = repair(vocals, reflow(final["lines"], c), c["chorus"])
        return final

    extra = []
    if "overlap" in c:
        from .overlap import VERSION

        extra = [VERSION, c["overlap"], digest(root / "mix.wav")]
        if "tempo" in c["overlap"]:
            from .tempo import VERSION as TEMPO_VERSION

            extra.append(TEMPO_VERSION)
    if "chorus" in c:
        from .sync import REFLOW_VERSION

        extra.extend(
            [
                "chorus-v1",
                REFLOW_VERSION,
                c["chorus"],
                params("line_gap", "line_seconds", "line_words"),
            ]
        )
    timed = stage(
        "timed",
        [
            REPAIR_VERSION,
            *extra,
            digest(root / "asr.json"),
            digest(root / "first_pass.state.json"),
            digest(vocals),
            c["timing"],
            c["output_filter"],
            {
                key: c["batch"][key]
                for key in ("loop_min_words", "loop_max_diversity", "retry_window")
            },
        ],
        finish,
    )
    export(
        root / "blind", timed["lines"] if "chorus" in c else reflow(timed["lines"], c)
    )
    if mode == "infer":
        return root
    if not pair["lines"]:
        invalidate_alignment()
    if pair["lines"]:
        report = evaluate(pair["lines"], asr["lines"], c["tolerance"])
        exported = evaluate(pair["lines"], timed["lines"], c["tolerance"])
        for metric in ("wer", "cer", "line_hits"):
            report["export_" + metric] = exported.get(metric)
        report["flags"] = pair["flags"].copy()
        guided = "engine" in c
        if guided:
            report["engine"] = timed["language"]
        if 1 - (exported if guided else report)["wer"] < c["min_similarity"]:
            report["flags"].append("text mismatch")
        save(root / "comparison.json", report)
        if not report["flags"] or mode == "align":

            def align_pair():
                if not guided:
                    return align(vocals, pair["lines"], asr, c)
                from .guided import synchronize

                location = synchronize(root, root / "pair.json", timed, c, paired=True)
                return read(location / "lines.json")

            guided_inputs = []
            if guided:
                from .guided import VERSION as GUIDED_VERSION

                guided_inputs = [
                    GUIDED_VERSION,
                    digest(root / "timed.json"),
                    c["engines"]["guided"],
                    c["min_probability"],
                    c["timing"]["frame_ms"],
                    c["device"],
                ]
            rows = stage(
                "aligned",
                [
                    *guided_inputs,
                    digest(root / "asr.json"),
                    digest(root / "pair.json"),
                    c["model"],
                    c["chunk"],
                    c["padding"],
                    c["min_db"],
                    digest(vocals),
                    c["adapter"] and digest(Path(c["adapter"])),
                    c["min_similarity"],
                ],
                align_pair,
            )
            export(root / "synced", rows)
        else:
            invalidate_alignment()
    return root


def align_engine(audio, c, reference=None, refs=None):
    """Run blind ASR first and keep reference-based exports in a separate folder."""
    from .engines import route
    from .guided import synchronize

    if reference is None:
        choices = sidecars(audio) if refs is None else refs
        if len(choices) != 1:
            raise ValueError("Cần một tệp lời cùng tên hoặc chỉ định --reference.")
        reference = choices[0]
    if not reference.is_file() or reference.suffix.lower() not in {
        ".txt",
        ".lrc",
        ".docx",
    }:
        raise ValueError("Lời chuẩn cần là TXT, LRC hoặc DOCX.")
    folder = process(audio, "infer", False, c)
    observed = read(folder / "timed.json")
    out = synchronize(folder, reference, observed, route(c, observed["language"]))
    report = read(out / "complete.json")
    print("guided-review", len(report["review_lines"]), report["lines"], flush=True)
    print(out, flush=True)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--group")
    parser.add_argument("--language")
    parser.add_argument(
        "mode", choices=["approve", "pair", "infer", "run", "align", "watch", "dataset"]
    )
    parser.add_argument("paths", type=Path, nargs="*")
    parser.add_argument("--model")
    parser.add_argument("--reference", type=Path)
    trials = parser.add_mutually_exclusive_group()
    trials.add_argument("--pilot", action="store_true")
    trials.add_argument("--pilot-backbone", action="store_true")
    trials.add_argument("--trial", choices=sorted(C.get("trials", {})))
    trials.add_argument("--engine", choices=["vi", "en", "auto"])
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    if args.reference and not (
        args.engine
        and args.mode == "align"
        and len(args.paths) == 1
        and args.paths[0].is_file()
    ):
        parser.error("--reference requires align --engine with one recording")
    run_config = C
    if args.engine:
        from .engines import engine_config

        if args.mode not in ("infer", "align", "run", "watch") or args.model:
            parser.error("Use --engine with infer, align, run or watch and no --model")
        if args.online and args.mode not in ("run", "watch"):
            parser.error("Use --online with run or watch when choosing an engine")
        if args.mode == "align" and not args.paths:
            parser.error("Specify the audio or directory for alignment")
        try:
            run_config = engine_config(args.engine, args.language)
            if args.mode in ("run", "watch"):
                # Preserve the existing approval and dataset workflow for downloads.
                run_config["output"] = C["output"]
        except ValueError as exc:
            parser.error(str(exc))
    elif args.trial:
        from .trial import selected_config

        if args.mode != "infer" or args.model:
            parser.error("Use --trial with infer and no --model")
        try:
            trial_defaults = selected_config(Path(C["batch"]["output"]), args.trial)
        except (FileNotFoundError, ValueError) as exc:
            parser.error(str(exc))
        run_config = dict(C, **trial_defaults)
    elif args.pilot or args.pilot_backbone:
        if args.mode != "infer" or args.model:
            parser.error("Pilot adapters require infer without --model")
        t = C["batch"]
        trial = Path(t["output"])
        if args.pilot_backbone:
            trial = trial / "backbone"
        adapter = trial / ("best.pt" if args.pilot_backbone else "selected.pt")
        if not adapter.exists() or not (trial / "validation.json").exists():
            parser.error(f"Missing validated checkpoint in {trial}")
        validation = read(trial / "validation.json")
        if validation.get("adapter_sha256") != digest(adapter):
            parser.error("Checkpoint has changed since validation")
        C.update(
            model=validation.get("model", t["model"]),
            adapter=str(adapter),
            device=t["device"],
            threads=t["threads"],
            beam=1,
            separator_device=C["device"],
            output=str(trial / "inference"),
        )
    root = Path(run_config["output"]).expanduser()
    root.mkdir(exist_ok=True, parents=True)
    if args.mode == "approve":
        from .dataset import approve

        if not args.group or not args.language or len(args.paths) != 1:
            parser.error("Specify one reviewed run, --group and --language")
        approve(args.paths[0], args.group, args.language, C)
        return
    if args.model:
        C["model"] = args.model
    if args.language and not args.engine:
        run_config["language"] = args.language
    if args.mode == "dataset":
        from .dataset import build

        return build(root, C)
    seen = {}
    while True:
        failed = False
        for source in args.paths or [Path(C["downloads"]).expanduser()]:
            files = sorted(source.iterdir()) if source.is_dir() else [source]
            index = (
                sidecar_index(files)
                if source.is_dir() and args.mode != "infer"
                else None
            )
            for p in files:
                if source.is_dir() and not eligible(p, C):
                    continue
                try:
                    refs = (
                        index.get(sidecar_key(p.stem), [])
                        if index is not None
                        else None
                    )
                    if args.mode == "watch":
                        refs = sidecars(p) if refs is None else refs
                        fingerprint = [
                            (f.name, f.stat().st_mtime_ns, f.stat().st_size)
                            for f in (p, *refs)
                            if f.exists()
                        ]
                        if seen.get(p) == fingerprint:
                            continue
                    if args.engine and args.mode == "align":
                        out = align_engine(p, run_config, args.reference, refs)
                    else:
                        out = process(
                            p, args.mode, args.online, c=run_config, refs=refs
                        )
                    if args.mode == "watch" and (out / "pair.state.json").exists():
                        seen[p] = fingerprint
                    status = str(out)
                except Exception as e:  # noqa: BLE001 - isolate failures by song
                    failed = True
                    traceback.print_exc()
                    status = "ERROR " + str(e)
                with (root / "events.jsonl").open("a", encoding="utf-8") as log:
                    print(
                        json.dumps(
                            {
                                "time": datetime.datetime.now().isoformat(),
                                "path": str(p),
                                "status": status,
                            }
                        ),
                        file=log,
                    )
        if args.mode != "watch":
            return int(failed)
        time.sleep(C["poll_seconds"])


if __name__ == "__main__":
    sys.exit(main())
