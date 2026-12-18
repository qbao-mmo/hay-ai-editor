"""Cinematic Lyrics — editable art-direction reference, NOT a copy of source footage.

16:9 editorial serif typography in negative space, word-timestamp-locked.
Video/image backdrop is optional and always user-supplied; audio-only fallback
is a dark abstract light field. No invented lyrics, watermarks or song title.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from functools import lru_cache
import math
import os
import re
import json
import subprocess
import tempfile
from typing import Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from .core import ffmpeg_path, subproc_args
from .lyrics import LyricLine, parse_lyrics
from .background_overlay import BackgroundOverlay,compose_overlay
from .lyrics_transform import LyricsTransform,paste_tiles,composite_layer,tile_bounds,transform_box

W, H = 1280, 720
VALID_VISUALS = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.mp4', '.mov', '.m4v', '.webm', '.mkv'}
MOVIES = {'.mp4', '.mov', '.m4v', '.webm', '.mkv'}

@dataclass(frozen=True)
class LyricPalette:
    """Exact user-controlled RGB colors. Only typography, never the footage."""
    body: tuple[int,int,int] = (244,233,221)
    headline: tuple[int,int,int] = (238,222,210)
    emphasis: tuple[int,int,int] = (236,220,205)
    accent: tuple[int,int,int] = (165,49,58)


LYRIC_COLOR_PRESETS = {
    'impact': LyricPalette((21,16,14),(245,232,218),(206,62,45),(228,29,20)),
    'original': LyricPalette(),
    'pearl': LyricPalette((237,242,246),(255,255,255),(216,231,239),(132,184,199)),
    'gold': LyricPalette((238,225,207),(255,238,209),(238,201,145),(179,122,66)),
    'red': LyricPalette((244,235,227),(255,247,238),(250,214,206),(226,58,68)),
}


def hex_to_rgb(value: str) -> tuple[int,int,int]:
    value=value.strip()
    if not re.fullmatch(r'#[0-9a-fA-F]{6}',value):
        raise ValueError('Mã màu phải có dạng #RRGGBB, ví dụ #EADACC')
    return tuple(int(value[i:i+2],16) for i in (1,3,5))


def rgb_to_hex(value: tuple[int,int,int]) -> str:
    if len(value)!=3 or any(not isinstance(n,int) or not 0<=n<=255 for n in value):
        raise ValueError('Mỗi kênh RGB phải từ 0 đến 255')
    return '#' + ''.join(f'{n:02X}' for n in value)


def validate_palette(palette: LyricPalette) -> None:
    for role in ('body','headline','emphasis','accent'):
        rgb_to_hex(getattr(palette,role))


@dataclass(frozen=True)
class CinematicOptions:
    placement: str = 'left'
    visual: Path | None = None
    word_reveal: bool = True
    quality: int = 19
    palette: LyricPalette = LyricPalette()
    line_styles: dict[str, dict] | None = None  # keyed by lyric line onset in seconds
    aspect_ratio: str = '16:9'
    lyric_lines: list[LyricLine] | None = None
    resolution: str | None = None
    footage: object | None = None
    background_overlay: BackgroundOverlay | None = None
    lyrics_transform: LyricsTransform | None = None


def _font_path(bold: bool = False) -> str | None:
    from pathlib import Path
    env = os.environ.get('HAY_CINEMATIC_FONT', '')
    names = [env]
    if bold:
        names += ['/System/Library/Fonts/Supplemental/Georgia Bold.ttf',
                  '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf',
                  'C:/Windows/Fonts/georgiab.ttf']
    else:
        names += ['/System/Library/Fonts/Supplemental/Georgia.ttf',
                  '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf',
                  'C:/Windows/Fonts/georgia.ttf']
    names += ['/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf',
              '/System/Library/Fonts/Supplemental/Times New Roman.ttf',
              'C:/Windows/Fonts/times.ttf']
    names += [str(Path(__file__).resolve().parents[1]/'assets_approved'/('DejaVuSerif-Bold.ttf' if bold else 'DejaVuSerif.ttf'))]
    return next((x for x in names if x and Path(x).is_file()), None)

@lru_cache(maxsize=32)
def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = _font_path(bold)
    return ImageFont.truetype(path, size) if path else ImageFont.load_default()


@lru_cache(maxsize=96)
def _font_variant(size: int, bold: bool=False, family: str='serif') -> ImageFont.FreeTypeFont:
    """Cross-platform font choices, no bundled font licensing/distribution."""
    if family=='anton':return ImageFont.truetype(str(Path(__file__).resolve().parents[1]/'assets_approved/Anton-Regular.ttf'),size)
    if family=='serif':return _font(size,bold)
    extra={
        'display':['/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf','C:/Windows/Fonts/timesbd.ttf','/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf'],
        'condensed':['/System/Library/Fonts/Supplemental/Arial Narrow.ttf','C:/Windows/Fonts/arialn.ttf','/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed.ttf'],
        'italic':['/System/Library/Fonts/Supplemental/Georgia Italic.ttf','C:/Windows/Fonts/georgiai.ttf','/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf'],
    }
    if family in extra:
        chosen=next((x for x in extra[family] if Path(x).is_file()),None)
        return ImageFont.truetype(chosen,size) if chosen else _font(size,bold)
    if family=='sans':
        paths=(["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"] if bold else
               ["/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"])
    elif family=='mono':
        paths=(["/System/Library/Fonts/Menlo.ttc", "C:/Windows/Fonts/consolab.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"] if bold else
               ["/System/Library/Fonts/Menlo.ttc", "C:/Windows/Fonts/consola.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"])
    else:return _font(size,bold)
    chosen=next((x for x in paths if Path(x).is_file()),None)
    return ImageFont.truetype(chosen,size) if chosen else _font(size,bold)


def _flatten_words(line: LyricLine) -> list[tuple[float, str]]:
    if line.words:
        words = [(float(t), re.sub(r'\s+', ' ', w.strip()))
                 for t,w in line.words if w.strip()]
        if words:
            # Some enhanced-LRC tokens contain more than one word; retain those tokens
            # rather than inventing timestamps for individual words.
            return words
    items = line.text.replace('\\N', ' ').split()
    if not items: return []
    # A line-only transcript has no measured word onsets. Reveal the whole
    # line together; do not fabricate karaoke timings.
    return [(line.start,w) for w in items]


def _bad_lyric(line: LyricLine) -> bool:
    """Reject clear transcription artefacts; never hallucinate replacements."""
    raw = line.text.strip()
    if not raw: return True
    if re.search(r'^lyrics\s+for\s+song', raw, re.I): return True
    tokens=raw.split()
    # Refrains legitimately repeat a small vocabulary; length and repetition
    # alone are not evidence of an ASR artifact.
    if re.search(r'(.)\1{22,}',raw):return True
    return False


def accepted_lines(lines: list[LyricLine]) -> list[LyricLine]:
    return [line for line in lines if not _bad_lyric(line)]


def _line_at(lines: list[LyricLine], t: float) -> LyricLine | None:
    for line in lines:
        if line.start <= t < line.end:
            words=_flatten_words(line)
            if not words:return None
            # Do not hold the last word through a long instrumental gap.
            if line.words and t > min(line.end, words[-1][0]+1.6):return None
            return line
    return None


def _emphasis_index(words: list[str]) -> int:
    keywords={'LOVE':10,'DIE':11,'ALONE':10,'NOW':9,'SURVIVES':10,
              'FADES':10,'CLOSE':9,'EVERYTHING':9,'HOME':10,'END':9,
              'FOREVER':10,'HEART':9,'NEVER':7,'NIGHT':8,'YOU':7}
    return max(range(len(words)), key=lambda i: (keywords.get(re.sub(r'[^A-Z]','',words[i].upper()),0),
                                                   min(len(words[i]),10),i))


def _split_lines(words: list[str], max_width: int = 18) -> list[str]:
    lines=[]; buf=''
    for word in words:
        candidate=(buf+' '+word).strip()
        if buf and len(candidate)>max_width:
            lines.append(buf);buf=word
        else:buf=candidate
    if buf:lines.append(buf)
    return lines


@lru_cache(maxsize=2048)
def _letter_advances(text: str, font) -> tuple[float, ...]:
    # The font cache returns immutable FreeType faces; metrics stay valid for
    # the lifetime of the face, including imported fonts keyed by file mtime.
    return tuple(font.getlength(char) for char in text)


def _letter_width(draw: ImageDraw.ImageDraw, text: str, font, spacing: float) -> float:
    return sum(_letter_advances(text,font)) + max(0,len(text)-1)*spacing


def _tracking(draw: ImageDraw.ImageDraw, xy, text: str, font, fill, spacing=2.8,
              max_width:float=500, anchor='mm'):
    text = text.upper()
    w = _letter_width(draw,text,font,spacing)
    if w>max_width and w>0:
        size = max(12,int(font.size*max_width/w))
        font=_font(size, font.path and 'Bold' in font.path)
        w = _letter_width(draw,text,font,spacing)
    x,y=xy
    if anchor=='mm': x -= w/2
    elif anchor=='rm': x -= w
    for c,advance in zip(text,_letter_advances(text,font)):
        draw.text((round(x),round(y)),c,font=font,fill=fill,anchor='lm')
        x += advance+spacing


def _fit_image(im: Image.Image, w:int,h:int, t:float=0) -> Image.Image:
    """Cover crop with a restrained 2% push-in, no stretch."""
    if im.size==(w,h) and t<=0:
        # Timeline decoding already supplies the exact output canvas. Avoid
        # resizing, cropping and copying it three times for every 60fps frame.
        return im.convert('RGB')
    ww,hh=im.size
    scale=max(w/ww,h/hh)*(1+0.018*min(max(t/15,0),1))
    size=(math.ceil(ww*scale),math.ceil(hh*scale))
    enlarged=im.resize(size, Image.Resampling.LANCZOS)
    x=(size[0]-w)//2;y=(size[1]-h)//2
    return enlarged.crop((x,y,x+w,y+h)).convert('RGB')

@lru_cache(maxsize=1)
def _abstract_base():
    yy,xx=np.mgrid[0:H,0:W].astype(np.float32)
    # Cinematic light, amber on right with dark negative space left.
    glow=np.exp(-(((xx-W*.73)/(W*.29))**2+((yy-H*.45)/(H*.64))**2)*1.65)
    top=np.clip(1.0-yy/H,0,1)
    base=np.stack([
        13+44*glow+6*top,
        10+22*glow+3*top,
        14+18*glow+3*top,
    ],axis=2)
    noise=np.random.default_rng(814).normal(0,2.2,(H,W,1))
    base+=noise
    return Image.fromarray(np.clip(base,0,255).astype('uint8'),'RGB')


def _background(visual: Image.Image | None, t:float) -> Image.Image:
    if visual is None:
        im=_abstract_base().copy()
        # Gentle warm speckled lighting, not placeholder silhouettes or fake people.
        d=ImageDraw.Draw(im,'RGBA')
        for i in range(15):
            x=int(W*(.55+(i*.062)%0.4))
            y=int(H*(.14+(i*.21)%0.7)+5*math.sin(t*.36+i))
            r=1.4+(i%3)
            d.ellipse((x-r,y-r,x+r,y+r),fill=(220,160,128,16))
        return im
    return _fit_image(visual,W,H,t)


@lru_cache(maxsize=8)
def _shade_multiplier(width:int,placement:str):
    x=np.arange(width,dtype=np.float32)[None,:,None]
    x0=width*.34 if placement=='left' else width*.66
    dist=np.abs(x-x0)/(width*.5)
    return 0.30+0.60*np.clip(dist,0,1)**1.4


def _shade_for_text(im:Image.Image, placement:str) -> Image.Image:
    # Every multiplier is positive and <= .9, so clipping cannot change a
    # channel. In-place float32 multiplication preserves the legacy pixels
    # while removing two full-frame float allocations per frame.
    arr=np.asarray(im,dtype=np.float32)
    arr*=_shade_multiplier(im.width,placement)
    return Image.fromarray(arr.astype('uint8'))


# The reference art direction is deliberately unchanged: Georgia/serif, colour,
# word hierarchy, static line alignment and the approved negative-space layout.
# Only time interpolation is modified in v3.15.
WORD_REVEAL_SECONDS = 0.28
WORD_RISE_PIXELS = 13.0


def _ease_out_cubic(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 1.0 - (1.0-u)**3


def _word_motion(t: float, onset: float) -> tuple[int, float]:
    """Timestamp-locked smooth reveal: never draw before the sung onset."""
    dt = t - onset
    if dt < 0: return 0, WORD_RISE_PIXELS
    u = max(0.0, min(1.0, dt / WORD_REVEAL_SECONDS))
    eased = _ease_out_cubic(u)
    # Transparent at exact onset, then a 280ms fade + 13px ease-out rise.
    return round(255 * eased), WORD_RISE_PIXELS * (1.0-eased)


@lru_cache(maxsize=2)
def _cached_no_visual_bg(placement: str, dimensions:tuple[int,int]=(W,H)) -> Image.Image:
    """Cache the original dark cinematic field + text-area grading for 60fps."""
    bg=_abstract_base() if dimensions==(W,H) else _fit_image(_abstract_base(),*dimensions,0)
    return _shade_for_text(bg, placement)


def _draw_animated_word(canvas: Image.Image, text: str, x: float, y: float,
                        font: ImageFont.FreeTypeFont, fill: tuple[int,int,int],
                        t: float, onset: float, tracking: float,
                        *, center: bool = False, max_width: float = 620,
                        family: str = 'serif', effect: str = 'rise', font_path: str='', motion_scale:float=1., _tiles=None) -> None:
    alpha, rise = _word_motion(t, onset)
    if alpha <= 0:return
    rise*=motion_scale
    if effect in ('fade','typewriter'):rise=0
    if effect=='pop':
        u=_ease_out_cubic((t-onset)/WORD_REVEAL_SECONDS)
        font=_style_font(max(10,round(font.size*(.78+.22*u))),False,family,font_path)
        rise=0
    full_text=text
    if effect=='typewriter':
        text=text[:max(1,min(len(text),int(len(text)*(t-onset)/WORD_REVEAL_SECONDS)))]
    # Stable geometry comes from the entire sentence, not the revealed portion.
    width = _letter_width(ImageDraw.Draw(canvas), full_text.upper(), font, tracking)
    if width > max_width:
        font = _style_font(max(14, round(font.size * max_width / width)),
                     bool(getattr(font, 'path', None) and 'bold' in font.path.lower()),family,font_path)
        width = _letter_width(ImageDraw.Draw(canvas), text.upper(), font, tracking)
    # Small local alpha tile (not a full-frame RGBA allocation for each word).
    pad = max(1,round(12*motion_scale))
    tile_h = max(round(100*motion_scale), int(font.size*2.1))
    tile_w = max(20, math.ceil(width)+pad*2)
    left = x-width/2 if center else x
    if alpha==255 and tile_w*tile_h<=1_000_000:
        overlay=_settled_word_tile(text,font,tuple(fill),tracking,max_width,pad,tile_w,tile_h)
    else:
        overlay = Image.new('RGBA', (tile_w,tile_h), (0,0,0,0))
        _tracking(ImageDraw.Draw(overlay), (pad, tile_h/2), text, font, (*fill,alpha), tracking,
                  max_width=max_width, anchor='lm')
    position=(round(left)-pad,round(y+rise-tile_h/2))
    if _tiles is not None:_tiles.append((overlay,*position))
    else:canvas.paste(overlay,position,overlay)


@lru_cache(maxsize=16)
def _settled_word_tile(text,font,fill,tracking,max_width,pad,tile_w,tile_h):
    """Cache only fully revealed text; animation alpha/rise still use real time.

    At most 16 tiles of <= 4 MB each are retained. Returned tiles are only read.
    """
    tile=Image.new('RGBA',(tile_w,tile_h),(0,0,0,0))
    _tracking(ImageDraw.Draw(tile),(pad,tile_h/2),text,font,(*fill,255),tracking,
              max_width=max_width,anchor='lm')
    return tile


def _draw_cinematic_legacy(t:float, lines:list[LyricLine],*, visual:Image.Image|None=None,
                         placement:str='left', elapsed:float=0.0,
                         palette:LyricPalette|None=None,
                         line_styles:dict[str,dict]|None=None, dimensions:tuple[int,int]=(W,H),background_overlay:BackgroundOverlay|None=None,lyrics_transform:LyricsTransform|None=None,_tiles=None) -> Image.Image:
    if placement not in ('left','right'):raise ValueError('placement phải là left hoặc right')
    canvas_w,canvas_h=dimensions
    pixels=canvas_w/W
    palette=palette or LyricPalette()
    validate_palette(palette)
    overlay=BackgroundOverlay.from_dict(background_overlay) if background_overlay is not None else None
    group=LyricsTransform.from_dict(lyrics_transform)
    tiles=_tiles if _tiles is not None else ([] if not group.identity else None)
    def draw_word(*args,**kwargs):return _draw_animated_word(*args,_tiles=tiles,**kwargs)
    custom=overlay is not None and (not overlay.enabled or overlay.mode=='bar')
    if _tiles is not None:im=Image.new('RGB',(1,1))
    elif custom:
        raw=_fit_image(visual if visual is not None else _abstract_base(),canvas_w,canvas_h,elapsed if visual is not None else 0.)
        im=compose_overlay(raw,overlay)
    elif visual is None:
        # Avoid re-running a 1280x720 NumPy darkening pass for every 60fps frame.
        im = _cached_no_visual_bg(placement,dimensions).copy()
        d = ImageDraw.Draw(im, 'RGBA')
        for i in range(15):
            x=int(canvas_w*(.55+(i*.062)%0.4))
            y=int(canvas_h*(.14+(i*.21)%0.7)+5*pixels*math.sin(elapsed*.36+i))
            r=(1.4+(i%3))*pixels
            d.ellipse((x-r,y-r,x+r,y+r),fill=(220,160,128,12))
    else:
        im=_shade_for_text(_fit_image(visual,canvas_w,canvas_h,elapsed),placement)
    if _tiles is None and overlay and overlay.enabled and overlay.mode=='legacy' and overlay.opacity!=.7:
        raw=_fit_image(visual if visual is not None else _abstract_base(),canvas_w,canvas_h,elapsed if visual is not None else 0.)
        im=compose_overlay(raw,overlay,legacy=im)
    line=_line_at(lines,t)
    if line is None:return im
    entries=_flatten_words(line)
    if not entries:return im
    words=[word for _,word in entries]
    edit=_style_for_line(line_styles,line)
    family=edit.get('font','serif')
    font_path=str(edit.get('font_path','') or '')
    def font_for(size,bold=False,family=family):return _style_font(max(1,round(size*pixels)),bold,family,font_path)
    effect=edit.get('effect','rise')
    desired=int(edit.get('emphasis',-1))
    emphasis_i=desired if 0<=desired<len(words) else _emphasis_index(words)
    scale=max(.3,min(1.6,int(edit.get('scale',100))/100))
    pos_x=(canvas_w*.31 if placement=='left' else canvas_w*.69) + canvas_w*max(-.30,min(.30,float(edit.get('x',0))))
    offset_y=canvas_h*max(-.22,min(.22,float(edit.get('y',0))))
    max_w=min(canvas_w*.48, 2*min(pos_x,canvas_w-pos_x)-35*pixels)
    max_w=max(150*pixels,max_w)
    first_is_headline=(len(words)>=7 and emphasis_i>=len(words)-2 and len(words[0])>=4)
    measure=ImageDraw.Draw(im)

    def draw_group(indices:list[int], y:float, size:int, max_line:int=23):
        if not indices:return
        font=font_for(round(size*scale),False,family)
        idx_rows=[]; row=[]; current=''
        for j in indices:
            candidate=(current+' '+words[j].upper()).strip()
            if row and len(candidate)>max_line:
                idx_rows.append(row);row=[j];current=words[j].upper()
            else:
                row.append(j);current=candidate
        if row:idx_rows.append(row)
        y += offset_y
        for row_indices in idx_rows:
            full=' '.join(words[j].upper() for j in row_indices)
            row_font=font
            row_w=_letter_width(measure,full,row_font,2.2*pixels)
            if row_w>max_w:
                row_font=font_for(max(13,int(size*scale*max_w/row_w)),False,family)
                row_w=_letter_width(measure,full,row_font,2.2*pixels)
            cursor=pos_x-row_w/2
            for j in row_indices:
                word=words[j].upper()
                draw_word(im,word,cursor,y,row_font,palette.body,
                                    t,entries[j][0],2.2*pixels,max_width=max_w,family=family,effect=effect,font_path=font_path,motion_scale=pixels)
                cursor += _letter_width(measure,word+' ',row_font,2.2*pixels)
            y += (33 if size<24 else 38)*pixels

    if first_is_headline:
        draw_word(im,words[0],pos_x,canvas_h*.29+offset_y,font_for(round(56*scale),True,family),
                            palette.headline,t,entries[0][0],3.0*pixels,
                            center=True,max_width=max_w,family=family,effect=effect,font_path=font_path,motion_scale=pixels)
        draw_group(list(range(1,emphasis_i)),canvas_h*.43,22)
    else:
        draw_group(list(range(emphasis_i)),canvas_h*.36,22)
    word=words[emphasis_i]
    is_accent=re.sub(r'[^A-Z]','',word.upper()) in {'DIE','DEVIL','LOVE','END','ALONE'}
    accent=palette.accent if is_accent else palette.emphasis
    draw_word(im,word,pos_x,canvas_h*(.65 if first_is_headline else .56)+offset_y,
                        font_for(round(72*scale),True,family),accent,t,entries[emphasis_i][0],3.2*pixels,
                        center=True,max_width=max_w,family=family,effect=effect,font_path=font_path,motion_scale=pixels)
    draw_group(list(range(emphasis_i+1,len(words))),canvas_h*.77,20,22)
    if tiles is not None and _tiles is None:im=paste_tiles(im,tiles,group,(.31 if placement=='left' else .69,.55))
    return im


def output_dimensions(aspect_ratio: str = '16:9', resolution: str|None=None) -> tuple[int, int]:
    """Native export canvas. No global mutation; safe for concurrent render jobs."""
    if resolution is not None:
        from .export_settings import dimensions
        return dimensions(aspect_ratio,resolution)
    try:
        return {'16:9': (1280, 720), '9:16': (720, 1280), '1:1': (1080, 1080)}[aspect_ratio]
    except KeyError as exc:
        raise ValueError('Tỉ lệ khung hình chỉ hỗ trợ 16:9, 9:16 hoặc 1:1') from exc


def validate_font_file(font_path: str | Path) -> Path:
    """Fail visibly when a chosen font is missing/invalid instead of substituting it."""
    path=Path(font_path).expanduser()
    if path.suffix.lower() not in {'.ttf','.otf','.ttc'} or not path.is_file():
        raise ValueError('Font đã chọn không tồn tại hoặc không phải TTF / OTF / TTC')
    path=path.resolve()
    _check_imported_font(str(path),path.stat().st_mtime_ns)
    return path


@lru_cache(maxsize=32)
def _check_imported_font(path: str, modified_ns: int):
    try:ImageFont.truetype(path,24)
    except (OSError,ValueError) as exc:raise ValueError('Không đọc được font đã chọn') from exc


@lru_cache(maxsize=128)
def _imported_font(size: int, path: str, modified_ns: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path,size)


def _style_font(size: int, bold: bool=False, family: str='serif', font_path: str=''):
    if font_path:
        path=validate_font_file(font_path)
        return _imported_font(max(10,size),str(path),path.stat().st_mtime_ns)
    return _font_variant(max(10,size),bold,family)


def _style_for_line(styles: dict[str,dict] | None, line: LyricLine) -> dict:
    """LRC serializes onsets to centiseconds; support in-memory millisecond keys too."""
    styles=styles or {}
    return styles.get(f'{line.start:.3f}',styles.get(f'{round(line.start,2):.3f}',{}))


@lru_cache(maxsize=3)
def _native_abstract_background(dimensions: tuple[int,int]) -> Image.Image:
    im=_fit_image(_abstract_base(),*dimensions,0)
    return Image.blend(im,Image.new('RGB',dimensions,(5,9,12)),.38)


def _native_background(visual: Image.Image | None, elapsed: float,
                       dimensions: tuple[int,int],background_overlay:BackgroundOverlay|None=None) -> Image.Image:
    w,h=dimensions
    overlay=BackgroundOverlay.from_dict(background_overlay) if background_overlay is not None else None
    if overlay and (not overlay.enabled or overlay.mode=='bar'):
        raw=_fit_image(visual if visual is not None else _abstract_base(),w,h,elapsed if visual is not None else 0.)
        return compose_overlay(raw,overlay)
    if visual is None:
        # Cover only the backdrop. Typography is composed afresh on the target canvas.
        im=_native_abstract_background(dimensions).copy()
        if overlay and overlay.opacity!=.7:return compose_overlay(_fit_image(_abstract_base(),w,h,0),overlay,legacy=im)
        return im
    else:
        im=_fit_image(visual,w,h,elapsed)
    # Uniform contrast veil keeps every centered layout legible, independent of crop.
    veil=Image.new('RGB',(w,h),(5,9,12))
    shaded=Image.blend(im,veil,.38)
    return compose_overlay(im,overlay,legacy=shaded) if overlay else shaded


def _wrap_entries(entries, font, safe_width, draw):
    rows=[];row=[];width=0.0
    space=draw.textlength(' ',font=font)
    for i,(_,word) in enumerate(entries):
        word_width=draw.textlength(word,font=font)
        candidate=width+(space if row else 0)+word_width
        if row and candidate>safe_width:
            rows.append(row);row=[];width=0.0
        row.append(i);width+=(space if len(row)>1 else 0)+word_width
    if row:rows.append(row)
    return rows


def _fit_text_rows(entries, font_size, safe_width, draw, family, font_path,
                   *, max_rows=2, bold=False):
    size=max(10,int(font_size))
    while True:
        font=_style_font(size,bold,family,font_path)
        rows=_wrap_entries(entries,font,safe_width,draw)
        widest=max((draw.textlength(' '.join(entries[i][1] for i in row),font=font)
                    for row in rows),default=0)
        if len(rows)<=max_rows and widest<=safe_width:
            return font,rows
        if size<=10:raise ValueError('Câu lyrics quá dài cho vùng an toàn. Hãy ngắt câu trước khi xuất.')
        size-=1


def _draw_native_layout(t: float, line: LyricLine, *, visual:Image.Image|None,
                        elapsed:float, palette:LyricPalette, edit:dict,
                        dimensions:tuple[int,int], placement:str,background_overlay:BackgroundOverlay|None=None,lyrics_transform:LyricsTransform|None=None,_foreground_only=False) -> Image.Image:
    w,h=dimensions
    layout=edit.get('layout','cinematic')
    if layout not in {'cinematic','karaoke','subtitle','outline'}:
        raise ValueError('Bố cục lyrics không hợp lệ')
    im=Image.new('RGB',(1,1)) if _foreground_only else _native_background(visual,elapsed,dimensions,background_overlay)
    entries=_flatten_words(line)
    if not entries:return im
    family=edit.get('font','serif');font_path=str(edit.get('font_path','') or '')
    scale=max(.3,min(1.6,int(edit.get('scale',100))/100))
    x_shift=w*max(-.30,min(.30,float(edit.get('x',0))))
    y_shift=h*max(-.22,min(.22,float(edit.get('y',0))))
    # Offsets remain usable while the entire text block stays inside a safe region.
    center_x=max(w*.18,min(w*.82,w*.5+x_shift))
    safe_width=max(w*.28,min(w*.84,2*min(center_x,w-center_x)-w*.08))
    measure=ImageDraw.Draw(im)
    current=next((i for i in range(len(entries)-1,-1,-1) if entries[i][0]<=t),-1) if line.words else -1
    short_side=min(w,h)
    base=short_side*(.073 if layout=='outline' else .065)*scale
    font,rows=_fit_text_rows(entries,base,safe_width,measure,family,font_path,
                             max_rows=2,bold=layout=='outline')
    line_height=max(font.size*1.5,20)
    total_height=line_height*len(rows)+(short_side*.095*scale*1.65 if layout=='cinematic' else 0)
    center_y=h*({'karaoke':.58,'subtitle':.79,'outline':.54,'cinematic':.53}[layout])+y_shift
    top=max(h*.12,min(h*.88-total_height,center_y-total_height/2))
    layer=Image.new('RGBA',(w,h),(0,0,0,0));draw=ImageDraw.Draw(layer)
    effect=edit.get('effect','rise')
    # Line-level easing for full-line layouts; karaoke stays visible for reading ahead.
    fade=1.0 if layout=='karaoke' else _ease_out_cubic((t-line.start)/WORD_REVEAL_SECONDS)
    dy=0 if effect in {'fade','typewriter'} else (1-fade)*short_side*.018
    body=(*palette.body,round(255*fade))
    if layout=='subtitle':
        widths=[measure.textlength(' '.join(entries[i][1] for i in row),font=font) for row in rows]
        pad=short_side*.028
        draw.rounded_rectangle((max(w*.04,center_x-max(widths)/2-pad),top-pad/2,
            min(w*.96,center_x+max(widths)/2+pad),top+total_height+pad/2),
            radius=round(short_side*.016),fill=(0,0,0,round(150*fade)))
    if layout=='cinematic':
        # Reflowed editorial typography for portrait/square. Highlight the same chosen word.
        desired=int(edit.get('emphasis',-1))
        emphasized=desired if 0<=desired<len(entries) else _emphasis_index([word for _,word in entries])
        heading=_style_font(round(short_side*.095*scale),True,family,font_path)
        word=entries[emphasized][1].upper()
        while measure.textlength(word,font=heading)>safe_width and heading.size>12:
            heading=_style_font(heading.size-1,True,family,font_path)
        if t>=entries[emphasized][0]:
            draw.text((center_x,top),word,font=heading,fill=(*palette.emphasis,255),anchor='mt',
                      stroke_width=1,stroke_fill=(0,0,0,180))
        # Full sentence supplies context; only sung words are revealed in this layout.
        top+=heading.size*1.65
    for ri,row in enumerate(rows):
        row_text=' '.join(entries[i][1] for i in row)
        width=measure.textlength(row_text,font=font)
        cursor=center_x-width/2
        for i in row:
            onset,word=entries[i];word_width=measure.textlength(word,font=font)
            y=top+ri*line_height+dy
            if layout=='karaoke':
                fill=(*palette.emphasis,255) if i<current else (*palette.body,150)
                if i==current:
                    pad=font.size*.17
                    draw.rounded_rectangle((cursor-pad,y-font.size*.13,cursor+word_width+pad,y+font.size*1.23),
                        radius=max(3,round(font.size*.17)),fill=(*palette.accent,230))
                    fill=(255,255,255,255)
                draw.text((cursor,y),word,font=font,fill=fill,anchor='lt',stroke_width=1,stroke_fill=(0,0,0,100))
            elif layout=='cinematic':
                if t>=onset:
                    draw.text((cursor,y),word,font=font,fill=body,anchor='lt',stroke_width=1,stroke_fill=(0,0,0,180))
            else:
                text=word
                if effect=='typewriter':
                    if t<onset:text=''
                    else:text=word[:max(1,min(len(word),round(len(word)*(t-onset)/WORD_REVEAL_SECONDS)))]
                draw.text((cursor,y),text,font=font,fill=body,anchor='lt',
                    stroke_width=max(2,round(font.size*.085)) if layout=='outline' else 1,
                    stroke_fill=(7,10,14,round(255*fade)))
            cursor+=word_width+measure.textlength(' ',font=font)
    if effect=='pop' and layout!='karaoke' and fade<1:
        factor=.86+.14*fade
        scaled=layer.resize((max(1,round(w*factor)),max(1,round(h*factor))),Image.Resampling.LANCZOS)
        final=Image.new('RGBA',(w,h),(0,0,0,0));final.paste(scaled,((w-scaled.width)//2,(h-scaled.height)//2));layer=final
    if _foreground_only:return layer
    return composite_layer(im,layer,lyrics_transform,(.5,.55))


def draw_cinematic_frame(t:float, lines:list[LyricLine],*, visual:Image.Image|None=None,
                         placement:str='left', elapsed:float=0.0,
                         palette:LyricPalette|None=None,
                         line_styles:dict[str,dict]|None=None,
                         aspect_ratio:str='16:9', resolution:str|None=None,background_overlay:BackgroundOverlay|None=None,lyrics_transform:LyricsTransform|None=None) -> Image.Image:
    """One preview/export compositor. Text reflows on every supported canvas."""
    dimensions=output_dimensions(aspect_ratio,resolution)
    if placement not in ('left','right'):raise ValueError('placement phải là left hoặc right')
    palette=palette or LyricPalette();validate_palette(palette)
    line=next((line for line in lines if line.start<=t<line.end),None)
    edit=_style_for_line(line_styles,line) if line else {}
    if aspect_ratio=='16:9' and edit.get('layout','cinematic')=='cinematic':
        return _draw_cinematic_legacy(t,lines,visual=visual,placement=placement,elapsed=elapsed,
                                      palette=palette,line_styles=line_styles,dimensions=dimensions,background_overlay=background_overlay,lyrics_transform=lyrics_transform)
    if line is None:return _native_background(visual,elapsed,dimensions,background_overlay)
    return _draw_native_layout(t,line,visual=visual,elapsed=elapsed,palette=palette,
                               edit=edit,dimensions=dimensions,placement=placement,background_overlay=background_overlay,lyrics_transform=lyrics_transform)


def lyrics_group_anchor(t,lines,*,placement='left',line_styles=None,aspect_ratio='16:9',**kwargs):
    line=next((line for line in lines if line.start<=t<line.end),None);edit=_style_for_line(line_styles,line) if line else {}
    legacy=aspect_ratio=='16:9' and edit.get('layout','cinematic')=='cinematic'
    return ((.31 if placement=='left' else .69) if legacy else .5,.55)


@lru_cache(maxsize=64)
def _settled_group_bounds(start,end,text,words,style_json,placement,aspect_ratio,resolution,font_mtime):
    # Measure the completed phrase so the selection box never jumps as sung
    # words reveal. Only a small tuple is retained in this cache.
    at=max(start,max((time for time,_ in words),default=start))+WORD_REVEAL_SECONDS+.01
    line=LyricLine(start,at+1.,text,list(words));edit=json.loads(style_json)
    dimensions=output_dimensions(aspect_ratio,resolution);width,height=dimensions
    if aspect_ratio=='16:9' and edit.get('layout','cinematic')=='cinematic':
        tiles=[]
        _draw_cinematic_legacy(at,[line],placement=placement,line_styles={f'{start:.3f}':edit},dimensions=dimensions,_tiles=tiles)
        box=tile_bounds(tiles)
    else:
        layer=_draw_native_layout(at,line,visual=None,elapsed=0.,palette=LyricPalette(),edit=edit,dimensions=dimensions,placement=placement,_foreground_only=True)
        box=layer.getchannel('A').getbbox()
        if box:box=(box[0],box[1],box[2]-box[0],box[3]-box[1])
    return (box[0]/width,box[1]/height,box[2]/width,box[3]/height) if box else None


def lyrics_group_bounds(t,lines,*,placement='left',palette=None,line_styles=None,aspect_ratio='16:9',resolution=None,lyrics_transform=None):
    line=next((line for line in lines if line.start<=t<line.end),None)
    if line is None:return None
    edit=_style_for_line(line_styles,line);font=edit.get('font_path','')
    if aspect_ratio=='16:9' and edit.get('layout','cinematic')=='cinematic' and _line_at(lines,t) is None:return None
    modified=Path(font).stat().st_mtime_ns if font and Path(font).is_file() else 0
    box=_settled_group_bounds(line.start,line.end,line.text,tuple(line.words),json.dumps(edit,sort_keys=True),placement,aspect_ratio,resolution,modified)
    return transform_box(box,lyrics_transform,lyrics_group_anchor(t,lines,placement=placement,line_styles=line_styles,aspect_ratio=aspect_ratio)) if box else None

def _read_exact(pipe, size:int) -> bytes:
    data=bytearray()
    while len(data)<size:
        chunk=pipe.read(size-len(data))
        if not chunk:break
        data.extend(chunk)
    return bytes(data)


def render_cinematic(audio:Path, lyrics_file:Path, output:Path,*, start:float,
                     seconds:float, fps:int=60, options:CinematicOptions|None=None,
                     progress:Callable[[float,str],None]|None=None) -> Path:
    opts=options or CinematicOptions()
    validate_palette(opts.palette)
    width,height=output_dimensions(opts.aspect_ratio,opts.resolution)
    if not (1<=fps<=120):raise ValueError('FPS phải trong khoảng 1–120')
    audio=Path(audio) if audio else None;lyrics_file=Path(lyrics_file) if lyrics_file else None
    output=Path(output)
    if opts.placement not in ('left','right'):raise ValueError('Sai vị trí typography')
    if not (seconds>0 and start>=0):raise ValueError('Khoảng thời gian không hợp lệ')
    if audio and not audio.is_file():raise FileNotFoundError('Thiếu audio')
    if opts.lyric_lines is None and (not lyrics_file or not lyrics_file.is_file()):raise FileNotFoundError('Thiếu file lyrics')
    if opts.visual and (not Path(opts.visual).is_file() or Path(opts.visual).suffix.lower() not in VALID_VISUALS):
        raise ValueError('Visual hỗ trợ ảnh JPG/PNG/WebP hoặc video MP4/MOV/WebM')
    from .auto_video import audio_duration
    raw_lines=(list(opts.lyric_lines) if opts.lyric_lines is not None else
               parse_lyrics(lyrics_file,audio_duration(audio)))
    bad_count=sum(_bad_lyric(line) for line in raw_lines)
    # If the user is rendering the full track, stop rather than silently
    # pushing a corrupted automatic transcript into a production video.
    if opts.lyric_lines is None and seconds>60 and bad_count>=3:
        raise ValueError(f'Lyrics có {bad_count} đoạn nhận diện lỗi. Hãy sửa LRC/SRT rồi render lại toàn bài.')
    # An edited project carries exact end times; LRC cannot represent them.
    # Do not reparse or heuristic-filter the user's already validated timeline.
    all_lines=raw_lines if opts.lyric_lines is not None else accepted_lines(raw_lines)
    output.parent.mkdir(parents=True,exist_ok=True)
    from .footage import frame_count
    total=frame_count(seconds,fps)
    source=Path(opts.visual) if opts.visual else None
    still=None; decoder=None; decoder_err=None;footage_reader=None
    if opts.footage and opts.footage.clips:
        from .footage import FootageReader
        footage_reader=FootageReader(opts.footage,width,height,fps,start,seconds)
        source=None
    if source and source.suffix.lower() not in MOVIES:
        with Image.open(source) as visual_image:still=visual_image.convert('RGB')
    elif source:
        # Decode input footage at exact video frame rate, loop if shorter than song.
        # User-supplied video never changes original audio of the song.
        decoder_err=tempfile.TemporaryFile()
        decoder=subprocess.Popen([ffmpeg_path(),'-hide_banner','-loglevel','error','-stream_loop','-1',
            '-i',str(source),'-an','-vf',f'fps={fps},scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}',
            '-pix_fmt','rgb24','-f','rawvideo','pipe:1'],stdout=subprocess.PIPE,stderr=decoder_err,**subproc_args())
    audio_inputs=(['-ss',f'{start:.6f}','-i',str(audio)] if audio and start<audio_duration(audio) else ['-f','lavfi','-i','anullsrc=r=48000:cl=stereo'])
    partial=output.with_name(output.stem+'.partial.mp4')
    with tempfile.TemporaryFile() as log:
        cmd=[ffmpeg_path(),'-hide_banner','-loglevel','error','-y',
            '-f','rawvideo','-vcodec','rawvideo','-s',f'{width}x{height}','-pix_fmt','rgb24','-r',str(fps),'-i','pipe:0',
            *audio_inputs,
            '-map','0:v:0','-map','1:a:0','-af','apad','-t',f'{seconds:.6f}','-c:v','libx264','-preset','veryfast','-crf',str(opts.quality),
            '-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart',str(partial)]
        encoder=subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=log,**subproc_args())
        try:
            for i in range(total):
                elapsed=i/fps
                bg=footage_reader.read() if footage_reader else still
                if decoder:
                    data=_read_exact(decoder.stdout,width*height*3)
                    if len(data)!=width*height*3:raise RuntimeError('Không đọc được video nền')
                    bg=Image.frombytes('RGB',(width,height),data)
                if opts.lyric_lines==[] and bg is not None:im=compose_overlay(_fit_image(bg,width,height,0),opts.background_overlay)
                else:im=draw_cinematic_frame(start+elapsed,all_lines,visual=bg,placement=opts.placement,elapsed=0. if footage_reader else elapsed,palette=opts.palette,
                        line_styles=opts.line_styles,aspect_ratio=opts.aspect_ratio,resolution=opts.resolution,background_overlay=opts.background_overlay,lyrics_transform=opts.lyrics_transform)
                encoder.stdin.write(im.tobytes())
                if progress and i%max(fps,1)==0:progress(i/total,f'{elapsed:.1f}/{seconds:.1f}s')
            encoder.stdin.close();rc=encoder.wait()
            if rc:
                log.seek(0);raise RuntimeError(log.read().decode('utf8','replace')[-1500:])
            partial.replace(output)
            if progress:progress(1.0,'Render xong video Cinematic Lyrics')
            return output
        except BaseException:
            try:encoder.stdin.close()
            except Exception:pass
            if encoder.poll() is None:encoder.kill();encoder.wait()
            partial.unlink(missing_ok=True)
            raise
        finally:
            if footage_reader:footage_reader.close()
            if decoder:
                if decoder.poll() is None:decoder.kill()
                decoder.wait()
                decoder.stdout.close()
            if decoder_err:decoder_err.close()
