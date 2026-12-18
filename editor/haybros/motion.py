"""HAY Lyrics Motion V3.6 - offline, deterministic ASS motion styles.

Preserves v3.4 classic renderer unless a new typography preset is selected.
ASS is generated per event and evaluated by local FFmpeg/libass, no external APIs.
"""
from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path

from .lyrics import LyricLine, ass_escape, ass_time
from .typography import typography_params, transform_text

MOTION_STYLES = ("classic", "kinetic", "cinematic", "motion", "tiktok", "creative")


def _words(line: LyricLine) -> list[tuple[float, float, str]]:
    """Enhanced-LRC gets real timings. For plain LRC/SRT approximate, never claim word accuracy."""
    valid = [(float(t), s.strip()) for t, s in line.words if s.strip()]
    if valid:
        result = []
        for i, (start, word) in enumerate(valid):
            end = valid[i + 1][0] if i + 1 < len(valid) else line.end
            start = max(line.start, min(start, line.end))
            end = max(start + 0.02, min(line.end, end))
            if start < line.end:
                result.append((start, end, word))
        return result
    tokens = re.findall(r'\S+', line.text.replace('\\N', ' '))
    if not tokens:
        return []
    slot = max(0.03, line.end - line.start) / len(tokens)
    return [(line.start+i*slot, min(line.end, line.start+(i+1)*slot), s) for i,s in enumerate(tokens)]


def _color(hexrgb: str) -> str:
    r,g,b = hexrgb[0:2],hexrgb[2:4],hexrgb[4:6]
    return f'&H{b}{g}{r}&'


def _event(layer: int, start: float, end: float, prefix: str, text: str) -> str:
    if end <= start:
        return ''
    return f'Dialogue: {layer},{ass_time(start)},{ass_time(end)},Lyrics,,0,0,0,,{prefix}{ass_escape(text)}\n'


def _event_raw(layer:int, start:float, end:float, prefix:str, payload:str) -> str:
    # payload contains validated libass karaoke commands, cannot be passed through ass_escape.
    if end <= start: return ''
    return f'Dialogue: {layer},{ass_time(start)},{ass_time(end)},Lyrics,,0,0,0,,{prefix}{payload}\n'


def _phrase_word_spans(line:LyricLine, *, portrait:bool, fs:int, width:int):
    words=_words(line)
    # Use a conservative width estimate for VNI diacritics and system font fallback.
    maxchars=max(8, round((width*(.72 if portrait else .79)) / max(fs*.61,1)))
    maxwords=4 if portrait else 8
    chunks=[]; current=[]; n=0
    for start,end,word in words:
        cost=len(word)+1
        if current and (len(current)>=maxwords or n+cost>maxchars):
            chunks.append((current[0][0],current[-1][1],current));current=[];n=0
        current.append((start,end,word));n+=cost
    if current: chunks.append((current[0][0],current[-1][1],current))
    return chunks


def _phrase_spans(line:LyricLine, *, portrait:bool, fs:int, width:int):
    return [(a,b,' '.join(word for _,_,word in group)) for a,b,group in
            _phrase_word_spans(line, portrait=portrait, fs=fs, width=width)]


def motion_ass_script(lines: list[LyricLine], opt, *, play_res: tuple[int, int], scene_plan: dict | None = None) -> str:
    """Render 4 distinct motion modes with bounded user intensity and reproducible variations."""
    style = opt.motion_style
    if style not in MOTION_STYLES:
        raise ValueError('Unknown motion style')
    if style == 'creative':
        from .creative import creative_motion_ass_script
        return creative_motion_ass_script(lines, opt, play_res=play_res, plan=scene_plan)
    if style == 'classic' and getattr(opt,'typography_preset','original') == 'original':
        raise ValueError('Legacy classic must use original write_ass renderer')
    level = max(0, min(100, int(opt.motion_intensity))) / 100.0
    variation = bool(opt.motion_variation)
    w, h = play_res
    t = typography_params(opt,canvas=play_res)
    look = t['look']
    portrait = t['portrait']
    x,y,fs=t['x'],t['y'],t['size']
    if style == 'tiktok': fs = max(22,min(170,round(fs * 1.12)))
    safe_font = t['font'].replace(',', ' ').replace('\n', ' ').replace('{','').replace('}','').strip()
    fg=_color(t['primary'])
    secondary=_color(t['accent'])
    outline=_color(t['outline'])
    if look.label.startswith('Original'):
        if style == 'tiktok':
            fg=_color(t['primary']) if getattr(opt,'typography_color','').strip() else _color('FFD04C')
            secondary=_color(t['accent']) if getattr(opt,'typography_accent','').strip() else _color('FFE66B')
        if style == 'cinematic': fg=_color('FFF4E8')
        if style == 'motion': fg,outline=_color('FFF5E6'),_color('571D37')
    border = look.border if getattr(opt,'typography_preset','original')!='original' else (5 if style=='tiktok' else 3 if style in ('kinetic','motion') else 2)
    shad=look.shadow
    bold=-1 if look.bold else 0
    italic=-1 if look.italic else 0
    bstyle=3 if look.boxed else 1
    spacing=look.spacing
    blur=look.blur
    # Never let styled text fill the unsafe edges of social video layouts.
    safex = int(w*(.09 if portrait else .065))
    safe_low, safe_high = int(h*.13), int(h*(.80 if portrait else .88))
    y=max(safe_low,min(safe_high,y))
    extra=(rf'\blur{blur:.1f}' if blur else '')
    header = f'''[Script Info]
Title: HAYBros Offline Lyrics Motion
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Lyrics,{safe_font},{fs},{fg},{secondary},{outline},&H80000000,{bold},{italic},0,0,100,100,{spacing},0,{bstyle},{border},{shad},5,36,36,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    result = [header]
    for idx,line in enumerate(lines):
        if line.end <= line.start:
            continue
        text = transform_text(line.text.replace('\\N',' ').strip(),look)
        if not text:
            continue
        rng = int.from_bytes(hashlib.sha256(f'{idx}:{text}'.encode('utf-8')).digest()[:4],'little')
        shape = (rng % 5) if variation else 0
        y_variation = int((shape-2) * (11 if portrait else 7) * level) if variation else 0
        px,py=x, max(safe_low,min(safe_high,y+y_variation))
        dur_ms = max(90,round((line.end-line.start)*1000))
        if style == 'classic' and not look.highlight:
            # New typography look on old, steady line timing. Default classic stays 3.4 renderer.
            chunks=_phrase_spans(line, portrait=portrait, fs=fs, width=w)
            for a,b,txt in chunks:
                prefix=(rf'{{\an5\pos({x},{y}){extra}\fad(120,120)}}')
                result.append(_event(0,a,b,prefix,transform_text(txt,look)))
            continue
        if look.highlight:
            # Whole line stays legible while actual timed words sweep to accent colour.
            # ASS karaoke uses the source Enhanced LRC timings (fallback: estimated segments).
            for a,b,word_group in _phrase_word_spans(line,portrait=portrait,fs=fs,width=w):
                if not word_group: continue
                words_text=''.join(rf'{{\k{max(1,int(round((end-start)*100)))}}}' + ass_escape(transform_text(word,look)) + (' ' if n<len(word_group)-1 else '') for n,(start,end,word) in enumerate(word_group))
                # primary/secondary styling in karaoke: current syllable accent; remaining muted.
                entry=(rf'\fscx94\fscy94\t(0,160,\fscx100\fscy100)' if style in ('kinetic','tiktok') else '')
                head=rf'{{\an5\pos({x},{y})\1c{secondary}\2c{fg}{extra}{entry}\fad(65,90)}}'
                result.append(_event_raw(0,a,b,head,words_text))
            continue
        if style == 'cinematic':
            spans_cinematic=_phrase_spans(line,portrait=portrait,fs=fs,width=w)
            for a,b,phrase in spans_cinematic:
                local_dur=max(100,round((b-a)*1000))
                start_scale=96 + int(2*level)
                ending_scale=100 + int(7*level)
                fade_in=min(420,local_dur//4)
                fade_out=min(420,local_dur//4)
                prefix=(rf'{{\an5\pos({px},{py})\fscx{start_scale}\fscy{start_scale}'
                        rf'{extra}\fad({fade_in},{fade_out})'
                        rf'\t(0,{local_dur},\fscx{ending_scale}\fscy{ending_scale}\blur0.25)}}')
                result.append(_event(0,a,b,prefix,transform_text(phrase,look)))
            continue
        spans = _words(line)
        for j,(start,end,word) in enumerate(spans):
            if end <= start:
                continue
            local_ms = max(60,round((end-start)*1000))
            power = max(.1,level)
            shift = int((18+27*power) * ((j+shape)%3-1))
            bx = round(max(safex,min(w-safex,px+shift)))
            by = round(max(safe_low,min(safe_high,py+(j%2*2-1)*8*power)))
            rise = min(170,round(local_ms*.32))
            exit_ms = min(170,round(local_ms*.38))
            if style=='kinetic':
                sc = round(60-24*level)
                peak = round(104+25*level)
                angle = round(((-1)**(j+shape))*(5+19*level))
                prefix=(rf'{{\an5\pos({bx},{by})\frz{angle}\fscx{sc}\fscy{sc}'
                        rf'\t(0,{rise},\frz0\fscx{peak}\fscy{peak})'
                        rf'\t({rise},{min(local_ms,rise+160)},\fscx100\fscy100)'
                        rf'{extra}\fad(35,{exit_ms})}}')
                result.append(_event(1,start,end,prefix,transform_text(word,look)))
            elif style=='motion':
                begin_x = round(bx+((-1)**(j+shape))*(22+75*level))
                glow = rf'{{\an5\move({begin_x},{by+12},{bx},{by},0,{rise})\blur8\bord{8+int(level*7)}\3c{_color("B64683")}\1a&HFF&\fad(30,{exit_ms})}}'
                prefix=(rf'{{\an5\move({begin_x},{by+12},{bx},{by},0,{rise})'
                        rf'\blur{1.0+level:.1f}\fscx{94-int(level*14)}\fscy{94-int(level*14)}'
                        rf'\t(0,{rise},\blur0\fscx105\fscy105)'
                        rf'\t({rise},{min(local_ms,rise+160)},\fscx100\fscy100)'
                        rf'\fad(30,{exit_ms})}}')
                result.append(_event(0,start,end,glow,transform_text(word,look)))
                result.append(_event(1,start,end,prefix,transform_text(word,look)))
            elif style=='tiktok':
                bx = round(w*.50) if portrait else px
                by = y if getattr(opt,'typography_placement','auto') != 'auto' else (round(h*.57) if portrait else py)
                peak=round(112+24*level)
                prefix=(rf'{{\an5\pos({bx},{by})\1c{secondary}\bord{border}'
                        rf'\fscx{round(66-14*level)}\fscy{round(66-14*level)}'
                        rf'\t(0,{rise},\fscx{peak}\fscy{peak})'
                        rf'\t({rise},{min(local_ms,rise+120)},\fscx100\fscy100)'
                        rf'{extra}\fad(20,{min(90,exit_ms)})}}')
                result.append(_event(1,start,end,prefix,transform_text(word,look)))
    return ''.join(result)


def write_motion_ass(path: Path, lines: list[LyricLine], opt, play_res: tuple[int,int], scene_plan: dict | None = None):
    path.write_text(motion_ass_script(lines,opt,play_res=play_res,scene_plan=scene_plan),encoding='utf-8-sig')
