"""Smoke-test the actual Qt model picker, project and isolated transcription worker."""

import argparse
import json
import os
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def check(audio, language, model, original=None):
    from haybros.auto_video import audio_duration
    from haybros.auto_video_ui import TaskShell
    from haybros.lyrics import parse_lyrics
    from haybros.studio_project import load_studio_project, save_studio_project
    from haybros.studio_tools import LyricsWorker
    from haybros.vocal_bridge import pilot_ready
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    window = TaskShell()
    picker = window.studio.asr_model
    assert pilot_ready(model) and picker.findData(model) >= 0
    # Avoid changing the model preference in the user's QSettings.
    picker.blockSignals(True)
    picker.setCurrentIndex(picker.findData(model))
    if model.startswith("engine:"):
        # Exercise the actual selector signal without modifying saved settings.
        from unittest.mock import patch

        with patch.object(window.studio.settings, "setValue"):
            picker.blockSignals(False)
            picker.currentIndexChanged.emit(picker.currentIndex())
            assert not window.studio.asr_language.isEnabled()
            expected = model.split(":")[1]
            assert window.studio.asr_language.currentData() == (
                None if expected == "auto" else expected
            )
            picker.blockSignals(True)
    print("Selected", picker.currentText(), flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp)
        project = output / "trial.hay"
        save_studio_project(
            project,
            audio=audio,
            visual=None,
            lyrics_file=None,
            doc=None,
            palette=window.studio.palette,
            aspect_ratio="16:9",
            placement="left",
            asr_language=language,
            asr_model=picker.currentData(),
        )
        data = load_studio_project(project)
        assert data["asr_model"] == model and data["audio"] == audio
        worker = LyricsWorker(
            audio, output, data["asr_model"], language, window, original=original
        )
        errors = []
        ready = []
        worker.failed.connect(errors.append)
        worker.ready.connect(ready.append)
        worker.status.connect(print)
        worker.start()
        worker.wait()
        app.processEvents()
        if errors:
            raise RuntimeError(errors[0])
        assert ready and Path(ready[0]).is_file()
        if original:
            info = json.loads(
                Path(ready[0]).with_suffix(".lyrics-info.json").read_text(encoding="utf-8")
            )
            assert info["original_preserved"] and info["kind"] == "reference-aligned"
            assert info["language"] == language
        duration = audio_duration(audio)
        for fmt in ("lrc", "srt"):
            (path,) = output.glob("*." + fmt)
            lines = parse_lyrics(path, duration)
            assert lines and all(r.text.strip() and r.start < r.end for r in lines)
            if original:
                assert len(lines) == info["lines"]
                assert [r.text for r in lines] == original.strip().splitlines()
            print(fmt, len(lines), "lines")
    print("Qt project and worker passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", type=Path)
    parser.add_argument("--language", choices=["vi", "en"], required=True)
    parser.add_argument("--model", default="medium-lora")
    parser.add_argument(
        "--reference", type=Path, help="Plain text, one lyric line per row"
    )
    args = parser.parse_args()
    check(
        args.audio.resolve(),
        args.language,
        args.model,
        args.reference.read_text(encoding="utf-8") if args.reference else None,
    )
