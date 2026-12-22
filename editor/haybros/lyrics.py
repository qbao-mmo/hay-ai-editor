"""Timed lyrics utilities for HAYBros Auto Editor.

Supports LRC, enhanced LRC (word timestamps), SRT, ASS styling and optional
local AI transcription through faster-whisper. AI models are downloaded by
faster-whisper on first use and then cached locally.
"""
from __future__ import annotations

import re
import unicodedata
import os
import shutil
import subprocess
import importlib
import importlib.metadata
import inspect
import json
import math
from types import SimpleNamespace
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable, Iterable


@dataclass
class LyricLine:
    start: float
    end: float
    text: str
    words: list[tuple[float, str]] = field(default_factory=list)


STAMP = r'(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?'
LINE_STAMP = re.compile(r'\[' + STAMP + r'\]')
WORD_STAMP = re.compile(r'<' + STAMP + r'>')
SRT_STAMP = re.compile(r'(\d{1,2}):(\d{2}):(\d{2})[,\.](\d{1,3})')


def secs(m) -> float:
    frac = m.group(3) or '0'
    return int(m.group(1)) * 60 + int(m.group(2)) + int(frac.ljust(2, '0')[:2]) / 100


def hms_secs(m) -> float:
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4).ljust(3, '0')[:3]) / 1000


def parse_lrc(content: str, duration: float | None = None) -> list[LyricLine]:
    lines: list[LyricLine] = []
    for row in unicodedata.normalize('NFC', content).lstrip('\ufeff').splitlines():
        matches = list(LINE_STAMP.finditer(row))
        if not matches:
            continue
        part = row[matches[-1].end():]
        word_matches = list(WORD_STAMP.finditer(part))
        if word_matches:
            words = [
                (secs(m), part[m.end():(word_matches[i + 1].start() if i + 1 < len(word_matches) else len(part))])
                for i, m in enumerate(word_matches)
            ]
            text = ''.join(word for _, word in words).strip()
        else:
            words = []
            text = part.strip()
        if not text:
            continue
        for match in matches:
            lines.append(LyricLine(secs(match), 0, text, words.copy()))
    lines.sort(key=lambda line: line.start)
    for i, line in enumerate(lines):
        next_start = lines[i + 1].start if i + 1 < len(lines) else min(duration or line.start + 4, line.start + 6)
        line.end = max(line.start + .10, min(line.start + 8, next_start))
        if duration is not None:
            line.end = max(line.start + .10, min(duration, line.end))
    return lines


def parse_srt(content: str) -> list[LyricLine]:
    output: list[LyricLine] = []
    for block in re.split(r'\n\s*\n', unicodedata.normalize('NFC', content).lstrip('\ufeff').replace('\r\n', '\n')):
        rows = [row.strip() for row in block.splitlines() if row.strip()]
        stamp = next((i for i, row in enumerate(rows) if '-->' in row), -1)
        if stamp < 0:
            continue
        a, _, b = rows[stamp].partition('-->')
        m1 = SRT_STAMP.search(a)
        m2 = SRT_STAMP.search(b)
        if not (m1 and m2):
            continue
        start, end = hms_secs(m1), hms_secs(m2)
        if end > start:
            output.append(LyricLine(start, end, '\\N'.join(rows[stamp + 1:])))
    return sorted(output, key=lambda line: line.start)



def read_lyric_text(path: Path) -> str:
    """Read Vietnamese lyrics without dropping combining marks or BOMs."""
    data = Path(path).read_bytes()
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        text = data.decode('utf-16')
    else:
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            # Windows Vietnamese text files; never use errors=ignore.
            text = data.decode('cp1258')
    if '\x00' in text:
        raise ValueError('Lyrics chứa ký tự nhị phân. Hãy lưu văn bản UTF-8.')
    return unicodedata.normalize('NFC', text)


SECTION_LABEL = re.compile(r'^\[(?:(?:pre[- ]?)?chorus|verse|bridge|intro|outro|instrumental|hook|refrain|điệp khúc|phiên khúc|đoạn)(?:\s*\d+)?\]$', re.I)


def original_lyric_rows(text: str) -> list[str]:
    return [row.strip() for row in unicodedata.normalize('NFC', text).splitlines()
            if row.strip() and not row.lstrip().startswith('#') and not SECTION_LABEL.fullmatch(row.strip())]


def normalize_language(value: str | None) -> str | None:
    if value is None or not value.strip() or value.strip().lower() in ('auto', 'auto detect'):
        return None
    value = value.strip().lower().replace('_', '-')
    value = {'vietnamese':'vi', 'tiếng việt':'vi', 'english':'en'}.get(value, value)
    return value.split('-')[0]


def segment_words(segment) -> list[tuple[float, str]]:
    """Restore spaces from segment text while retaining measured ASR groups.

    Whisper can return Vietnamese syllables without leading spaces, or a single
    group containing multiple syllables. Do not concatenate those syllables or
    invent an onset inside a measured group.
    """
    start = float(getattr(segment, 'start', 0.) or 0.)
    text = unicodedata.normalize('NFC', str(getattr(segment, 'text', '') or '')).strip()
    raw = [(float(getattr(w, 'start', start) if getattr(w, 'start', None) is not None else start),
            unicodedata.normalize('NFC', str(getattr(w, 'word', '') or '')))
           for w in (getattr(segment, 'words', None) or []) if str(getattr(w, 'word', '') or '').strip()]
    compact = lambda v: ''.join(c for c in v if not c.isspace())
    if not raw:
        return []
    if ''.join(compact(w) for _, w in raw) != compact(text):
        # Some backends leave punctuation in segment.text but not in each word.
        # Restore only where the exact Unicode letter sequence agrees.
        lexical=lambda value: ''.join(c for c in value if c.isalnum())
        lexical_raw=[(time,word) for time,word in raw if lexical(word)]
        if ''.join(lexical(word) for _,word in lexical_raw)==lexical(text):
            positions=[i for i,c in enumerate(text) if c.isalnum()]
            cursor=0;result=[];previous_end=0
            for index,(time,word) in enumerate(lexical_raw):
                count=len(lexical(word));end=positions[cursor+count-1]+1
                if index==len(lexical_raw)-1:end=len(text)
                result.append((time,text[previous_end:end]));previous_end=end;cursor+=count
            return result
        return raw
    positions = [i for i, c in enumerate(text) if not c.isspace()]
    cursor = 0
    result = []
    for index, (time, word) in enumerate(raw):
        length = len(compact(word))
        begin = positions[cursor]
        end = positions[cursor + length - 1] + 1
        prefix = text[positions[cursor-1]+1:begin] if cursor else ''
        result.append((time, prefix + text[begin:end]))
        cursor += length
    return result


def parse_lyrics(path: Path, duration: float | None = None) -> list[LyricLine]:
    text = read_lyric_text(path)
    if path.suffix.lower() == '.lrc':
        rows = parse_lrc(text, duration)
    elif path.suffix.lower() == '.srt':
        rows = parse_srt(text)
    else:
        raise ValueError('Lyrics phải là .lrc hoặc .srt, không dùng .txt trực tiếp khi render')
    if not rows:
        raise ValueError(f'Không có mốc thời gian lyrics hợp lệ: {path.name}')
    return rows


def find_lyrics(track: Path, lyrics_dir: Path | None = None) -> Path | None:
    for root in [lyrics_dir, track.parent]:
        if root is None:
            continue
        for ext in ('.lrc', '.srt'):
            candidate = root / (track.stem + ext)
            if candidate.is_file():
                return candidate
    return None


def ass_escape(value: str) -> str:
    value = value.replace('\\N', '\n')
    value = value.replace('\\', '\\\\').replace('{', '\\{').replace('}', '\\}')
    return value.replace('\n', '\\N')


def ass_time(t: float) -> str:
    t = max(0, t)
    cents = round(t * 100)
    return f'{cents // 360000}:{cents // 6000 % 60:02}:{cents // 100 % 60:02}.{cents % 100:02}'


LYRIC_STYLES = {
    'Classic White': dict(primary='&H00FFFFFF', secondary='&H00C5C5C5', outline='&HCC080808', back='&H99080808', bold=-1, italic=0, border=1, width=3, shadow=1),
    'Minimal': dict(primary='&H00FFFFFF', secondary='&H00E5E5E5', outline='&H88000000', back='&H00000000', bold=0, italic=0, border=1, width=1, shadow=0),
    'Bold Outline': dict(primary='&H00FFFFFF', secondary='&H00BFBFBF', outline='&HFF000000', back='&H99000000', bold=-1, italic=0, border=1, width=5, shadow=1),
    'Royal Gold': dict(primary='&H0000D7FF', secondary='&H005AC8FA', outline='&HDD140B05', back='&H99140B05', bold=-1, italic=0, border=1, width=4, shadow=2),
    'Neon Cyan': dict(primary='&H00FFF000', secondary='&H00FFB000', outline='&HFF4C103E', back='&HAA100819', bold=-1, italic=0, border=1, width=4, shadow=2),
    'Subtitle Box': dict(primary='&H00FFFFFF', secondary='&H00D6D6D6', outline='&HAA000000', back='&HAA000000', bold=-1, italic=0, border=3, width=1, shadow=0),
}


def ass_script(lines: list[LyricLine], x=.5, y=.69, font_size=54, gold=False,
               play_res: tuple[int, int] = (1920, 1080), font_name: str = 'Arial',
               style_name: str = 'Classic White') -> str:
    if gold and style_name == 'Classic White':
        style_name = 'Royal Gold'
    style = LYRIC_STYLES.get(style_name, LYRIC_STYLES['Classic White'])
    play_w, play_h = play_res
    safe_font = (font_name or 'Arial').replace(',', ' ').strip()
    header = f'''[Script Info]\nTitle: HAYBros Synced Lyrics\nScriptType: v4.00+\nPlayResX: {play_w}\nPlayResY: {play_h}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Lyrics,{safe_font},{int(font_size)},{style['primary']},{style['secondary']},{style['outline']},{style['back']},{style['bold']},{style['italic']},0,0,100,100,0,0,{style['border']},{style['width']},{style['shadow']},5,40,40,0,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'''
    pos = rf'{{\an5\pos({int(x * play_w)},{int(y * play_h)})}}'
    for line in lines:
        if line.end <= line.start:
            continue
        if line.words:
            pieces = []
            for i, (stamp, word) in enumerate(line.words):
                end = line.words[i + 1][0] if i + 1 < len(line.words) else line.end
                dur = max(1, round((end - stamp) * 100))
                pieces.append(r'{\k' + str(dur) + '}' + ass_escape(word))
            content = ''.join(pieces)
        else:
            content = ass_escape(line.text)
        header += f'Dialogue: 0,{ass_time(line.start)},{ass_time(line.end)},Lyrics,,0,0,0,,{pos}{content}\n'
    return header


def write_ass(path: Path, lyrics: list[LyricLine], x=.5, y=.69, size=54, gold=False,
              play_res: tuple[int, int] = (1920, 1080), font_name: str = 'Arial',
              style_name: str = 'Classic White'):
    path.write_text(
        ass_script(lyrics, x, y, size, gold, play_res=play_res, font_name=font_name, style_name=style_name),
        encoding='utf-8-sig',
    )


def current_line(lines: list[LyricLine], at: float) -> str:
    for line in lines:
        if line.start <= at < line.end:
            return line.text.replace('\\N', '\n')
    return ''


def _normalise_word(w: str) -> str:
    s = unicodedata.normalize('NFKD', w.lower()).replace('đ', 'd')
    return ''.join(ch for ch in s if (ch.isalnum() and not unicodedata.combining(ch)))


def align_original_lyrics_lines(original: str, observed: list[tuple[float, str]],
                                 total_duration: float | None = None) -> tuple[list[LyricLine], float]:
    """Align exact user-supplied lyrics to AI-observed word timestamps.

    This keeps the *text* from the original lyrics and uses Whisper only as a timing
    guide. It is therefore the recommended path for remix/music where ASR spelling
    can be unreliable.
    """
    raw_rows = original_lyric_rows(original)
    rows: list[str] = []
    offsets: list[tuple[int, int]] = []
    target: list[str] = []
    for row in raw_rows:
        row = re.sub(r'^\[\d{1,3}:\d{2}(?:[\.:]\d{1,3})?\]', '', row).strip()
        if not row:
            continue
        words = re.findall(r'\S+\s*', row)
        if not words:
            continue
        rows.append(row)
        offsets.append((len(target), len(target) + len(words)))
        target.extend(words)
    if not target:
        raise ValueError('File lời gốc đang trống.')
    if not observed:
        raise ValueError('AI chưa nhận ra từ nào để căn nhạc.')

    targets = [_normalise_word(w) for w in target]
    # ASR groups such as 'bình yên' share one measured onset; do not reject
    # Vietnamese just because the backend groups syllables differently.
    observed = [(t, token) for t, word in observed for token in word.split()]
    recognized = [_normalise_word(w) for _, w in observed]
    matches = SequenceMatcher(None, targets, recognized, autojunk=False).get_matching_blocks()
    known: dict[int, float] = {}
    for match in matches:
        for j in range(match.size):
            known[match.a + j] = float(observed[match.b + j][0])
    confidence = len(known) / max(1, len(targets))
    if confidence < .16:
        raise ValueError(f'Khớp lời gốc quá thấp ({confidence:.0%}). Hãy thử model large-v3, chọn đúng ngôn ngữ hoặc kiểm tra lời gốc.')

    points = sorted(known.items())
    times: list[float] = []
    default_gap = .32
    for i in range(len(target)):
        if i in known:
            t = known[i]
        else:
            left = max((q for q in points if q[0] < i), default=None)
            right = next((q for q in points if q[0] > i), None)
            if left and right:
                span = (i - left[0]) / max(1, right[0] - left[0])
                t = left[1] + span * (right[1] - left[1])
            elif left:
                t = left[1] + default_gap * (i - left[0])
            elif right:
                t = max(0., right[1] - default_gap * (right[0] - i))
            else:
                t = 0.
        times.append(float(t))
    for i in range(1, len(times)):
        times[i] = max(times[i], times[i - 1])

    aligned: list[LyricLine] = []
    for row_index, (a, b) in enumerate(offsets):
        start = times[a]
        next_start = times[offsets[row_index + 1][0]] if row_index + 1 < len(offsets) else None
        if next_start is not None:
            end = max(start + .35, next_start - .04)
        else:
            end = max(start + 1.0, times[b - 1] + .7)
            if total_duration is not None:
                end = min(end, total_duration)
        words = [(times[i], target[i]) for i in range(a, b)]
        aligned.append(LyricLine(start=start, end=end, text=rows[row_index], words=words))
    return aligned, confidence


def align_original_lyrics(original: str, observed: list[tuple[float, str]],
                          total_duration: float | None = None) -> tuple[str, float]:
    lines, confidence = align_original_lyrics_lines(original, observed, total_duration)
    result=[]
    for line in lines:
        content=''.join(_lrc_tag(t, True)+w for t,w in line.words)
        result.append(_lrc_tag(line.start)+content)
    return '\n'.join(result)+'\n', confidence

def _lrc_tag(t: float, angle: bool = False) -> str:
    value = f'{int(max(0, t) // 60):02}:{max(0, t) % 60:05.2f}'
    return f'<{value}>' if angle else f'[{value}]'


def _srt_tag(t: float) -> str:
    ms = max(0, int(round(t * 1000)))
    return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}'




def _fold_for_filter(text: str) -> str:
    value = unicodedata.normalize('NFKD', (text or '').lower()).replace('đ', 'd')
    value = ''.join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r'[^a-z0-9\s]+', ' ', value)
    return re.sub(r'\s+', ' ', value).strip()


def is_probable_asr_artifact(text: str) -> bool:
    """Detect common Whisper hallucinations/promotional phrases in sung audio.

    This filter is intentionally conservative and can be disabled in the UI.
    It targets phrases that frequently appear during instrumental/no-vocal regions
    and are very unlikely to be part of normal song lyrics.
    """
    t = _fold_for_filter(text)
    if not t:
        return False
    if 'subscribe' in t and ('kenh' in t or 'channel' in t or 'video' in t):
        return True
    if ('dang ky kenh' in t or 'dang ki kenh' in t) and ('video' in t or 'theo doi' in t or 'bo lo' in t):
        return True
    if 'like and subscribe' in t or 'please subscribe' in t:
        return True
    if 'thanks for watching' in t or 'thank you for watching' in t:
        return True
    if 'cam on' in t and ('da xem' in t or 'theo doi' in t) and ('video' in t or 'kenh' in t):
        return True
    if 'khong bo lo' in t and 'video' in t:
        return True
    if ('subtitle' in t or 'subtitles' in t or 'phu de' in t) and ('by' in t or 'boi' in t):
        return True
    return False

def segments_to_text_files(segments: Iterable, lrc_path: Path | None = None, srt_path: Path | None = None,
                           original: str | None = None, total_duration: float | None = None,
                           filter_promos: bool = False) -> tuple[list[Path], int, float | None]:
    """Convert faster-whisper-like segments to LRC/SRT.

    When ``original`` is supplied, the exact original words are preserved and AI is
    used only to estimate timing. This produces much cleaner lyrics for songs/remixes.
    """
    segs=list(segments)
    if filter_promos:
        segs=[seg for seg in segs if not is_probable_asr_artifact(str(getattr(seg, 'text', '') or ''))]
    observed: list[tuple[float, str]] = []
    for seg in segs:
        start = float(getattr(seg, 'start', 0.0) or 0.0)
        observed.extend(segment_words(seg))

    confidence = None
    if original is not None:
        aligned, confidence = align_original_lyrics_lines(original, observed, total_duration)
        rows_lrc=[]; rows_srt=[]
        for i,line in enumerate(aligned,1):
            content=''.join(_lrc_tag(t, True)+w for t,w in line.words)
            rows_lrc.append(_lrc_tag(line.start)+content)
            rows_srt.append(f'{i}\n{_srt_tag(line.start)} --> {_srt_tag(max(line.end,line.start+.10))}\n{line.text}\n')
        count=len(aligned)
    else:
        rows_lrc=[]; rows_srt=[]; count=0
        for seg in segs:
            text = unicodedata.normalize('NFC', str(getattr(seg, 'text', '') or '')).strip()
            start = float(getattr(seg, 'start', 0.0) or 0.0)
            end = float(getattr(seg, 'end', start + 2.0) or (start + 2.0))
            ws = segment_words(seg)
            if ws:
                # Whisper's 30-second segments can contain many Vietnamese
                # syllables. Split at measured group onsets, not equal durations.
                groups=[];buffer=[]
                for i,(time,word) in enumerate(ws):
                    buffer.append((time,word))
                    last=i+1==len(ws)
                    next_time=ws[i+1][0] if not last else end
                    count_words=sum(len(w.split()) for _,w in buffer)
                    boundary=count_words>=8 or (count_words>=3 and word.rstrip().endswith(('.', '!', '?')))
                    if last or (boundary and next_time>buffer[0][0]+.08):
                        groups.append(buffer);buffer=[]
                for i,group in enumerate(groups):
                    a=min(start,group[0][0]) if i==0 else group[0][0]
                    b=groups[i+1][0][0] if i+1<len(groups) else max(end,group[-1][0]+.01)
                    content=''.join(_lrc_tag(time, True)+word for time,word in group)
                    line_text=''.join(word for _,word in group).strip()
                    rows_lrc.append(_lrc_tag(a)+content)
                    rows_srt.append(f'{count+1}\n{_srt_tag(a)} --> {_srt_tag(max(b,a+.10))}\n{line_text}\n')
                    count+=1
                continue
            else:
                content = text
            if content.strip():
                rows_lrc.append(_lrc_tag(start) + content)
                rows_srt.append(f'{count + 1}\n{_srt_tag(start)} --> {_srt_tag(max(end, start + .10))}\n{text or content}\n')
                count += 1
    if count == 0:
        raise RuntimeError('Không nhận diện được lời hát. Có thể file chỉ chứa nhạc nền hoặc vocals khó nhận diện.')
    payloads=[]
    if lrc_path is not None:payloads.append((Path(lrc_path),'\n'.join(rows_lrc)+'\n'))
    if srt_path is not None:payloads.append((Path(srt_path),'\n'.join(rows_srt).rstrip()+'\n'))
    from .lyric_exports import write_lyric_files
    outputs=write_lyric_files(payloads)
    return outputs, count, confidence

def _ai_ffmpeg_path() -> str:
    """Return the bundled FFmpeg used by HAYBros.

    AI Lyrics intentionally decodes audio with FFmpeg and passes a NumPy array
    into faster-whisper. This avoids the PyAV 19 `metadata_errors` API break.
    """
    override = os.environ.get("HAYBROS_FFMPEG")
    if override:
        return override
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        path = shutil.which("ffmpeg")
        if path:
            return path
        raise RuntimeError("Không tìm thấy FFmpeg để giải mã audio cho AI Lyrics.")


def _decode_audio_ffmpeg(audio: Path, sampling_rate: int = 16000, profile: str = 'music'):
    """Decode audio to mono float32, optionally emphasizing the vocal range.

    The ``music`` profile is intentionally conservative: it removes sub-bass and
    very high frequencies and applies gentle dynamic normalization. If a bundled
    FFmpeg lacks the filter, decoding automatically falls back to the untouched mix.
    """
    import numpy as np
    ff = _ai_ffmpeg_path()
    base = [ff, '-hide_banner', '-loglevel', 'error', '-nostdin', '-i', str(audio), '-vn', '-ac', '1', '-ar', str(int(sampling_rate))]
    filters = None
    if profile == 'music':
        filters = 'highpass=f=85,lowpass=f=10500,dynaudnorm=f=150:g=7:p=0.92'
    elif profile == 'speech':
        filters = 'highpass=f=70,lowpass=f=12000,dynaudnorm=f=200:g=5:p=0.95'
    def run(use_filter: bool):
        cmd = list(base)
        if use_filter and filters:
            cmd += ['-af', filters]
        cmd += ['-f', 'f32le', '-acodec', 'pcm_f32le', 'pipe:1']
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    r=run(True)
    if r.returncode != 0 and filters:
        r=run(False)
    if r.returncode != 0:
        err = r.stderr.decode('utf-8', 'replace')[-1800:]
        raise RuntimeError('FFmpeg không đọc được audio cho AI Lyrics.\n' + err)
    if not r.stdout:
        raise RuntimeError('FFmpeg không trả về dữ liệu audio. Hãy kiểm tra file nguồn.')
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def _filename_language_hint(path: Path) -> str | None:
    # Vietnamese-specific diacritics are a strong hint and avoid bad auto-detection on sung vocals.
    name=path.stem.lower()
    if re.search(r'[ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]', name):
        return 'vi'
    return None


def _safe_transcribe(model, audio_samples, **kwargs):
    """Pass only parameters supported by the installed faster-whisper version."""
    try:
        params=inspect.signature(model.transcribe).parameters
        accepts_any=any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        if not accepts_any:
            kwargs={k:v for k,v in kwargs.items() if k in params}
    except Exception:
        pass
    return model.transcribe(audio_samples, **kwargs)

def ai_runtime_status() -> tuple[bool, str]:
    try:
        importlib.invalidate_caches()
        import faster_whisper  # noqa: F401
        try:
            fw = importlib.metadata.version('faster-whisper')
        except Exception:
            fw = 'installed'
        try:
            avv = importlib.metadata.version('av')
        except Exception:
            avv = 'n/a'
        _ai_ffmpeg_path()
        return True, f'faster-whisper {fw} sẵn sàng · FFmpeg decoder · PyAV {avv} được bỏ qua'
    except Exception as exc:
        return False, f'chưa cài / lỗi AI Lyrics: {exc}'


def _best_device() -> tuple[str, str]:
    """CTranslate2 (used by faster-whisper) supports CPU and CUDA; no Metal/MPS backend."""
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return 'cuda', 'float16'
    except Exception:
        pass
    return 'cpu', 'int8'


def transcript_to_files(audio: Path, output_base: Path, model_size: str = 'medium', language: str | None = None,
                        original: str | None = None, task: str = 'transcribe', formats: tuple[str, ...] = ('lrc', 'srt'),
                        progress: Callable[[str], None] | None = None, profile: str = 'music',
                        initial_prompt: str | None = None, filter_promos: bool = True, initial_word_timestamps: bool = True) -> tuple[list[Path], int, float | None, str | None]:
    """Create timeline-based LRC/SRT with faster-whisper.

    Accuracy strategy for music/remixes:
    * FFmpeg vocal-range enhancement before ASR.
    * One explicit language setting shared by interactive and automatic rendering.
    * Stronger beam search with word timestamps.
    * Optional exact-lyrics alignment: AI supplies time, source TXT supplies words.
    """
    from .vocal_bridge import ENGINE_LABELS, is_experiment
    guided = bool(original and model_size in ENGINE_LABELS)
    if is_experiment(model_size) and ((original and not guided) or task != "transcribe" or not os.environ.get("HAY_VOCALS")):
        raise ValueError("Mô hình thử nghiệm dùng để nhận diện trong HAY Editor Vocals. Chọn medium để căn lời đã có hoặc dịch.")
    if os.environ.get("HAY_VOCALS") and (not original or guided) and task=="transcribe" and (model_size in ("small","medium","large-v3") or is_experiment(model_size)):
        from .vocal_bridge import run
        return run(audio,output_base,model_size,normalize_language(language),formats,progress,original=original)
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError('AI Lyrics chưa được cài. Bấm “Cài / sửa AI Lyrics” trong app rồi thử lại.') from exc
    language=normalize_language(language)
    if model_size.endswith('.en') and language not in (None, 'en'):
        raise ValueError('Model .en chỉ nhận tiếng Anh. Chọn small / medium / large-v3 cho tiếng Việt.')
    if task not in {'transcribe', 'translate'}:
        raise ValueError('AI lyrics task phải là transcribe hoặc translate')
    fmt = tuple(x.lower() for x in formats)
    if not fmt or any(x not in {'lrc', 'srt'} for x in fmt):
        raise ValueError('Output AI lyrics chỉ hỗ trợ LRC / SRT')
    device, compute = _best_device()
    audio=Path(audio)
    forced_language=normalize_language(language)
    if model_size.endswith('.en') and forced_language not in (None, 'en'):
        raise ValueError('Model .en chỉ nhận tiếng Anh. Chọn small / medium / large-v3 cho tiếng Việt.')
    if model_size.endswith('.en'):forced_language='en'
    if progress:
        lang_note=forced_language or 'auto'
        progress(f'Đang load Whisper {model_size} · {device}/{compute} · language={lang_note}')
    model = WhisperModel(model_size, device=device, compute_type=compute)
    if progress:
        progress('Đang tối ưu dải vocal và giải mã audio bằng FFmpeg…' if profile=='music' else 'Đang giải mã audio bằng FFmpeg…')
    sampling_rate = int(getattr(getattr(model, 'feature_extractor', None), 'sampling_rate', 16000) or 16000)
    audio_samples = _decode_audio_ffmpeg(audio, sampling_rate=sampling_rate, profile=profile)
    if progress:
        progress('Đang nghe vocal và tạo timeline…')
    # Filenames are not sung words and may be English even for a Vietnamese song.
    # Never bias Vietnamese recognition with the old English filename prompt.
    prompt=unicodedata.normalize('NFC', (initial_prompt or '').strip()) or None
    if prompt is None and original:
        prompt=' '.join(original_lyric_rows(original))[:600]
    duration=len(audio_samples)/float(sampling_rate)
    notes=[]
    params=dict(language=forced_language or None,task=task,vad_filter=False,
        beam_size=10,patience=1.2,temperature=0.0,condition_on_previous_text=False,initial_prompt=prompt)
    def recognize(word_timestamps):
        iterator,metadata=_safe_transcribe(model,audio_samples,word_timestamps=word_timestamps,**params)
        rows=[]
        for segment in iterator:
            rows.append(segment)
            if progress:
                end=float(getattr(segment,'end',0.) or 0.)
                progress(f'Đang nhận diện {min(100,max(0,round(end/duration*100)))}% · {end:.1f}/{duration:.1f} giây')
        return rows,metadata
    try:
        segments,info=recognize(initial_word_timestamps)
    except (IndexError,AssertionError,ZeroDivisionError,RuntimeError,ValueError) as exc:
        message=str(exc).lower()
        timing_failure=isinstance(exc,(IndexError,AssertionError,ZeroDivisionError)) or any(key in message for key in ('alignment','timestamp','word timing','tensor shape','dimension mismatch','empty sequence'))
        if not timing_failure or not initial_word_timestamps:raise
        notes.append('Bộ căn từng từ lỗi; kết quả dùng timestamp từng câu của ASR, không chia đều timing từng từ.')
        if progress:progress('Không căn được từng từ; đang thử nhận diện theo câu để vẫn xuất LRC/SRT…')
        segments,info=recognize(False)
    checked=[]
    for seg in segments:
        a=float(getattr(seg,'start',0.) or 0.);b=float(getattr(seg,'end',0.) or 0.)
        text=unicodedata.normalize('NFC',str(getattr(seg,'text','') or '')).strip()
        if not (text and math.isfinite(a) and math.isfinite(b) and 0<=a<b and a<duration):
            notes.append('Bỏ một đoạn ASR không có lời/timestamp hợp lệ.');continue
        b=min(b,duration)
        words=getattr(seg,'words',None) or []
        times=[float(getattr(word,'start',a) if getattr(word,'start',None) is not None else a) for word in words]
        invalid=any(not math.isfinite(time) or time<a-.3 or time>=b for time in times) or times!=sorted(times)
        if invalid:
            notes.append('Một câu chỉ có timing theo câu vì timestamp từng từ không hợp lệ.')
            seg=SimpleNamespace(start=a,end=b,text=text,words=[])
        else:
            seg=SimpleNamespace(start=a,end=b,text=text,words=words)
        checked.append(seg)
    segments=checked
    before_filter=len(segments)
    if filter_promos:
        segments=[seg for seg in segments if not is_probable_asr_artifact(str(getattr(seg, 'text', '') or ''))]
        removed=before_filter-len(segments)
        if removed and progress:
            progress(f'Đã lọc {removed} câu promo/hallucination thường gặp của ASR')
    output_base=Path(output_base)
    if before_filter and not segments:
        raise RuntimeError(f'ASR nhận được {before_filter} đoạn nhưng toàn bộ bị bộ lọc câu quảng cáo loại. Không xuất lời rác. Thử model large-v3, hoặc tắt lọc để xem bản ASR tạm.')
    lrc = Path(str(output_base)+'.lrc') if 'lrc' in fmt else None
    srt = Path(str(output_base)+'.srt') if 'srt' in fmt else None
    duration=len(audio_samples)/float(sampling_rate) if sampling_rate else None
    original_preserved=bool(original)
    try:
        outputs,count,confidence=segments_to_text_files(segments,lrc,srt,original=original,total_duration=duration,filter_promos=False)
    except ValueError as exc:
        if not original:raise
        # Supplied wording is never overwritten or quietly passed off as aligned.
        original_preserved=False
        notes.append('Không khớp được lời chuẩn: '+str(exc)+'. Đã xuất bản ASR tạm để kiểm tra; lời chuẩn vẫn giữ trong dự án.')
        outputs,count,confidence=segments_to_text_files(segments,lrc,srt,original=None,total_duration=duration,filter_promos=False)
    info_path=Path(str(output_base)+'.lyrics-info.json')
    from .project_store import atomic_write
    report=dict(audio=str(audio),language=getattr(info,'language',None) or forced_language,
        model=str(model_size),original_supplied=bool(original),original_preserved=original_preserved,
        word_timestamps=any(bool(getattr(seg,'words',None)) for seg in segments),
        warnings=list(dict.fromkeys(notes)),outputs=[str(path) for path in outputs],count=count)
    try:atomic_write(info_path,json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    except OSError as exc:
        if progress:progress('Đã ghi lyrics, nhưng không ghi được báo cáo: '+str(exc))
    if progress:
        for note in dict.fromkeys(notes):progress(note)
        progress('Đã ghi: '+' · '.join(str(path) for path in outputs))
    detected = getattr(info, 'language', None)
    probability = getattr(info, 'language_probability', None)
    if progress:
        suffix=f' ({probability:.0%})' if isinstance(probability,(int,float)) else ''
        progress(f'Hoàn tất {count} đoạn · ngôn ngữ: {detected or forced_language or "auto"}{suffix}')
    return outputs, count, confidence, detected

def transcript_to_lrc(audio: Path, output: Path, model_size='small', language=None,
                      original: str | None = None, task: str = 'transcribe') -> tuple[Path, int, float | None]:
    """Backward-compatible wrapper used by older HAYBros projects."""
    outputs, count, confidence, _ = transcript_to_files(
        audio, output.with_suffix(''), model_size=model_size, language=language,
        original=original, task=task, formats=('lrc',),
    )
    return outputs[0], count, confidence
