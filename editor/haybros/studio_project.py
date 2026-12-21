"""Native HAY project files: lossless timeline/style data and explicit asset paths.

Media remains on disk. Assets inside the project's folder are stored relative to
that folder, so a project folder can be moved as a unit. Other assets keep their
absolute locations. Loading never searches for similarly named replacement files.
"""
from __future__ import annotations

from dataclasses import asdict, fields
from pathlib import Path
import json
import math
from typing import Any

from .cinematic_lyrics import LyricPalette, validate_palette
from .lyric_workspace import LyricsProject, LyricsRow, LyricVisual
from .project_store import atomic_write

FORMAT = 'hay-studio-project'
VERSION = 4
MAX_PROJECT_BYTES = 10 * 1024 * 1024
MAX_ROWS = 50_000
MAX_WORDS = 250_000
ASPECT_RATIOS = {'16:9', '9:16', '1:1'}
PLACEMENTS = {'left', 'right'}
FRAME_RATES = {24, 30, 60}


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f'{name}: cần một số hữu hạn.')
    return value


def _integer(value: Any, name: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f'{name}: số nguyên không hợp lệ.')
    return value


def _text(value: Any, name: str, *, limit: int = 100_000) -> str:
    if not isinstance(value, str) or len(value) > limit or '\x00' in value:
        raise ValueError(f'{name}: chuỗi không hợp lệ hoặc quá dài.')
    return value


def _path_ref(value: Any, parent: Path, name: str, *, required: bool = False) -> Path | None:
    if value is None:
        if required:
            raise ValueError(f'{name}: thiếu đường dẫn.')
        return None
    value = _text(value, name, limit=4096)
    if not value.strip() or '://' in value:
        raise ValueError(f'{name}: cần đường dẫn file trên máy.')
    try:
        path = Path(value).expanduser()
        return (path if path.is_absolute() else parent/path).resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f'{name}: đường dẫn không hợp lệ.') from exc


def _encode_path(value: Path | str | None, parent: Path, name: str, *, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise ValueError(f'{name}: thiếu đường dẫn.')
        return None
    path = _path_ref(str(Path(value).expanduser().absolute()), parent, name, required=required)
    try:
        return path.relative_to(parent).as_posix()
    except ValueError:
        return str(path)


def _visual_from_json(raw: Any, parent: Path, missing: list[str]) -> LyricVisual:
    if not isinstance(raw, dict):
        raise ValueError('Thiết lập chữ của câu không hợp lệ.')
    defaults = asdict(LyricVisual())
    if set(raw) - set(defaults):
        raise ValueError('Thiết lập chữ chứa trường chưa được phiên bản app này hỗ trợ.')
    values = {}
    for key, value in raw.items():
        default = defaults[key]
        if isinstance(default, str):
            values[key] = _text(value, f'visual.{key}', limit=4096)
        elif isinstance(default, int):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f'visual.{key}: cần số nguyên.')
            values[key] = value
        elif isinstance(default, float):
            values[key] = _number(value, f'visual.{key}')
        else:
            raise ValueError(f'visual.{key}: trường không được hỗ trợ.')
    font_path = values.get('font_path', '')
    if font_path:
        resolved = _path_ref(font_path, parent, 'font')
        values['font_path'] = str(resolved)
        if not resolved.is_file():
            missing.append(f'font: {resolved}')
    return LyricVisual(**values)


def _document_from_json(raw: Any, parent: Path, missing: list[str]) -> LyricsProject | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {'duration', 'rows', 'excluded_count'}:
        raise ValueError('Dữ liệu timeline không hợp lệ.')
    duration = _number(raw.get('duration'), 'Thời lượng')
    if not 0 < duration <= 7*24*60*60:
        raise ValueError('Thời lượng project không hợp lệ.')
    excluded = _integer(raw.get('excluded_count', 0), 'Số câu bị loại')
    rows_raw = raw.get('rows')
    if not isinstance(rows_raw, list) or not rows_raw or len(rows_raw) > MAX_ROWS:
        raise ValueError('Số câu trong project không hợp lệ.')
    known = {field.name for field in fields(LyricsRow)}
    rows = []
    word_count = 0
    for index, item in enumerate(rows_raw, 1):
        if not isinstance(item, dict) or set(item) - known:
            raise ValueError(f'Câu {index}: chứa trường không được hỗ trợ.')
        start = _number(item.get('start'), f'Câu {index}, bắt đầu')
        end = _number(item.get('end'), f'Câu {index}, kết thúc')
        text = _text(item.get('text'), f'Câu {index}, lời')
        raw_words = item.get('words', [])
        if not isinstance(raw_words, list):
            raise ValueError(f'Câu {index}: timestamp từng từ không hợp lệ.')
        word_count += len(raw_words)
        if word_count > MAX_WORDS:
            raise ValueError('Project có quá nhiều timestamp từng từ.')
        words = []
        for word in raw_words:
            if not isinstance(word, (list, tuple)) or len(word) != 2:
                raise ValueError(f'Câu {index}: mỗi từ cần timestamp và nội dung.')
            time = _number(word[0], f'Câu {index}, thời gian từ')
            value = _text(word[1], f'Câu {index}, từ', limit=10_000)
            if not value.strip():
                raise ValueError(f'Câu {index}: từ không được rỗng.')
            words.append((time, value))
        visual = _visual_from_json(item.get('visual', {}), parent, missing)
        values = {'start': start, 'end': end, 'text': text, 'words': words, 'visual': visual}
        if 'timing_source' in item:
            values['timing_source'] = _text(item['timing_source'], f'Câu {index}, nguồn timing', limit=32)
        rows.append(LyricsRow(**values))
    doc = LyricsProject(duration, rows, excluded_count=excluded)
    doc.validate()
    return doc


def _reject_nonfinite(value: str) -> None:
    raise ValueError(f'Project có giá trị số không hợp lệ: {value}.')


def save_studio_project(path: Path, *, audio: Path, visual: Path | None,
                        lyrics_file: Path | None, doc: LyricsProject | None,
                        palette: LyricPalette, aspect_ratio: str,
                        placement: str, fps: int = 30, render_style: str='cinematic',
                        export_options: dict|None=None, asr_language: str|None='vi',
                        asr_model: str='medium',resolution: str='1080p',output_folder: Path|None=None,footage=None) -> Path:
    """Atomically save the exact document without changing imported lyrics/media.

    A project with no generated/imported lyrics can pass ``doc=None``. The file
    stores media references, not a copy of the media itself.
    """
    path = Path(path).expanduser().resolve()
    parent = path.parent
    if aspect_ratio not in ASPECT_RATIOS or placement not in PLACEMENTS:
        raise ValueError('Tỷ lệ video hoặc vị trí chữ không hợp lệ.')
    if isinstance(fps, bool) or not isinstance(fps, int) or fps not in FRAME_RATES:
        raise ValueError('FPS chỉ hỗ trợ 24, 30 hoặc 60.')
    validate_palette(palette)
    document = asdict(doc) if doc is not None else None
    if document:
        # Font files participate in the same relative-path policy as media.
        for row in document['rows']:
            style = row['visual']
            if style.get('font_path'):
                style['font_path'] = _encode_path(style['font_path'], parent, 'font')
    raw = {
        'format': FORMAT,
        'version': VERSION,
        'audio': _encode_path(audio, parent, 'audio'),
        'visual': _encode_path(visual, parent, 'visual'),
        'lyrics_source': _encode_path(lyrics_file, parent, 'lyrics'),
        'document': document,
        'palette': asdict(palette),
        'aspect_ratio': aspect_ratio,
        'placement': placement,
        'fps': fps,
        'render_style': render_style,
        'export_options': export_options or {},
        'asr_language': asr_language,
        'asr_model': asr_model,
        'resolution':resolution,
        'output_folder':_encode_path(output_folder,parent,'output_folder'),
        'footage':footage.to_dict() if footage else None,
    }
    if raw['footage']:
        for asset in raw['footage']['assets']:asset['path']=_encode_path(asset['path'],parent,'footage')
    # Validate with the same strict decoder used by Open before replacing a file.
    _decode(raw, parent)
    try:
        text = json.dumps(raw, ensure_ascii=False, indent=2, allow_nan=False)+'\n'
    except (TypeError, ValueError) as exc:
        raise ValueError('Không thể lưu dữ liệu project không hợp lệ.') from exc
    if len(text.encode('utf-8')) > MAX_PROJECT_BYTES:
        raise ValueError('Project quá lớn (giới hạn 10 MB).')
    return atomic_write(path, text)


def _decode(raw: Any, parent: Path) -> dict:
    if not isinstance(raw, dict) or raw.get('format') != FORMAT:
        raise ValueError('Đây không phải file project HAY Studio.')
    version = raw.get('version')
    if isinstance(version, bool) or not isinstance(version, int) or version not in (1,2,3,VERSION):
        raise ValueError('Phiên bản file project chưa được hỗ trợ.')
    allowed = {'format', 'version', 'audio', 'visual', 'lyrics_source', 'document',
               'palette', 'aspect_ratio', 'placement', 'fps', 'render_style',
               'export_options', 'asr_language', 'asr_model','resolution','output_folder','footage'}
    if set(raw) - allowed:
        raise ValueError('Project chứa trường chưa được phiên bản app này hỗ trợ.')
    aspect_ratio = raw.get('aspect_ratio')
    placement = raw.get('placement')
    if not isinstance(aspect_ratio, str) or aspect_ratio not in ASPECT_RATIOS:
        raise ValueError('Tỷ lệ video trong project không hợp lệ.')
    if not isinstance(placement, str) or placement not in PLACEMENTS:
        raise ValueError('Vị trí chữ trong project không hợp lệ.')
    fps = raw.get('fps', 30)
    if isinstance(fps, bool) or not isinstance(fps, int) or fps not in FRAME_RATES:
        raise ValueError('FPS chỉ hỗ trợ 24, 30 hoặc 60.')
    resolution=raw.get('resolution','1080p')
    from .export_settings import RESOLUTIONS
    if resolution not in RESOLUTIONS:raise ValueError('Chất lượng xuất không hợp lệ.')
    output_folder=_path_ref(raw.get('output_folder'),parent,'output_folder')
    render_style=raw.get('render_style','cinematic')
    if render_style not in ('chorus_impact','cinematic','kinetic'):raise ValueError('Mẫu video không hợp lệ.')
    from .unified_tools import validate_options
    export_options=validate_options(raw.get('export_options'))
    asr_language=raw.get('asr_language','vi');asr_model=raw.get('asr_model','medium')
    if asr_language not in (None,'vi','en'):raise ValueError('Ngôn ngữ ASR không hỗ trợ.')
    from .vocal_bridge import is_experiment
    if asr_model not in ('small','medium','large-v3') and not is_experiment(asr_model):raise ValueError('Model ASR không hỗ trợ.')
    missing = []
    audio = _path_ref(raw.get('audio'), parent, 'audio', required=version<4)
    visual = _path_ref(raw.get('visual'), parent, 'visual')
    lyrics = _path_ref(raw.get('lyrics_source'), parent, 'lyrics')
    for name, asset in [('audio', audio), ('visual', visual), ('lyrics', lyrics)]:
        if asset is not None and not asset.is_file():
            missing.append(f'{name}: {asset}')
    from .footage import FootageSequence
    footage_raw=raw.get('footage')
    footage=FootageSequence()
    if footage_raw is not None:
        import copy
        footage_raw=copy.deepcopy(footage_raw)
        if not isinstance(footage_raw,dict) or not isinstance(footage_raw.get('assets',[]),list):raise ValueError('Thư viện footage không hợp lệ.')
        for asset in footage_raw.get('assets',[]):
            if not isinstance(asset,dict):raise ValueError('Media không hợp lệ.')
            asset['path']=str(_path_ref(asset.get('path'),parent,'footage',required=True))
            if not Path(asset['path']).is_file():missing.append('footage: '+asset['path'])
        footage=FootageSequence.from_dict(footage_raw)
    if audio is None and not footage.assets:raise ValueError('Dự án cần audio hoặc footage.')
    colors = raw.get('palette')
    roles = {'body', 'headline', 'emphasis', 'accent'}
    if not isinstance(colors, dict) or set(colors) != roles:
        raise ValueError('Bảng màu trong project không hợp lệ.')
    palette_values = {}
    for role, rgb in colors.items():
        if not isinstance(rgb, (list, tuple)) or len(rgb) != 3:
            raise ValueError(f'Màu {role} cần ba kênh RGB.')
        for channel in rgb:
            if isinstance(channel, bool) or not isinstance(channel, int) or not 0 <= channel <= 255:
                raise ValueError(f'Màu {role} có kênh RGB không hợp lệ.')
        palette_values[role] = tuple(rgb)
    palette = LyricPalette(**palette_values)
    validate_palette(palette)
    doc = _document_from_json(raw.get('document'), parent, missing)
    return {'audio': audio, 'visual': visual, 'lyrics_file': lyrics,
            'doc': doc, 'palette': palette, 'render_style':render_style, 'export_options':export_options,
            'asr_language':asr_language,'asr_model':asr_model,'resolution':resolution,'output_folder':output_folder,'aspect_ratio': aspect_ratio,
            'placement': placement, 'fps': fps, 'footage':footage,'missing_assets': list(dict.fromkeys(missing))}


def load_studio_project(path: Path) -> dict:
    """Load local project data and report missing media/fonts without substitution."""
    path = Path(path).expanduser().resolve()
    with path.open('rb') as source:
        content = source.read(MAX_PROJECT_BYTES+1)
    if len(content) > MAX_PROJECT_BYTES:
        raise ValueError('Project quá lớn (giới hạn 10 MB).')
    try:
        raw = json.loads(content.decode('utf-8-sig'), parse_constant=_reject_nonfinite)
    except (json.JSONDecodeError, UnicodeError, RecursionError) as exc:
        raise ValueError('File project không phải JSON hợp lệ.') from exc
    return _decode(raw, path.parent)
