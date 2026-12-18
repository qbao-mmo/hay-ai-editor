"""Approved red/black spatial lyric wall, rendered locally by FFmpeg/libass.

Preview and export use the same ASS scene. Clauses are split only at existing
word/group onsets; line-only lyrics retain their original line interval.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import math
import subprocess
import tempfile
import textwrap
import unicodedata

from PIL import Image, ImageFont

from .core import ffmpeg_path, subproc_args
from .lyrics import LyricLine, ass_escape, ass_time

ASSETS = Path(__file__).resolve().parents[1] / 'assets_approved'
FONT = ASSETS / 'Anton-Regular.ttf'
DIMENSIONS = {'16:9': (1280, 720), '9:16': (720, 1280), '1:1': (960, 960)}
IMPACT_COLORS = ((21, 16, 14), (245, 232, 218), (206, 62, 45), (228, 29, 20))


@dataclass(frozen=True)
class Clause:
    start: float
    end: float
    text: str
    style: dict


def clauses_from_lines(lines, line_styles=None):
    clauses = []
    for line in lines:
        style = (line_styles or {}).get(f'{round(line.start, 2):.3f}', {})
        measured = [(float(t), unicodedata.normalize('NFC', w).strip())
                    for t, w in line.words if w.strip()]
        groups = []
        if measured and len(measured) > 1:
            buffer = []
            for index, (time, word) in enumerate(measured):
                buffer.append((time, word))
                # Multi-syllable ASR groups remain whole: no invented onsets.
                boundary = word.endswith((',', ';', ':', '!', '?')) or sum(len(w.split()) for _, w in buffer) >= 3
                if boundary or index == len(measured)-1:
                    groups.append(buffer)
                    buffer = []
            # Shared onsets cannot support a distinct camera shot.
            merged = []
            for group in groups:
                if merged and group[0][0] <= merged[-1][0][0] + .08:
                    merged[-1].extend(group)
                else:
                    merged.append(group)
            groups = merged
        if groups:
            for i, group in enumerate(groups):
                start = line.start if i == 0 else group[0][0]
                end = groups[i+1][0][0] if i+1 < len(groups) else line.end
                if end > start:
                    clauses.append(Clause(start, end, ' '.join(w for _, w in group), style))
        elif line.text.strip() and line.end > line.start:
            clauses.append(Clause(line.start, line.end, unicodedata.normalize('NFC', line.text.replace('\\N', ' ')), style))
    return clauses


def _color(rgb):
    r, g, b = rgb
    return f'&H{b:02X}{g:02X}{r:02X}&'


def _event(layer, a, b, text, tags):
    return f'Dialogue: {layer},{ass_time(a)},{ass_time(b)},Main,,0,0,0,,{{{tags}}}{ass_escape(text)}\n'


def _font(style):
    if style.get('font_path'):
        path = Path(style['font_path'])
        if not path.is_file():
            raise ValueError('Không tìm thấy font đã chọn: ' + str(path))
    elif style.get('font', 'anton') != 'anton':
        from .cinematic_lyrics import _font_variant
        path = Path(_font_variant(180, False, style['font']).path)
    else:
        path = FONT
    font = ImageFont.truetype(str(path), 180)
    return font, font.getname()[0].replace(',', ' '), path


def _world(index):
    positions = [(0,0),(760,270),(1310,600),(590,980),(-60,1270),(700,1560),(1360,1830),(720,2200)]
    x, y = positions[index % 8]
    return x, y + (index//8)*2500


def make_ass(lines, *, line_styles=None, aspect_ratio='16:9', palette=None, lyrics_transform=None):
    width, height = DIMENSIONS[aspect_ratio]
    if lyrics_transform is not None:
        from .lyrics_transform import LyricsTransform
        group=LyricsTransform.from_dict(lyrics_transform)
        group_scale,group_x,group_y=group.scale,group.x,group.y
    else:group_scale,group_x,group_y=1.,0.,0.
    transformed=(group_scale,group_x,group_y)!=(1.,0.,0.)
    def group_point(x,y):
        return (width*.5+(x-width*.5)*group_scale+group_x*width,
                height*.55+(y-height*.55)*group_scale+group_y*height)
    colors = tuple(getattr(palette, role) for role in ('body','headline','emphasis','accent')) if palette else IMPACT_COLORS
    ink, cream, ghost, red = colors
    clauses = clauses_from_lines(lines, line_styles)
    out = f'''[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,Anton,100,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    for i, focus in enumerate(clauses):
        a, b = focus.start, focus.end
        duration = max(1, round((b-a)*1000))
        pan = min(260, duration//3)
        inverse = i % 8 in (3, 7)
        if inverse:
            out += f'Dialogue: 0,{ass_time(a)},{ass_time(b)},Main,,0,0,0,,{{\\an7\\pos(0,0)\\p1\\c{_color((15,16,17))}}}m 0 0 l {width} 0 {width} {height} 0 {height}{{\\p0}}\n'
        cx, cy = _world(i)
        continuous = i and a - clauses[i-1].end < .15
        px, py = _world(i-1) if continuous else (cx-170, cy+70)
        for j in range(max(0, i-3), min(len(clauses), i+4)):
            clause = clauses[j]
            # Do not advertise lyrics across an instrumental break.
            if j < i and a-clause.end > 4 or j > i and clause.start-b > 4:
                continue
            active = j == i
            x, y = _world(j)
            sx = width/2+(x-px)*.9*width/1280
            sy = height*.486+(y-py)*.9*height/720
            ex = width/2+(x-cx)*.9*width/1280+[-35,35,-20,30][i%4]*width/1280
            ey = height*.486+(y-cy)*.9*height/720
            font, family, _ = _font(clause.style)
            text = clause.text.upper()
            wrapped = '\n'.join(textwrap.wrap(text, width=29 if width>=height else 15, break_long_words=False, break_on_hyphens=False))
            rows = wrapped.split('\n') or ['']
            metric = sum(font.getmetrics())/180
            size = min(180*width*.875/max(1, max(font.getlength(row) for row in rows)), height*.54/max(1, len(rows))) * metric
            size *= clause.style.get('scale', 100)/100
            alpha = '00' if active else ('50' if abs(j-i)==1 else '85')
            ex += clause.style.get('x',0)*width
            ey += clause.style.get('y',0)*height
            if transformed:
                sx,sy=group_point(sx,sy);ex,ey=group_point(ex,ey);size*=group_scale
            fill = cream if inverse else ink
            neighbor = ghost if inverse else tuple(round(v*.40) for v in red)
            tags = (f'\\an5\\move({sx:.0f},{sy:.0f},{ex:.0f},{ey:.0f},0,{pan})'
                    f'\\fn{family}\\fs{size:.1f}\\b0\\c{_color(fill if active else neighbor)}'
                    f'\\alpha&H{alpha}&\\frz{[-3,2,-2,3][j%4]}'
                    f'\\fscx115\\fscy115\\t(0,{pan},\\fscx100\\fscy100)'
                    f'\\t({pan},{duration},\\fscx105\\fscy105)\\blur{0 if active else .65}')
            out += _event(5 if active else 2, a, b, wrapped, tags)
        tokens = focus.text.upper().split()
        emphasis = focus.style.get('emphasis', -1)
        key = tokens[emphasis] if 0 <= emphasis < len(tokens) else max(tokens, key=len)
        if transformed:
            ghost_x,ghost_y=group_point(width//2,height//2)
            ghost_geometry=f'\\pos({ghost_x:.3f},{ghost_y:.3f})\\fnAnton\\fs{height*.42*group_scale:.1f}'
        else:ghost_geometry=f'\\pos({width//2},{height//2})\\fnAnton\\fs{height*.42:.0f}'
        out += _event(1, a+.03, min(b, a+.52), key,
                      f'\\an5{ghost_geometry}'
                      f'\\c{_color(ghost if inverse else tuple(round(v*.5) for v in red))}\\alpha&H65&'
                      '\\fscx180\\fscy180\\t(0,330,\\fscx100\\fscy100)\\fad(25,180)')
    return out


def filter_path(path):
    return str(Path(path).resolve()).replace('\\','/').replace(':', '\\:').replace("'", "\\'")


def background(palette=None, folder=None):
    red = palette.accent if palette else IMPACT_COLORS[-1]
    if tuple(red) == IMPACT_COLORS[-1]:
        return ASSETS / 'red-wall.png'
    import numpy as np
    yy, xx = np.mgrid[:720,:1280]
    light = np.clip(1-((xx-650)**2/1300**2+(yy-350)**2/1000**2), .60, 1)
    pixels = np.asarray(red)[None,None,:]*light[:,:,None]
    pixels += np.random.default_rng(113).normal(0,2.3,(720,1280,1))
    output = Path(folder)/'wall-background.png'
    Image.fromarray(np.clip(pixels,0,255).astype('uint8')).save(output)
    return output


def prepare_scene(folder, lines, *, line_styles=None, aspect_ratio='16:9', palette=None, lyrics_transform=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    ass = folder/'chorus-impact.ass'
    ass.write_text(make_ass(lines, line_styles=line_styles, aspect_ratio=aspect_ratio, palette=palette,lyrics_transform=lyrics_transform), encoding='utf-8')
    # Copy custom fonts into one fontsdir for FFmpeg/libass on macOS.
    import shutil
    fonts = folder/'fonts'
    fonts.mkdir(exist_ok=True)
    paths = {FONT}
    for style in (line_styles or {}).values():
        paths.add(_font(style)[2])
    import hashlib
    for path in paths:
        target=fonts/(hashlib.sha256(str(path).encode()).hexdigest()[:10]+path.suffix)
        if not target.exists():shutil.copy2(path,target)
    return background(palette,folder), ass, fonts


def frame_command(bg, ass, fonts, at, aspect_ratio='16:9'):
    width, height = DIMENSIONS[aspect_ratio]
    width, height = (width//2//2*2, height//2//2*2)
    vf = (f'scale={width}:{height},setpts=PTS+{max(0,at):.6f}/TB,'
          f"ass=filename='{filter_path(ass)}':fontsdir='{filter_path(fonts)}',setpts=PTS-STARTPTS")
    return [ffmpeg_path(),'-v','error','-nostdin','-i',str(bg),'-vf',vf,'-frames:v','1','-f','image2pipe','-vcodec','png','pipe:1']


def render(audio, lines, output, *, start=0., seconds=None, line_styles=None,
           aspect_ratio='16:9', palette=None, fps=30, progress=None, resolution=None, lyrics_transform=None):
    if not lines:
        raise ValueError('Mẫu đã duyệt cần lyrics có timeline. Hãy tạo hoặc nạp lyrics trước.')
    from .auto_video import audio_duration
    duration = audio_duration(Path(audio))
    if not math.isfinite(start) or start < 0 or start >= duration:
        raise ValueError('Đoạn xuất nằm ngoài audio.')
    seconds = min(duration-start, seconds if seconds is not None else duration-start)
    if seconds <= 0:raise ValueError('Đoạn xuất phải có thời lượng dương.')
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='hay-impact-') as tmp:
        # Shift only time, preserving the spatial sequence across preview/full.
        bg, ass, fonts = prepare_scene(tmp, lines, line_styles=line_styles, aspect_ratio=aspect_ratio, palette=palette,lyrics_transform=lyrics_transform)
        from .cinematic_lyrics import output_dimensions
        width,height=output_dimensions(aspect_ratio,resolution)
        vf=(f'scale={width}:{height},setpts=PTS+{start:.6f}/TB,'
            f"ass=filename='{filter_path(ass)}':fontsdir='{filter_path(fonts)}',"
            'setpts=PTS-STARTPTS,noise=alls=2:allf=t+u')
        command=[ffmpeg_path(),'-hide_banner','-loglevel','error','-nostdin','-y',
                 '-loop','1','-framerate',str(fps),'-i',str(bg),'-ss',str(start),'-i',str(audio),
                 '-t',str(seconds),'-vf',vf,'-map','0:v:0','-map','1:a:0',
                 '-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p',
                 '-c:a','aac','-b:a','192k','-movflags','+faststart',str(output)]
        if progress:progress(.05, 'Đang xuất mẫu chữ động đã duyệt · FFmpeg local…')
        result=subprocess.run(command,capture_output=True,**subproc_args())
        if result.returncode:
            output.unlink(missing_ok=True)
            raise RuntimeError(result.stderr.decode('utf-8','replace')[-2500:])
        if progress:progress(1., 'Đã xuất video với audio gốc và timeline đang sửa.')
    return output
