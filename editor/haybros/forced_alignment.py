"""Optional known-text forced alignment using stable-ts, never uniform re-timing.

ASR asks what was sung. This module asks when supplied words occurred. Singing
with accompaniment remains difficult: structurally valid output is an estimate,
not proof of correct acoustic boundaries. A JSON sidecar preserves the backend's
word ends/probabilities and explicit review warnings.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable
import importlib
import importlib.metadata
import importlib.util
import json
import math
import re
import sys
import unicodedata

BACKEND_VERSION = '2.19.1'
MODELS = {'tiny', 'base', 'small', 'medium', 'large-v3'}


class AlignmentError(RuntimeError):
    """Alignment did not establish usable timing for every supplied word."""


class AlignmentCancelled(AlignmentError):
    pass


@dataclass(frozen=True)
class AlignedWord:
    word: str
    start: float
    end: float
    probability: float | None = None


def alignment_install_command() -> list[str]:
    """Run with the app's Python in a worker; no shell or system install needed.

    These optional versions support the bundled Python 3.12/Apple Silicon. The
    source stable-ts repository is archived, so the integration is pinned rather
    than installing an unreviewed latest fork.
    """
    return [sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check',
            f'stable-ts=={BACKEND_VERSION}', 'openai-whisper==20250625',
            'torch==2.5.1', 'torchaudio==2.5.1', 'numpy==1.26.4']


def alignment_runtime_status() -> tuple[bool, str]:
    # Do not import PyTorch on the UI thread. Successful import/model load is
    # verified in align_known_lyrics's background worker, not claimed here.
    try:
        missing = [name for name in ('stable_whisper', 'whisper', 'torch', 'torchaudio')
                   if importlib.util.find_spec(name) is None]
        if missing:
            return False, 'Chưa cài bộ căn lời chuẩn (stable-ts/PyTorch). Dùng nút Cài bộ căn lời chuẩn trong app.'
        version = importlib.metadata.version('stable-ts')
        return True, f'stable-ts {version} đã cài; model và khả năng chạy sẽ được kiểm tra khi căn lời.'
    except (ImportError, ValueError, importlib.metadata.PackageNotFoundError) as exc:
        return False, 'Chưa sẵn sàng bộ căn lời chuẩn: ' + str(exc)


def _key(word: str) -> str:
    return ''.join(ch for ch in unicodedata.normalize('NFKC', word).casefold() if ch.isalnum())


def _normalise_lines(text: str) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        raise ValueError('Dán lời hát chuẩn trước khi căn timing.')
    from .lyrics import original_lyric_rows
    lines = original_lyric_rows(text)
    if sum(len(line) for line in lines) > 150_000:
        raise ValueError('Lời quá dài. Hãy chia thành từng bài trước khi căn timing.')
    for line in lines:
        if any(not _key(token) for token in line.split()):
            raise ValueError('Không để dấu câu hoặc nhãn đoạn đứng riêng; chỉ dán phần lời thực sự được hát.')
    return lines


def _read_words(result, duration: float) -> list[AlignedWord]:
    if result is None:
        raise AlignmentError('Model không tìm được timing. Kiểm tra lời có khớp bản audio không.')
    if hasattr(result, 'to_dict'):
        result = result.to_dict()
    if not isinstance(result, dict) or not isinstance(result.get('segments'), list):
        raise AlignmentError('Bộ căn lời trả kết quả không hợp lệ; không tạo timing ước lượng thay thế.')
    words = []
    previous_start = -1.0
    previous_end = -1.0
    for segment in result['segments']:
        for word in segment.get('words', []):
            raw = str(word.get('word', ''))
            if not _key(raw):
                # Punctuation has no sung onset; original punctuation is restored
                # on its lexical word, never assigned a made-up phonetic boundary.
                continue
            try:
                start, end = float(word['start']), float(word['end'])
            except (KeyError, ValueError, TypeError) as exc:
                raise AlignmentError('Thiếu timestamp của từ trong kết quả căn lời.') from exc
            if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end <= duration + .002):
                raise AlignmentError(f'Timing của từ «{raw.strip()}» chưa hợp lệ hoặc không tìm thấy trong audio; cần kiểm tra lại.')
            if start < previous_start or end < previous_end:
                raise AlignmentError('Timing từng từ bị đảo thứ tự. Không tự sắp xếp để che lỗi của model.')
            end = min(end, duration)  # Only audio sample rounding tolerance.
            if end <= start:
                raise AlignmentError('Từ cuối không có khoảng thời gian hợp lệ trong audio.')
            probability = word.get('probability')
            if probability is not None:
                try:
                    probability = float(probability)
                except (ValueError, TypeError):
                    probability = None
                if probability is not None and not (math.isfinite(probability) and 0 <= probability <= 1):
                    probability = None
            words.append(AlignedWord(raw, start, end, probability))
            previous_start, previous_end = start, end
    if not words:
        raise AlignmentError('Không có timestamp từng từ. Không tạo lyrics bằng cách chia đều thời gian.')
    return words


def map_aligned_words(lines: list[str], measured: list[AlignedWord]) -> list[dict]:
    """Restore exact supplied wording/grouping only at measured token boundaries.

    The backend may split a contraction into subwords; joining those preserves
    measured boundaries. If a backend token merges multiple supplied words, the
    intermediate onset is unknown and the entire conversion is rejected.
    """
    observed_keys = [_key(word.word) for word in measured]
    supplied = [token for line in lines for token in line.split()]
    if ''.join(observed_keys) != ''.join(_key(token) for token in supplied):
        raise AlignmentError('Kết quả căn lời thiếu hoặc khác từ so với lời đã dán. Không tự thêm/bớt lời hoặc đoán timing.')
    cursor = 0
    output = []
    for line in lines:
        aligned = []
        for token in line.split():
            target = _key(token)
            parts = []
            found = ''
            while cursor < len(measured) and len(found) < len(target):
                parts.append(measured[cursor])
                found += observed_keys[cursor]
                cursor += 1
            if not parts or found != target:
                raise AlignmentError('Model gộp nhiều từ vào một mốc; chưa đủ timing cho từng từ. Hãy sửa trong phòng căn lời.')
            probabilities = [part.probability for part in parts if part.probability is not None]
            aligned.append(AlignedWord(token, parts[0].start, parts[-1].end,
                                       min(probabilities) if probabilities else None))
        output.append({'text': line, 'start': aligned[0].start, 'end': aligned[-1].end,
                       'words': [asdict(word) for word in aligned]})
    if cursor != len(measured):
        raise AlignmentError('Có từ thừa trong kết quả căn lời.')
    return output


def _stamp(seconds: float, *, srt: bool = False) -> str:
    if srt:
        ms = round(seconds * 1000)
        return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}'
    cs = round(seconds * 100)
    return f'{cs // 6000:02}:{cs // 100 % 60:02}.{cs % 100:02}'


def _save_outputs(output_base: Path, lines: list[dict], metadata: dict) -> list[Path]:
    base = Path(output_base)
    outputs = [base.with_suffix('.lrc'), base.with_suffix('.srt'), base.with_suffix('.alignment.json')]
    if any(path.exists() for path in outputs):
        raise FileExistsError('Đã có file kết quả tại tên này. Chọn tên mới để giữ nguyên lyrics cũ.')
    lrc = ['[re:HAY AI Editor - known-text forced alignment; review required]']
    srt = []
    for index, line in enumerate(lines, 1):
        # Preserve the original internal spacing/punctuation in both outputs.
        matches = list(re.finditer(r'\S+', line['text']))
        content = []
        for i, (match, word) in enumerate(zip(matches, line['words'])):
            whitespace = line['text'][matches[i-1].end():match.start()] if i else ''
            content.append(f'<{_stamp(word["start"])}>{whitespace}{match.group()}')
        lrc.append(f'[{_stamp(line["start"])}]' + ''.join(content))
        srt.append(f'{index}\n{_stamp(line["start"],srt=True)} --> {_stamp(line["end"],srt=True)}\n{line["text"]}')
    from .project_store import atomic_write
    payloads = ['\n'.join(lrc) + '\n', '\n\n'.join(srt) + '\n',
                json.dumps({**metadata, 'lines': lines}, ensure_ascii=False, indent=2) + '\n']
    for path, payload in zip(outputs, payloads):
        atomic_write(path, payload, encoding='utf-8')
    return outputs


def align_known_lyrics(audio: Path, text: str, output_base: Path, model_size: str = 'small',
                       language: str = 'vi', progress: Callable[[str], None] | None = None,
                       *, cancelled: Callable[[], bool] | None = None) -> tuple[list[Path], int]:
    """Align a known lyric transcript locally with stable-ts/OpenAI Whisper.

    Optional models are downloaded on first use. CPU is selected deliberately:
    cross-attention/DTW support on Apple MPS is not assumed. No ASR transcription
    or uniform interpolation is used as a fallback when alignment fails.
    """
    lines = _normalise_lines(text)
    audio = Path(audio)
    if not audio.is_file():
        raise FileNotFoundError('Không tìm thấy audio để căn lời.')
    if model_size not in MODELS:
        raise ValueError('Model căn lời không hợp lệ.')
    if not language or not isinstance(language, str):
        raise ValueError('Chọn ngôn ngữ của lời trước khi căn timing.')

    def report(message: str):
        if cancelled and cancelled():
            raise AlignmentCancelled('Đã huỷ căn lời; lyrics đang sửa được giữ nguyên.')
        if progress:
            progress(message)

    report('Đang kiểm tra bộ căn lời chuẩn…')
    try:
        stable = importlib.import_module('stable_whisper')
    except Exception as exc:
        raise AlignmentError('Bộ căn lời chuẩn chưa chạy được. Cài stable-ts/PyTorch bằng nút cài trong app.\n' + str(exc)) from exc
    from .lyrics import _decode_audio_ffmpeg
    report('Đang giải mã audio gốc 16 kHz; không dùng thời gian chia đều…')
    samples = _decode_audio_ffmpeg(audio, sampling_rate=16000, profile='raw')
    import numpy as np
    if samples.size < 1600 or not np.isfinite(samples).all() or float(np.max(np.abs(samples))) < 1e-6:
        raise AlignmentError('Audio quá ngắn, im lặng hoặc có dữ liệu không hợp lệ để căn lời.')
    duration = samples.size / 16000.0
    report(f'Đang nạp Whisper {model_size} cho forced alignment trên CPU; lần đầu có thể cần tải model…')
    model = stable.load_model(model_size, device='cpu')
    report('Đang căn lời chuẩn với audio. Cần nghe kiểm tra kết quả, nhất là bài có nhạc nền mạnh…')

    def callback(current, total):
        percent = max(0, min(100, round(float(current) / max(float(total), .001) * 100)))
        report(f'Đang căn timing lời chuẩn · {percent}%')

    result = model.align(samples, '\n'.join(lines), language=language, original_split=True,
                         verbose=None, regroup=False, remove_instant_words=False,
                         progress_callback=callback)
    report('Đang kiểm tra thứ tự, ranh giới và từng từ của kết quả…')
    measured = _read_words(result, duration)
    aligned = map_aligned_words(lines, measured)
    warnings = ['Timing là kết quả ước lượng từ model, cần nghe kiểm tra; chưa chứng minh độ chính xác trên lời hát của bạn.']
    low = sum(word.probability is not None and word.probability < .35 for word in measured)
    if low:
        warnings.append(f'{low} từ có xác suất token thấp (<0.35); đây không phải điểm số độ chính xác timing.')
    if any(word.end - word.start > 4 for word in measured):
        warnings.append('Có từ kéo dài trên 4 giây: có thể là ngân dài hoặc model bị lệch, cần nghe lại.')
    metadata = {'schema': 'hay-forced-alignment/v1', 'method': 'stable-ts/OpenAI Whisper known-text alignment',
                'backend_version': getattr(stable, '__version__', BACKEND_VERSION),
                'model': model_size, 'language': language, 'audio': str(audio.resolve()),
                'duration': duration, 'review_required': True, 'warnings': warnings}
    report('Đang lưu LRC/SRT và dữ liệu timing có cảnh báo kiểm tra…')
    outputs = _save_outputs(Path(output_base), aligned, metadata)
    report(f'Đã tạo {len(aligned)} câu căn lời; hãy nghe lại trước khi xuất.')
    return outputs, len(aligned)


def project_from_alignment(metadata_path: Path):
    """Load exact row ends/onsets from our JSON rather than reparsing lossy LRC.

    The app's word-onset model does not retain per-word ends/probabilities; they
    remain available in the JSON sidecar. Validation is repeated on import.
    """
    from .lyric_workspace import LyricsProject, LyricsRow
    data = json.loads(Path(metadata_path).read_text(encoding='utf-8'))
    if data.get('schema') != 'hay-forced-alignment/v1':
        raise ValueError('Dữ liệu căn lời không thuộc định dạng HAY hỗ trợ.')
    duration = float(data.get('duration', 0))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('Thời lượng trong dữ liệu căn lời không hợp lệ.')
    rows = []
    for line in data.get('lines', []):
        measured = _read_words({'segments': [{'words': line.get('words', [])}]}, duration)
        aligned = map_aligned_words([line['text']], measured)[0]
        # Stored boundaries must match the measured first/last word, not a
        # caller-provided broader (possibly malformed) time span.
        if abs(float(line['start']) - aligned['start']) > .002 or abs(float(line['end']) - aligned['end']) > .002:
            raise ValueError('Ranh giới dòng căn lời không khớp dữ liệu từng từ.')
        rows.append(LyricsRow(start=aligned['start'], end=aligned['end'], text=aligned['text'],
                              words=[(word['start'], word['word']) for word in aligned['words']]))
    project = LyricsProject(duration=duration, rows=rows)
    project.validate()
    return project
