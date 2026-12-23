import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from lyrics.__main__ import process
from lyrics.common import C, json, read, save
from lyrics.dataset import approve, build
from lyrics.ingest import eligible, identity, norm, parse, score
from lyrics.sync import evaluate, export


def silence(p):
    with wave.open(str(p), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(bytes(32000))


class Pipeline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.c = dict(C, output=str(self.root / "runs"))

    def test_names(self):
        self.assertEqual(
            identity("Artist - Song (Official Music Video)", {}), ("Artist", "Song")
        )
        self.assertEqual(norm("Đa\u0301!"), "đá")
        p = self.root / "a.part.mp3"
        p.write_bytes(b"1")
        self.assertFalse(eligible(p, dict(C, stable_seconds=0)))
        self.assertIn(
            "duration",
            score(
                {"title": "A", "artist": "B", "duration": 10},
                {"trackName": "A", "artistName": "B", "duration": 20},
                C,
            )[1],
        )

    def test_lrc(self):
        rows = parse("[00:01.20]<00:01.20>Xin chào\n[00:02]Bạn")
        hyp = [
            {
                "start": 1.2,
                "end": 2,
                "text": "Xin chào",
                "words": [{"word": "Xin chào", "start": 1.2}],
            }
        ]
        self.assertEqual(evaluate(rows, hyp, 0.5)["line_hits"], 0.5)
        export(self.root, hyp)
        self.assertIn("00:00:01,200", (self.root / "lyrics.srt").read_text(encoding="utf-8"))

    def test_timing_errors_use_matched_words_only(self):
        ref = parse("[00:01]một\n[00:02]hai\n[00:04]ba")
        hyp = [
            {
                "text": "một ba",
                "words": [{"word": "một", "start": 0.5}, {"word": "ba", "start": 5}],
            }
        ]
        result = evaluate(ref, hyp, 0.5)
        self.assertEqual(result["hits"], 1)
        self.assertEqual(result["line_hits"], 1 / 3)
        self.assertEqual(result["unmatched"], 1)
        self.assertEqual(result["median_absolute_seconds"], 0.75)
        self.assertEqual(result["p90_absolute_seconds"], 1)
        self.assertEqual(result["median_offset_seconds"], 0.25)
        missing = evaluate(ref, [], 0.5)
        self.assertEqual(missing["unmatched"], 3)
        self.assertIsNone(missing["median_absolute_seconds"])
        self.assertIsNone(missing["p90_absolute_seconds"])

    def test_review_gaps_and_escape(self):
        from lyrics.differences import differences, render

        ref = parse("xin chào bạn ơi")
        hyp = [
            {
                "text": "xin ơi",
                "words": [
                    {"word": "xin", "start": 0, "end": 1},
                    {"word": "ơi", "start": 4, "end": 5},
                ],
            }
        ]
        items = differences(ref, hyp, 5, 0.5)
        self.assertEqual(len(items), 1)
        gap = items[0]
        self.assertEqual((gap["start"], gap["end"]), (0.5, 4.5))
        self.assertEqual(
            (gap["operation"], gap["edits"], gap["reference"]),
            ("delete", 2, "chào bạn"),
        )
        page = render("</script>", [dict(gap, prediction="<img onerror=alert(1)>")])
        self.assertIn("&lt;/script&gt;", page)
        self.assertNotIn("<img", page)
        self.assertIn("<details>", page)
        self.assertEqual(differences(ref, [], 5, 2)[0]["end"], 5)
        more = differences(parse("xin"), hyp, 5, 2)[0]
        self.assertEqual((more["operation"], more["prediction"]), ("insert", "ơi"))
        with self.assertRaises(ValueError):
            differences(ref, [dict(hyp[0], text="khác")], 5, 1)

    def test_resume(self):
        p = self.root / "a.wav"
        silence(p)
        side = p.with_suffix(".lrc")
        side.write_text(encoding="utf-8", newline="\n", data="[00:00]Xin chào")
        d = process(p, "pair", c=self.c)
        with patch("lyrics.__main__.ingest", side_effect=AssertionError):
            process(p, "pair", c=self.c)
        silence(d / "vocals.wav")
        save(d / "aligned.json", [{"text": "Xin chào", "start": 0, "end": 0.8}])
        save(d / "aligned.state.json", [])
        save(d / "asr.json", {})
        approve(d, "song", "vi", C)
        build(d.parent, C)
        self.assertEqual(
            json.loads((d.parent / "manifest.jsonl").read_text(encoding="utf-8"))["text"], "xin chào"
        )
        side.write_text(encoding="utf-8", newline="\n", data="[00:00]subscribe")
        process(p, "pair", c=self.c)
        build(d.parent, C)
        self.assertFalse((d.parent / "manifest.jsonl").read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            approve(d, "song", "vi", C)

    def test_train(self):
        import torch
        from whisper.model import ModelDimensions, Whisper

        from lyrics.train import restore, train

        torch.set_num_threads(1)

        def small(*a, **kw):
            return Whisper(ModelDimensions(80, 1500, 8, 1, 1, 51865, 24, 8, 1, 1))

        silence(self.root / "train.wav")
        silence(self.root / "validation.wav")
        with (self.root / "validation.wav").open("r+b") as f:
            f.seek(-2, 2)
            f.write(bytes([1, 0]))
        save(
            self.root / "manifest.jsonl",
            "".join(
                json.dumps(
                    {
                        "group": s,
                        "split": s,
                        "text": "test",
                        "language": "en",
                        "audio": s + ".wav",
                    }
                )
                + "\n"
                for s in ("train", "validation")
            ),
        )
        with patch("whisper.load_model", small):
            c = dict(
                C, output=str(self.root), train=dict(C["train"], device="cpu", epochs=1)
            )
            train(c)
            train(c)
            restore(small(), self.root / "best.pt", C["model"])
            self.assertEqual(len(read(self.root / "history.json")), 1)
            from lyrics.benchmark import benchmark

            (self.root / "manifest.jsonl").unlink()
            index = self.root / "holdout.jsonl"
            save(
                index,
                json.dumps(
                    {
                        "group": "TRAIN",
                        "audio": "validation.wav",
                        "reference": "no-label.txt",
                    }
                ),
            )
            with self.assertRaisesRegex(ValueError, "overlapping recording"):
                benchmark(index, dict(c, adapter=str(self.root / "best.pt")))

    def test_language_and_fallback(self):
        from lyrics.ingest import discover, select_language

        meta = {"name": "Người.wav", "title": "Người", "artist": "", "duration": 12}
        self.assertEqual(select_language(meta, C), "vi")
        self.assertEqual(select_language(meta, dict(C, language="en")), "en")
        p = self.root / meta["name"]
        p.with_suffix(".lrc").write_text(encoding="utf-8", newline="\n", data="[00:00]Subscribe")
        p.with_suffix(".txt").write_text(encoding="utf-8", newline="\n", data="Người ơi")
        self.assertEqual(discover(p, meta, C, False)["lines"][0]["text"], "Người ơi")

    def test_blind_reuse(self):
        p = self.root / "track.wav"
        silence(p)
        with (
            patch(
                "lyrics.__main__.isolate", side_effect=lambda _p, tmp, _c: silence(tmp)
            ) as isolate,
            patch(
                "lyrics.__main__.transcribe",
                return_value={"language": "vi", "lines": []},
            ) as transcribe,
        ):
            d = process(p, "infer", c=self.c)
            process(p, "infer", c=self.c)
            process(p, "infer", c=dict(self.c, beam=3))
            self.assertEqual(isolate.call_count, 1)
            self.assertEqual(transcribe.call_count, 2)
            self.assertEqual(read(d / "asr.json")["lines"], [])
            self.assertEqual((d / "blind/lyrics.srt").read_text(encoding="utf-8").strip(), "")

    def test_reference_order_and_unmatched(self):
        from lyrics.reference import match

        def line(i, text):
            return {"start": float(i), "end": float(i + 1), "text": text}

        hyp = [
            line(0, "xin chào"),
            line(1, "người bạn"),
            line(2, "xyz"),
            line(3, "ngày mai"),
        ]
        result = match(hyp, parse("xin chào người bạn\nngày mai"), C)
        self.assertEqual(
            [r["source"] for r in result], ["reference", "asr", "reference"]
        )
        self.assertEqual(result[0]["segments"], [0, 2])
        self.assertTrue(all(r["review"] for r in result))

    def test_timing_silence(self):
        import numpy as np

        from lyrics.audio import trim_silent_words

        data = {"lines": [{"start": 0, "words": [{"start": 0, "end": 1, "word": "a"}]}]}
        with patch(
            "lyrics.audio.decode", return_value=np.array([[0.0] * 8000 + [0.25] * 8000])
        ):
            new = trim_silent_words("unused", data, C)
        self.assertAlmostEqual(new["lines"][0]["start"], 0.5 - C["timing"]["preroll"])
        self.assertEqual(data["lines"][0]["start"], 0)

    def test_variant_lookup(self):
        from lyrics.ingest import base_title

        self.assertEqual(base_title("Túp Lều Lý Tưởng - AM Remix"), "Túp Lều Lý Tưởng")
        self.assertEqual(
            identity("Artist - Song (FG Remix)", {}), ("Artist", "Song (FG Remix)")
        )
        self.assertEqual(identity("Song - AM Remix", {}), ("", "Song - AM Remix"))

    def test_review_html(self):
        from lyrics.review import build as page

        save(self.root / "metadata.json", {"title": "Title <demo>"})
        save(
            self.root / "aligned.json",
            [{"start": 1, "end": 2, "text": "a </script> b"}],
        )
        source = page(self.root, "synced", C).read_text(encoding="utf-8")
        self.assertIn("Title &lt;demo&gt;", source)
        self.assertEqual(source.count("</script>"), 1)

    def test_quiet_instrumental_is_not_retried(self):
        import numpy as np

        from lyrics.audio import recover

        audio = np.array([[0.5] * 16000 * 9 + [0.04] * 16000 * 9])
        data = {"language": "vi", "lines": [{"start": 0.0, "end": 9.0}]}
        with (
            patch("lyrics.audio.decode", return_value=audio),
            patch("lyrics.audio.configured", side_effect=AssertionError),
        ):
            self.assertEqual(recover(None, data, C), data)

    def test_fallback_after_promo(self):
        import numpy as np

        from lyrics.audio import recover

        data = {"language": "vi", "lines": []}
        row = {
            "text": "xin",
            "start": 0.2,
            "end": 0.9,
            "words": [{"word": "xin", "start": 0.2, "end": 0.9, "probability": 0.9}],
        }
        with (
            patch("lyrics.audio.decode", return_value=np.ones((1, 16000 * 6))),
            patch("lyrics.audio.configured") as model,
        ):
            model.return_value.transcribe.side_effect = [
                {"segments": [dict(row, text="subscribe")]},
                {"segments": [row]},
            ]
            results = recover(None, data, C)
            self.assertEqual(results["lines"][0]["text"], "xin")
            self.assertEqual(model.return_value.transcribe.call_count, 2)

    def test_duplicate_pcm_and_modified_chunks(self):
        from lyrics.common import digest
        from lyrics.provenance import membership

        for name in ["a", "b"]:
            silence(self.root / (name + ".wav"))
        with (self.root / "b.wav").open("ab") as f:
            f.write(b"ignored trailer")
        rows = [
            {"audio": name + ".wav", "group": name, "split": split}
            for name, split in [("a", "train"), ("b", "validation")]
        ]
        self.assertNotEqual(digest(self.root / "a.wav"), digest(self.root / "b.wav"))
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            membership(rows, self.root)
        with self.assertRaisesRegex(ValueError, "Changed audio"):
            membership([dict(rows[0], sha256="invalid")], self.root)

    def test_evaluation_isolated_and_weighted(self):
        from lyrics.benchmark import benchmark
        from lyrics.common import digest

        index = self.root / "holdout.jsonl"
        records = []
        for name, words in [("first", "một hai ba"), ("second", "bốn")]:
            (self.root / name).write_text(encoding="utf-8", newline="\n", data=name)
            (self.root / (name + ".txt")).write_text(encoding="utf-8", newline="\n", data=words)
            records.append(
                json.dumps({"audio": name, "reference": name + ".txt", "group": name})
            )
        save(index, "\n".join(records))

        def fake(audio, mode, online, c):
            self.assertEqual(mode, "infer")
            self.assertFalse(online)
            d = Path(c["output"]) / digest(audio)[:16]
            self.assertEqual(d.parent.name, "evaluation")
            d.mkdir(parents=True, exist_ok=True)
            silence(d / "mix.wav")
            if audio.name == "first":
                with (d / "mix.wav").open("r+b") as f:
                    f.seek(-2, 2)
                    f.write(bytes([1, 0]))
            text = "một hai ba" if audio.name == "first" else "năm"
            export(
                d / "blind",
                [
                    {
                        "text": text,
                        "start": 0,
                        "end": 0.9,
                        "words": [{"word": text, "start": 0, "end": 0.9}],
                    }
                ],
            )
            save(
                d / "timed.json",
                {"lines": [{"text": "một hai ba" if audio.name == "first" else "bốn"}]},
            )
            return d

        with patch("lyrics.benchmark.process", side_effect=fake):
            benchmark(index, self.c)
        summary = read(Path(self.c["output"]) / "benchmark.json")["summary"]
        self.assertEqual(summary["word_score"], 0.75)
        self.assertEqual(summary["exact_songs"], 1)
        self.assertFalse(summary["all_words_correct"])
        self.assertNotIn("line_hits", summary)
        (self.root / "first.txt").write_text(encoding="utf-8", newline="\n", data="[00:00.1]một hai ba")
        save(
            index,
            "\n".join(
                json.dumps(dict(json.loads(s), language=lang))
                for s, lang in zip(records, ["vi", "en"])
            ),
        )
        with patch("lyrics.benchmark.process", side_effect=fake):
            benchmark(index, self.c)
            result = read(Path(self.c["output"]) / "benchmark.json")
            self.assertEqual(result["summary"]["reference_lines"], 1)
            self.assertEqual(result["summary"]["hits"], 1)
            self.assertEqual(result["by_language"]["vi"]["word_score"], 1)
            self.assertNotIn("line_hits", result["by_language"]["en"])
            (self.root / "first.txt").write_text(encoding="utf-8", newline="\n", data="[00:01.1]một hai ba")
            with self.assertRaisesRegex(ValueError, "outside recording"):
                benchmark(index, self.c)

    def test_new_benchmark_excludes_previous_pilot_without_adapter(self):
        from lyrics.benchmark import benchmark
        from lyrics.common import digest, trial_spec
        from lyrics.trial import controls, settings_for

        trial, spec = trial_spec(self.root, "large_v3")
        trial.mkdir(parents=True)
        base = {"edits": 5, "tuned": False, "beam": 1, "adapter_sha256": ""}
        for d in [trial, self.root]:
            save(d / "manifest.jsonl", "")
        save(
            trial / "choice.json",
            {
                "winner": base,
                "options": [base],
                "model": spec["model"],
                "controls": controls(settings_for(trial, spec, False, 1)),
                "manifest_sha256": digest(trial / "manifest.jsonl"),
            },
        )
        old = self.root / "old"
        old.mkdir()
        silence(old / "mix.wav")
        save(
            self.root / "songs.json",
            [{"id": "old", "group": "Bài cũ", "split": "test"}],
        )
        c = dict(self.c, batch=dict(self.c["batch"], output=str(self.root)))
        index = self.root / "test.jsonl"
        save(self.root / "song.txt", "lời bài hát")
        save(self.root / "song", "changed audio container")
        item = {"audio": "song", "reference": "song.txt", "group": "bài cũ"}
        save(index, json.dumps(item))
        with patch("lyrics.benchmark.process", return_value=old) as run:
            with self.assertRaisesRegex(ValueError, "overlapping"):
                benchmark(index, c, trial="large_v3")
            run.assert_not_called()
            save(index, json.dumps(dict(item, group="new name")))
            with self.assertRaisesRegex(ValueError, "Duplicate audio"):
                benchmark(index, c, trial="large_v3")
            self.assertEqual(run.call_args.args[-1]["model"], "large-v3")
            run.reset_mock()
            save(old / "reference.txt", "LỜI BÀI\nhát!")
            save(self.root / "song.txt", "[00:01.20]lời bài hát")
            song = read(self.root / "songs.json")[0]
            song["reference_sha256"] = digest(old / "reference.txt")
            save(self.root / "songs.json", [song])
            with self.assertRaisesRegex(ValueError, "Repeated full lyrics"):
                benchmark(index, c, trial="large_v3")
            run.assert_not_called()
            save(old / "reference.txt", "changed")
            with self.assertRaisesRegex(ValueError, "reference changed"):
                benchmark(index, c, trial="large_v3")
            run.assert_not_called()
            save(self.root / "manifest.jsonl", "changed")
            with self.assertRaisesRegex(ValueError, "manifest changed"):
                benchmark(index, c, trial="large_v3")

    def test_language_consensus(self):
        from lyrics.audio import language_vote

        # A single high-energy intro should not dictate the rest of a song.
        windows = [
            {"en": 0.99, "vi": 0.01},
            {"en": 0.05, "vi": 0.95},
            {"en": 0.02, "vi": 0.98},
        ]
        self.assertEqual(language_vote(windows, "auto", C)["language"], "vi")
        self.assertEqual(language_vote([windows[0]], "vi", C)["language"], "en")
        self.assertEqual(
            language_vote([{"vi": 0.48, "en": 0.52}], "vi", C)["language"], "vi"
        )

    def test_explicit_language_skips_detection(self):
        p = self.root / "track.wav"
        silence(p)
        with (
            patch(
                "lyrics.__main__.isolate", side_effect=lambda _p, tmp, _c: silence(tmp)
            ),
            patch("lyrics.__main__.detect_song_language", side_effect=AssertionError),
            patch(
                "lyrics.__main__.transcribe",
                return_value={"language": "en", "lines": []},
            ) as asr,
        ):
            process(p, "infer", c=dict(self.c, language="en"))
            self.assertEqual(asr.call_args.args[1]["language"], "en")

    def test_holdout_folder(self):
        from lyrics.holdout import prepare

        vi = self.root / "vi"
        vi.mkdir()
        silence(vi / "Bài hát.wav")
        with self.assertRaisesRegex(ValueError, "Thiếu lời"):
            prepare(self.root, C)
        (vi / "Bài hát.txt").write_text(encoding="utf-8", newline="\n", data="Một câu")
        (vi / "Bài hát.lrc").write_text(encoding="utf-8", newline="\n", data="[00:00.10]Một câu")
        self.assertEqual(prepare(self.root, C), 1)
        row = read(self.root / "test.jsonl")
        self.assertEqual(row["reference"], "vi/Bài hát.lrc")
        self.assertEqual(row["language"], "vi")

    def test_pilot_uses_reference_words_only(self):
        from lyrics.pilot_data import anchors

        reference = parse("một hai ba bốn năm sáu\nbảy tám chín mười")
        source = [
            "một",
            "hai",
            "sai",
            "bốn",
            "năm",
            "sáu",
            "bảy",
            "tám",
            "chín",
            "mười",
        ]
        hyp = [
            {
                "words": [
                    {"word": word, "start": i, "end": i + 0.6}
                    for i, word in enumerate(source)
                ]
            }
        ]
        rows = anchors(reference, hyp, C["batch"])
        self.assertEqual(len(rows), 1)
        self.assertIn("ba", rows[0]["text"])
        self.assertNotIn("sai", rows[0]["text"])
        self.assertFalse(
            anchors(
                parse("entirely different lyrics on this recording"), hyp, C["batch"]
            )
        )

    def test_repair_rejects_compressed_hallucination(self):
        from lyrics.loops import repaired_segment

        words = [{"word": "oh", "start": 15.11, "end": 15.13} for _ in range(11)]
        self.assertIsNone(repaired_segment(words, C["output_filter"]))
        self.assertIsNone(repaired_segment([], C["output_filter"]))
        self.assertIsNotNone(repaired_segment(words[:1], C["output_filter"]))
        phrase = [
            {"word": w, "start": i * 0.3, "end": (i + 1) * 0.3}
            for i, w in enumerate(["xin", "chào"])
        ]
        self.assertEqual(
            repaired_segment(phrase, C["output_filter"])["text"], "xin chào"
        )

    def test_short_chorus_is_not_a_decoder_loop(self):
        from lyrics.loops import looping

        self.assertFalse(looping({"text": "hát lên " * 3}, C["batch"]))
        self.assertTrue(looping({"text": "hát lên " * 70}, C["batch"]))

    def test_subtitles_cap_extreme_runs_without_changing_raw_or_times(self):
        from lyrics.loops import clean_output

        text = "Ooo ơ" + "i" * 100 + " 2026"
        word = {"word": text, "start": 1.0, "end": 4.0}
        raw = {"lines": [{"text": text, "words": [word]}]}
        result = clean_output(None, raw, C)
        row = result["lines"][0]
        self.assertEqual(row["text"], "Ooo ơiii 2026")
        self.assertEqual(row["words"][0], dict(word, word=row["text"]))
        self.assertEqual(raw["lines"][0]["words"][0]["word"], text)
        self.assertEqual(clean_output(None, result, C), result)

    def test_trial_excludes_held_out_audio(self):
        from lyrics.selection import prepare

        manifest = self.root / "manifest.jsonl"
        save(manifest, json.dumps({"audio": "song/chunks/001.wav", "split": "test"}))
        with self.assertRaisesRegex(ValueError, "development chunks"):
            prepare(self.root, self.root / "alternate")

    def test_pilot_cache_controls(self):
        from lyrics.batch import inference_settings

        original = inference_settings(C)
        self.assertEqual(
            original, inference_settings(dict(C, batch=dict(C["batch"], lr=0.002)))
        )
        self.assertNotEqual(
            original,
            inference_settings(dict(C, batch=dict(C["batch"], retry_window=5))),
        )

    def test_document_review_has_no_model_timestamps(self):
        from lyrics.review import build as page

        save(self.root / "metadata.json", {"title": "Song"})
        save(self.root / "reference.txt", "câu một\n\ncâu hai\n")
        source = page(self.root, "document", C).read_text(encoding="utf-8")
        rows = json.loads(source.split("const rows=", 1)[1].split(";\n", 1)[0])
        self.assertEqual([r["text"] for r in rows], ["câu một", "câu hai"])
        self.assertTrue(all(r["start"] is None and r["end"] is None for r in rows))

    def test_bad_synced_result_keeps_plain_fallback(self):
        from lyrics.ingest import discover

        meta = {"name": "Song", "title": "Song", "artist": "Singer", "duration": 10}
        item = {
            "id": 1,
            "artistName": "Singer",
            "trackName": "Song",
            "duration": 10,
            "syncedLyrics": "[00:30]wrong",
            "plainLyrics": "actual line",
        }
        with patch("lyrics.ingest.search", return_value=[item]):
            found = discover(self.root / "Song.wav", meta, C, True)
        self.assertEqual(found["lines"], parse("actual line"))
        self.assertEqual(found["flags"], [])

    def test_medley_review_is_offline_resumable_and_separate(self):
        from lyrics.recheck import recheck

        folder = self.root
        silence(folder / "vocals.wav")
        save(folder / "reference.txt", "original")
        save(folder / "metadata.json", {"title": "medley"})
        rows = [
            {"text": "one two three", "start": 1, "end": 3},
            {"text": "four five six", "start": 55, "end": 57},
        ]
        save(folder / "timed.json", {"language": "en", "lines": rows})
        c = dict(C, recheck=dict(C["recheck"], min_words=3))
        hints = [["A", "X"], ["B", "Y"]]
        choices = [
            [
                {
                    "id": i,
                    "artistName": a,
                    "trackName": t,
                    "syncedLyrics": "[00:01]" + rows[i]["text"],
                }
            ]
            for i, (a, t) in enumerate(hints)
        ]
        with patch("lyrics.recheck.search", side_effect=choices):
            first = recheck(folder, hints, c, online=True)
        self.assertEqual(len(first["parts"]), 2)
        self.assertTrue(first["draft"] and first["review_required"])
        self.assertEqual(
            (folder / "recheck/draft.txt").read_text(encoding="utf-8"), "one two three\nfour five six\n"
        )
        with (
            patch("lyrics.recheck.search", side_effect=AssertionError),
            patch(
                "lyrics.reference.align",
                side_effect=lambda _, r, *args: [dict(r[0], words=[])],
            ) as align,
        ):
            self.assertEqual(first, recheck(folder, hints, c, align=True))
            self.assertEqual(align.call_count, 2)
            recheck(folder, hints, c, align=True)
            self.assertEqual(align.call_count, 2)
        aligned = read(folder / "recheck/aligned.json")
        self.assertEqual([r["start"] for r in aligned], [1, 55])
        self.assertEqual([r["line"] for r in aligned], [1, 2])
        self.assertFalse((folder / "approved.json").exists())
        self.assertFalse((folder / "aligned.json").exists())
        self.assertEqual((folder / "reference.txt").read_text(encoding="utf-8"), "original")
        save(
            folder / "timed.json",
            {"language": "en", "lines": [dict(rows[0], text="another unrelated song")]},
        )
        self.assertFalse(recheck(folder, hints, c)["draft"])
        self.assertFalse((folder / "review-recheck.html").exists())
        self.assertFalse((folder / "recheck/draft.txt").exists())

    def test_long_instrumental_alone_does_not_imply_medley(self):
        from lyrics.recheck import choose

        rows = [
            {"text": "a b c", "start": 1, "end": 3},
            {"text": "a b c", "start": 45, "end": 47},
        ]
        item = {"artist": "x", "title": "y", "lines": rows, "synced": False}
        cfg = dict(C["recheck"], min_words=3)
        result = choose(rows, {("a", "b", "c"): item}, cfg)
        self.assertEqual(len(result), 1)
        self.assertFalse(result[0]["accepted"])

    def test_decoder_validation_guards(self):
        from lyrics.common import digest
        from lyrics.decoder_eval import measure, validation_songs
        from lyrics.provenance import pcm_id

        d = self.root / "track"
        (d / "alignment").mkdir(parents=True)
        silence(d / "mix.wav")
        silence(d / "vocals.wav")
        save(d / "alignment/complete.json", [digest(d / "vocals.wav")])
        song = {"group": "song", "id": "track", "split": "train"}
        save(self.root / "songs.json", [song])
        entry = {
            "group": "song",
            "split": "validation",
            "audio": "track/chunks/0.wav",
            "mix_pcm": pcm_id(d / "mix.wav"),
        }
        save(self.root / "manifest.jsonl", json.dumps(entry))
        self.assertEqual(validation_songs(self.root), [song])
        save(self.root / "songs.json", [dict(song, split="test")])
        with self.assertRaisesRegex(ValueError, "disjoint"):
            validation_songs(self.root)
        save(self.root / "songs.json", [song])
        (d / "vocals.wav").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "stem"):
            validation_songs(self.root)
        score = measure(parse("một hai ba bốn"), parse("một tám ba"))
        self.assertEqual(
            (score["replace"], score["delete"], score["insert"]), (1, 1, 0)
        )
        self.assertEqual(score["wer"], 0.5)

    def test_fast_phrase_loop_spans_segments_but_preserves_chorus(self):
        from lyrics.loops import collapse_fast_repeats

        def rows(step):
            result = []
            for i in range(6):
                words = [
                    {
                        "word": w,
                        "start": (4 * i + j) * step,
                        "end": (4 * i + j + 1) * step,
                    }
                    for j, w in enumerate(["cùng", "nhau", "hát", "vang"])
                ]
                result.append(
                    {
                        "words": words,
                        "text": "cùng nhau hát vang",
                        "start": words[0]["start"],
                        "end": words[-1]["end"],
                    }
                )
            return result

        normal = rows(0.3)
        self.assertEqual(collapse_fast_repeats(normal, C["output_filter"]), normal)
        fast = rows(0.05)
        self.assertEqual(
            collapse_fast_repeats(fast, C["output_filter"]), [fast[0], fast[-1]]
        )
        self.assertEqual(collapse_fast_repeats(fast[:3], C["output_filter"]), fast[:3])

    def test_recovery_excludes_context_words(self):
        import numpy as np

        from lyrics.audio import recover

        clip = np.ones((1, 16000 * 8), dtype=float)
        original = {"language": "en", "lines": [{"start": 6.5, "end": 8}]}
        words = [
            {"word": s, "start": t, "end": t + 0.1, "probability": 0.95}
            for s, t in [("kept", 1), ("outside", 6.7)]
        ]
        with (
            patch("lyrics.audio.decode", return_value=clip),
            patch("lyrics.audio.configured") as net,
        ):
            net.return_value.transcribe.return_value = {
                "segments": [
                    {"start": 1, "end": 6.8, "words": words, "text": "kept outside"}
                ]
            }
            row = recover(None, original, C)["lines"][0]
        self.assertEqual(row["text"], "kept")
        self.assertEqual(row["decoder_text"], "kept outside")

    def test_named_trials_are_isolated_from_editor(self):
        from lyrics.common import trial_spec

        baseline, base = trial_spec(self.root)
        trial, opts = trial_spec(self.root, "turbo")
        self.assertEqual(baseline, self.root / "backbone")
        self.assertEqual(base["model"], C["model"])
        self.assertEqual(trial, self.root / "trials" / "turbo")
        self.assertEqual(opts["model"], "large-v3-turbo")
        with self.assertRaises(ValueError):
            trial_spec(self.root, "../backbone")

    def test_pretrained_validation_resumes_without_adapter(self):
        from lyrics.batch import config
        from lyrics.common import digest
        from lyrics.decoder_eval import decode

        d = self.root / "song"
        d.mkdir()
        silence(d / "vocals.wav")
        save(d / "reference.txt", "hello")
        item = {
            "id": "song",
            "language": "en",
            "reference_sha256": digest(d / "reference.txt"),
        }
        raw = {
            "language": "en",
            "lines": [
                {
                    "text": "hello",
                    "start": 0,
                    "end": 0.5,
                    "words": [{"start": 0, "end": 0.5, "word": "hello"}],
                }
            ],
        }
        output = self.root / "validation"
        c = dict(config(), language="en")
        with (
            patch("lyrics.decoder_eval.transcribe", return_value=raw) as transcribe,
            patch("lyrics.decoder_eval.recover", return_value=raw) as recover,
        ):
            first = decode(self.root, output, c, item)
            self.assertEqual(first["final"]["wer"], 0.0)
            self.assertEqual(first, decode(self.root, output, c, item))
            self.assertEqual(transcribe.call_count, 1)
            self.assertEqual(recover.call_count, 1)
            (output / "1" / "song" / "asr.json").unlink()
            decode(self.root, output, c, item)
            self.assertEqual(transcribe.call_count, 1)
            self.assertEqual(recover.call_count, 2)
            # A changed recovery threshold invalidates recovery, not model output.
            softer = dict(c, retry_relative_db=c["retry_relative_db"] + 4)
            decode(self.root, self.root / "soft", softer, item, reuse=output)
            self.assertEqual(transcribe.call_count, 1)
            self.assertEqual(recover.call_count, 3)
            decode(
                self.root,
                self.root / "new",
                dict(softer, language="vi"),
                item,
                reuse=output,
            )
            self.assertEqual(transcribe.call_count, 2)
            save(output / "1" / "song" / "raw.json", {})
            decode(self.root, self.root / "corrupt", softer, item, reuse=output)
            self.assertEqual(transcribe.call_count, 3)

    def test_batch_resumes_recovery_and_recreates_missing_exports(self):
        from lyrics.batch import predict

        song = self.root / "song"
        song.mkdir()
        silence(song / "vocals.wav")
        save(
            self.root / "songs.json",
            [{"id": "song", "language": "vi", "split": "test"}],
        )
        raw = {"language": "vi", "lines": []}
        dest = song / "base"
        with (
            patch("lyrics.batch.transcribe", return_value=raw) as transcribe,
            patch(
                "lyrics.batch.recover",
                side_effect=[RuntimeError("stop"), raw, raw, raw],
            ) as recover,
            patch("lyrics.batch.trim_silent_words", return_value=raw),
            patch("lyrics.batch.repair", return_value=raw),
        ):
            with self.assertRaisesRegex(RuntimeError, "stop"):
                predict(self.root, "base")
            predict(self.root, "base")
            predict(self.root, "base")
            self.assertEqual(recover.call_count, 2)
            save(dest / "recovery.state.json", ["older"])
            predict(self.root, "base")
            (dest / "lyrics.srt").unlink()
            predict(self.root, "base")
            self.assertTrue((dest / "lyrics.srt").is_file())
            self.assertEqual(recover.call_count, 4)
            self.assertEqual(transcribe.call_count, 1)

    def test_recovery_splits_only_sustained_silence(self):
        import numpy as np

        from lyrics.audio import retry_windows

        strong = np.array([2, 3, 4, 14, 15])
        loose = np.array([1, 2, 3, 4, 5, 13, 14, 15, 16])
        cfg = dict(C, retry_break_seconds=3)
        self.assertEqual(len(list(retry_windows(10, 19, strong, loose, C))), 1)
        first, second = retry_windows(10, 19, strong, loose, cfg)
        for a, b in zip(first, second):
            self.assertLessEqual(10, a[0])
            self.assertLessEqual(a[2], b[0])
            self.assertLessEqual(b[2], 19)
        self.assertEqual(len(list(retry_windows(10, 19, strong[:3], loose, cfg))), 1)
        self.assertEqual(list(retry_windows(10, 19, strong, loose[:0], cfg)), [])

    def test_recovery_choice_requires_fewer_validation_edits(self):
        from lyrics.common import digest, trial_spec
        from lyrics.trial import controls, freeze, selected_config, settings_for

        old, spec = trial_spec(self.root, "large_v3")
        trial, _ = trial_spec(self.root, "large_soft")
        old.mkdir(parents=True)
        manifest = self.root / "manifest.jsonl"
        save(manifest, "")
        baseline = {
            "tuned": False,
            "beam": 1,
            "adapter_sha256": "",
            "edits": 1,
            "words": 2,
            "songs": [{"id": "dev"}],
        }
        decision = {
            "model": spec["model"],
            "manifest_sha256": digest(manifest),
            "options": [baseline],
            "winner": baseline,
            "controls": controls(settings_for(old, spec, False, 1)),
        }
        save(old / "choice.json", decision)
        metrics = {"reference_words": 2, "delete": 1, "insert": 0, "replace": 0}
        with (
            patch(
                "lyrics.retry_trial.validation_songs",
                return_value=[{"id": "dev", "language": "vi"}],
            ),
            patch("lyrics.retry_trial.decode", return_value={"final": metrics}),
            patch("lyrics.retry_trial.verify_lines", return_value=metrics),
        ):
            self.assertEqual(freeze(self.root, "large_soft"), decision)
            self.assertFalse((trial / "choice.json").exists())
            metrics["delete"] = 0
            freeze(self.root, "large_soft")
            cfg = selected_config(self.root, "large_soft")
            self.assertEqual(
                cfg["retry_relative_db"], C["trials"]["large_soft"]["retry_relative_db"]
            )
            self.assertEqual(cfg["beam"], 1)
            self.assertEqual(read(old / "choice.json"), decision)

    def test_mapped_weights_match_reference(self):
        import base64
        import gzip
        import os
        from dataclasses import asdict
        from types import SimpleNamespace

        import torch
        import whisper
        from whisper.model import ModelDimensions, Whisper

        from lyrics.common import digest
        from lyrics.mapped import cached_model, load_mapped

        dims = ModelDimensions(4, 8, 8, 1, 1, 32, 12, 8, 1, 1)
        with torch.no_grad():
            base = Whisper(dims)
            base.decoder.positional_embedding.zero_()
            base.half().float()
            heads = base64.b85encode(gzip.compress(bytes([1])))
            base.set_alignment_heads(heads)
            path = self.root / "whisper/test.pt"
            path.parent.mkdir()
            torch.save(
                {
                    "dims": asdict(dims),
                    "model_state_dict": {
                        k: v.half() for k, v in base.state_dict().items()
                    },
                },
                path,
            )
            source = SimpleNamespace(
                _MODELS={"test": f"https://example.org/{digest(path)}/test.pt"},
                _ALIGNMENT_HEADS={"test": heads},
                Whisper=whisper.Whisper,
            )
            with patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.root)}):
                self.assertEqual(cached_model(source, "test"), path)
                self.assertIsNone(cached_model(source, "unlisted"))
                mapped = load_mapped(source, "test", path, "cpu")
                x = torch.randn(1, 4, 16)
                t = torch.tensor([[1, 3]])
                torch.testing.assert_close(mapped(x, t), base(x, t))
                torch.testing.assert_close(mapped.decoder.mask, base.decoder.mask)
                torch.testing.assert_close(
                    mapped.alignment_heads.to_dense(), base.alignment_heads.to_dense()
                )
                source._MODELS["test"] = "https://example.org/invalid/test.pt"
                with self.assertRaisesRegex(ValueError, "checksum"):
                    cached_model(source, "test")

    def test_export_readback_checks_content_and_timing(self):
        from lyrics.export_check import check

        wav = self.root / "mix.wav"
        silence(wav)
        folder = self.root / "blind"
        row = {
            "text": "Chào em",
            "start": 0.126,
            "end": 0.82,
            "words": [
                {"word": "Chào", "start": 0.126, "end": 0.34},
                {"word": "em", "start": 0.35, "end": 0.82},
            ],
        }
        export(folder, [row])
        rows = check(folder, wav)
        self.assertEqual(rows[0]["words"][0]["start"], 0.13)
        self.assertTrue((folder / "export-check.json").exists())
        for ext, before, after in [
            ("srt", "00:00:00,820", "00:00:01,200"),
            ("lrc", "Chào", "Tạm biệt"),
            ("words.lrc", "00:00.35", "00:00.01"),
        ]:
            f = folder / f"lyrics.{ext}"
            original = f.read_text(encoding="utf-8")
            f.write_text(encoding="utf-8", newline="\n", data=original.replace(before, after))
            with self.assertRaises(ValueError):
                check(folder, wav)
            self.assertFalse((folder / "export-check.json").exists())
            f.write_text(encoding="utf-8", newline="\n", data=original)
        export(folder, [])
        self.assertEqual(check(folder, wav), [])

    def test_trial_prefers_original_on_tie_and_rejects_changed_options(self):
        from lyrics.common import trial_spec
        from lyrics.trial import choose, controls, selected_config, settings_for

        trial, spec = trial_spec(self.root, "large_v3")
        trial.mkdir(parents=True)
        base = {"edits": 5, "tuned": False, "beam": 1, "adapter_sha256": ""}
        candidate = dict(base, tuned=True, adapter_sha256="fake")
        self.assertEqual(choose([candidate, base]), base)
        self.assertEqual(choose([dict(candidate, edits=4), base])["tuned"], True)
        decision = {
            "winner": base,
            "options": [candidate, base],
            "model": spec["model"],
            "controls": controls(settings_for(trial, spec, False, 1)),
        }
        save(trial / "choice.json", decision)
        self.assertEqual(selected_config(self.root, "large_v3")["adapter"], "")
        decision["controls"]["min_db"] = 1
        save(trial / "choice.json", decision)
        with self.assertRaisesRegex(ValueError, "Configuration"):
            selected_config(self.root, "large_v3")

    def test_no_trial_uses_test_labels_for_selection(self):
        from lyrics.common import digest, trial_spec
        from lyrics.trial import freeze

        trial, spec = trial_spec(self.root, "large_v3")
        trial.mkdir(parents=True)
        for folder in (self.root, trial):
            save(
                folder / "manifest.jsonl",
                json.dumps({"split": "validation", "group": "reserved"}),
            )
        save(self.root / "songs.json", [{"group": "reserved", "split": "test"}])
        (trial / "best.pt").write_bytes(b"sample")
        save(
            trial / "validation.json",
            {
                "manifest_sha256": digest(trial / "manifest.jsonl"),
                "model": spec["model"],
                "adapter_sha256": digest(trial / "best.pt"),
            },
        )
        with self.assertRaisesRegex(ValueError, "disjoint"):
            freeze(self.root, "large_v3")
        self.assertFalse((trial / "choice.json").exists())

    def test_editor_bridge_matches_integration(self):
        root = Path(__file__).resolve().parent
        self.assertEqual(
            (root / "integration/vocal_bridge.py").read_text(encoding="utf-8"),
            (root / "editor/haybros/vocal_bridge.py").read_text(encoding="utf-8"),
        )

    def test_editor_lists_only_valid_local_trials(self):
        import os

        from integration.vocal_bridge import (
            available_trials,
            is_experiment,
            pilot_ready,
            venv_python,
        )
        from lyrics.common import digest

        self.assertFalse(is_experiment("trial:../other"))
        self.assertFalse(is_experiment("trial:"))
        self.assertTrue(is_experiment("trial:large_v3"))
        venv_python(self.root).parent.mkdir(parents=True)
        venv_python(self.root).touch()
        save(
            self.root / "config.toml",
            '[batch]\noutput="output"\n[trials.demo]\nmodel="small"\n',
        )
        trial = self.root / "output/trials/demo"
        trial.mkdir(parents=True)
        weight = trial / "best.pt"
        weight.write_bytes(b"sample")
        with patch.dict(os.environ, {"HAY_VOCALS": str(self.root)}):
            self.assertEqual(available_trials(), {})
            winner = {"tuned": True, "adapter_sha256": digest(weight), "beam": 1}
            save(trial / "choice.json", {"model": "small", "winner": winner})
            self.assertTrue(pilot_ready("trial:demo"))
            weight.write_bytes(b"replacement")
            self.assertFalse(pilot_ready("trial:demo"))
            save(
                trial / "choice.json",
                {
                    "model": "small",
                    "winner": dict(winner, tuned=False, adapter_sha256=""),
                },
            )
            self.assertIn("trial:demo", available_trials())

    def test_docx_sidecars_are_unicode_aware_and_refresh(self):
        import unicodedata

        from docx import Document

        from lyrics.ingest import sidecars

        audio = self.root / "Lưu niên .wav"
        silence(audio)
        original = self.root / unicodedata.normalize("NFD", "LƯU NIÊN.lrs.DOCX")

        def write_song(text):
            doc = Document()
            doc.add_paragraph("[Verse]")
            doc.add_paragraph(text)
            doc.save(original)

        write_song("Mùa thu")
        (self.root / "~$Lưu niên.docx").touch()
        self.assertEqual(sidecars(audio), [original])
        d = process(audio, "pair", c=self.c)
        self.assertEqual(read(d / "pair.json")["lines"], parse("Mùa thu"))
        write_song("Đêm về")
        process(audio, "pair", c=self.c)
        self.assertEqual(read(d / "pair.json")["lines"], parse("Đêm về"))
        (self.root / "Lưu niên.lrc").write_text(encoding="utf-8", newline="\n", data="[00:00.12]Lời đã căn")
        process(audio, "pair", c=self.c)
        self.assertEqual(read(d / "pair.json")["lines"][0]["start"], 0.12)

    def test_docx_in_holdout_and_malformed_fallback(self):
        from docx import Document

        from lyrics.holdout import prepare
        from lyrics.ingest import discover

        folder = self.root / "en"
        folder.mkdir()
        audio = folder / "Track.wav"
        silence(audio)
        doc = Document()
        doc.add_paragraph("First line\nSecond line")
        path = folder / "Track.docx"
        doc.save(path)
        self.assertEqual(prepare(self.root, C), 1)
        self.assertEqual(read(self.root / "test.jsonl")["reference"], "en/Track.docx")
        path.write_bytes(b"damaged")
        audio.with_suffix(".txt").write_text(encoding="utf-8", newline="\n", data="local words")
        result = discover(
            audio, {"title": "Track", "name": "Track.wav", "duration": 1}, C, False
        )
        self.assertTrue(result["errors"])
        self.assertEqual(result["lines"], parse("local words"))
