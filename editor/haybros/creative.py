"""HAY Creative Motion Foundation v3.7.

Local, deterministic scene planning + layered ASS vector/typography rendering.
This is NOT a generative AI or a replacement for a full Scene Graph/GPU engine.
Text is always escaped; loaded plans are limited to approved enum selections and
validated against the current lyrics to avoid accidental wrong-scene renders.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

from .lyrics import LyricLine, ass_escape, ass_time
from .typography import typography_params

SCENE_DESIGNS = {
    'arch': 'Text on Arc · chữ theo đường cong',
    'impact': 'Impact · chữ đập theo nhịp',
    'balance': 'Balance · cán cân đồ họa',
    'split': 'Split Layout · chữ hai cột',
    'reveal': 'Mask Reveal · chữ lộ qua màn',
    'orbit': 'Orbit · ký tự xoay quanh tâm',
}
SYMBOLS = {
    'none': 'Không dùng biểu tượng',
    'heart': 'Trái tim hình học',
    'clock': 'Đồng hồ',
    'rain': 'Giọt mưa',
    'coin': 'Đồng xu',
    'star': 'Ngôi sao',
}
_SCENE_ORDER = ('arch', 'impact', 'split', 'reveal', 'orbit')


def _norm(s: str) -> str:
    return ' '.join(str(s).split()).casefold()


def lyrics_signature(lines: list[LyricLine]) -> str:
    data = [[round(float(ln.start), 2), round(float(ln.end), 2), _norm(ln.text)] for ln in lines]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode('utf-8')).hexdigest()


def semantic_hint(text: str) -> tuple[str | None, str]:
    """Small, transparent keyword hints; no claim of language-model comprehension."""
    s = _norm(text)
    if re.search(r'\b(tiền|money|cash|gold|đồng tiền|cân bằng|balance|weigh)\b', s):
        return 'balance', 'coin'
    if re.search(r'\b(tình yêu|trái tim|heart|love|yêu|thương)\b', s):
        return 'impact', 'heart'
    if re.search(r'\b(thời gian|đồng hồ|time|clock|giờ|phút)\b', s):
        return 'orbit', 'clock'
    if re.search(r'\b(mưa|rain|storm|giông)\b', s):
        return 'reveal', 'rain'
    if re.search(r'\b(ánh sao|ngôi sao|star|stars|ánh sáng)\b', s):
        return 'arch', 'star'
    return None, 'none'


def generate_scene_plan(lines: list[LyricLine], *, variation: bool = True) -> dict:
    scenes = []
    for idx, line in enumerate(lines):
        suggested, symbol = semantic_hint(line.text)
        # Strongest semantic hint wins. Other scenes alternate to avoid repeated layouts.
        layout = suggested or (_SCENE_ORDER[idx % len(_SCENE_ORDER)] if variation else 'impact')
        if not variation and suggested is None:
            symbol = 'none'
        scenes.append({'index': idx, 'start': round(line.start, 3), 'end': round(line.end, 3),
                       'text': line.text.replace('\\N', ' '), 'design': layout,
                       'symbol': symbol, 'approved': False})
    return {'format': 'HAY-Creative-ScenePlan', 'version': 1,
            'lyrics_signature': lyrics_signature(lines), 'scenes': scenes}


def validate_scene_plan(plan: Any, lines: list[LyricLine], *, require_approval: bool = True) -> list[dict]:
    if not isinstance(plan, dict) or plan.get('format') != 'HAY-Creative-ScenePlan' or plan.get('version') != 1:
        raise ValueError('Storyboard Creative không đúng định dạng hoặc phiên bản.')
    if plan.get('lyrics_signature') != lyrics_signature(lines):
        raise ValueError('Lyrics đã thay đổi sau khi tạo storyboard. Hãy tạo lại storyboard rồi duyệt.')
    scenes = plan.get('scenes')
    if not isinstance(scenes, list) or len(scenes) != len(lines):
        raise ValueError('Số cảnh trong storyboard không trùng số dòng lyrics.')
    for i, (s, line) in enumerate(zip(scenes, lines)):
        if not isinstance(s, dict) or s.get('index') != i or _norm(s.get('text', '')) != _norm(line.text.replace('\\N',' ')):
            raise ValueError(f'Storyboard có cảnh sai vị trí hoặc sai lời hát: {i + 1}.')
        if s.get('design') not in SCENE_DESIGNS or s.get('symbol') not in SYMBOLS:
            raise ValueError(f'Cảnh {i + 1} có hiệu ứng hoặc hình minh họa không hỗ trợ.')
        if require_approval and s.get('approved') is not True:
            raise ValueError(f'Cảnh {i + 1} chưa duyệt trong Creative Storyboard.')
    return scenes


def read_scene_plan(path: Path, lines: list[LyricLine], *, require_approval: bool = True) -> dict:
    plan = json.loads(path.read_text(encoding='utf-8-sig'))
    validate_scene_plan(plan, lines, require_approval=require_approval)
    return plan


def save_scene_plan(path: Path, plan: dict, lines: list[LyricLine]) -> None:
    validate_scene_plan(plan, lines, require_approval=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def _ass_color(hex_rgb: str) -> str:
    c = hex_rgb.strip('#')
    return f'&H{c[4:6]}{c[2:4]}{c[0:2]}&'


def _event(layer: int, a: float, b: float, tag: str, payload: str, *, raw: bool = False) -> str:
    if b - a < 0.015:
        return ''
    contents = payload if raw else ass_escape(payload)
    return f'Dialogue: {layer},{ass_time(a)},{ass_time(b)},Creative,,0,0,0,,{{{tag}}}{contents}\n'


def _path(points: list[tuple[float, float]], close: bool = True) -> str:
    if not points:
        return ''
    s = f'm {round(points[0][0])} {round(points[0][1])}'
    s += ''.join(f' l {round(x)} {round(y)}' for x, y in points[1:])
    if close:
        s += f' l {round(points[0][0])} {round(points[0][1])}'
    return s


def _shape(layer: int, a: float, b: float, points: list[tuple[float, float]], color: str,
           *, alpha: int = 0, fade: int = 150, move: tuple[float, float, float, float] | None = None) -> str:
    ass_colour = color if re.fullmatch(r'&H[0-9a-fA-F]{6}&', color) else _ass_color(color)
    tag = rf'\an7\pos(0,0)\p1\bord0\shad0\1c{ass_colour}\1a&H{max(0,min(255,alpha)):02X}&'
    if move:
        x0,y0,x1,y1 = move
        tag = tag.replace(r'\pos(0,0)',rf'\move({int(x0)},{int(y0)},{int(x1)},{int(y1)})')
    tag += rf'\fad({min(fade,int((b-a)*330))},{min(fade,int((b-a)*330))})'
    return _event(layer,a,b,tag,_path(points),raw=True)


def _rect(x: float, y: float, width: float, height: float) -> list[tuple[float, float]]:
    return [(x,y),(x+width,y),(x+width,y+height),(x,y+height)]


def _symbol_lines(symbol: str, cx: float, cy: float, r: float) -> list[list[tuple[float,float]]]:
    if symbol == 'heart':
        # Stylised polygon heart, scaled in logical coordinates.
        p=[(-1,-.25),(-.87,-.75),(-.5,-1),(-.07,-.7),(0,-.5),(.07,-.7),(.5,-1),(.87,-.75),(1,-.25),(.65,.32),(0,1),(-.65,.32)]
        return [[(cx+x*r,cy+y*r) for x,y in p]]
    if symbol == 'coin':
        return [[(cx+math.cos(k*math.tau/18)*r,cy+math.sin(k*math.tau/18)*r) for k in range(18)]]
    if symbol == 'star':
        return [[(cx+math.cos(k*math.pi/5-math.pi/2)*(r if k%2==0 else r*.42),
                  cy+math.sin(k*math.pi/5-math.pi/2)*(r if k%2==0 else r*.42)) for k in range(10)]]
    if symbol == 'clock':
        points=[(cx+math.cos(k*math.tau/20)*r,cy+math.sin(k*math.tau/20)*r) for k in range(20)]
        return [points,[(cx-r*.14,cy),(cx,cy-r*.57),(cx+r*.13,cy),(cx,cy+r*.05)]]
    if symbol == 'rain':
        return [[(cx-r*.28,cy),(cx,cy-r),(cx+r*.3,cy),(cx+r*.19,cy+r*.49),(cx,cy+r*.7),(cx-r*.19,cy+r*.49)]]
    return []


def _graphemes(text: str) -> list[str]:
    import unicodedata
    out = []
    for c in unicodedata.normalize('NFC',text):
        if out and unicodedata.combining(c):
            out[-1] += c
        else:
            out.append(c)
    return out


def _words(line: LyricLine) -> list[tuple[float,float,str]]:
    from .motion import _words as legacy_words
    return legacy_words(line)


def _draw_arc(line: LyricLine, width: int, height: int, center_x: int, center_y: int,
              fs: int, fg: str, accent: str, intensity: float) -> str:
    """Position/angle each grapheme along a curved baseline; cap count for safety."""
    chars = _graphemes(' '.join(line.text.replace('\\N',' ').split()))[:48]
    if not chars: return ''
    max_width=width*.75
    char_w=min(fs*.64, max_width/max(len(chars),1))
    radius=max(width*.24,fs*4.5)
    total_angle=min(1.92,max(0.2,len(chars)*char_w/radius))
    # Arc length must have enough space for actual characters, not just their centres.
    fs=min(fs, max(35, round(radius*total_angle/max(1,len(chars))/.65)))
    a,b=line.start,line.end
    pieces=[]
    for i,ch in enumerate(chars):
        if ch==' ': continue
        u=(i-(len(chars)-1)/2)/max(1,len(chars)-1)
        angle=u*total_angle
        px=center_x+math.sin(angle)*radius
        py=center_y+radius*(1-math.cos(angle))-.10*radius
        if not (width*.09 <= px <= width*.91 and height*.13 <= py <= height*.87): continue
        ms=min(260,round((b-a)*1000*.18))
        offset=round((i/max(len(chars),1))*min(280, (b-a)*1000*.26))
        end_ms=max(offset+80,round((b-a)*1000))
        tag=(rf'\an5\move({int(px)},{int(py+fs*.9)},{int(px)},{int(py)},{offset},{min(end_ms,offset+ms)})'
             rf'\frz{round(-angle*180/math.pi,1)}\fs{fs}\1c{fg if i%5 else accent}'
             rf'\fscx{round(75-intensity*8)}\fscy{round(75-intensity*8)}'
             rf'\t({offset},{min(end_ms,offset+ms)},\fscx100\fscy100)\fad({min(100,int((b-a)*200))},110)')
        pieces.append(_event(3,a,b,tag,ch))
    return ''.join(pieces)


def _draw_impact(line:LyricLine, cx:int, cy:int, w:int, h:int, fs:int,
                 fg:str, accent:str, intensity:float) -> str:
    parts=[]
    a,b=line.start,line.end
    r=max(60,round(fs*(1.0+intensity*.4)))
    for i in range(8):
        angle=i*math.pi/4
        x=cx+math.cos(angle)*r*1.85; y=cy+math.sin(angle)*r*1.85
        # shard polygon is vector, not a unicode decorative glyph.
        parts.append(_shape(0,a,b,[(x,y),(x+math.cos(angle)*r*.57,y+math.sin(angle)*r*.57),
                                       (x-math.sin(angle)*r*.10,y+math.cos(angle)*r*.10)],
                            accent,alpha=125,fade=90))
    words=_words(line)
    for j,(start,end,word) in enumerate(words):
        if len(words)>4:
            # Too many words: restrict to central safe region using reduced size.
            size=max(32,round(fs*.74))
        else:
            size=min(190,round(fs*1.12))
        ang=round(((-1)**j)*(4+intensity*13),1)
        dur=max(80,round((end-start)*1000))
        size=min(size, max(40,round(w*.72/max(1,len(word)*.60))))
        tag=(rf'\an5\pos({cx},{cy})\fs{size}\frz{ang}\1c{accent if j%3==1 else fg}'
             rf'\fscx{round(55-intensity*14)}\fscy{round(55-intensity*14)}'
             rf'\t(0,{min(dur,180)},\frz0\fscx{round(118+intensity*14)}\fscy{round(118+intensity*14)})'
             rf'\t({min(dur,180)},{min(dur,360)},\fscx100\fscy100)\fad(40,{min(100,dur//3)})')
        parts.append(_event(3,start,end,tag,word))
    return ''.join(parts)


def _draw_balance(line:LyricLine, cx:int,cy:int,w:int,h:int,fs:int,fg:str,accent:str) -> str:
    a,b=line.start,line.end
    span=min(w*.58,fs*9)
    beam_y=cy - fs*1.1
    base_y=cy+fs*.63
    parts=[]
    # beam and stand assembled from vector silhouettes. The load is deliberately asymmetric.
    parts.append(_shape(0,a,b,_rect(cx-5,beam_y-6,10,base_y-beam_y+11),accent,alpha=40))
    parts.append(_shape(1,a,b,[(cx-span*.46,beam_y+span*.06),(cx+span*.46,beam_y-span*.06),
                               (cx+span*.46,beam_y-span*.06+7),(cx-span*.46,beam_y+span*.06+7)],fg,alpha=12))
    for sign in (-1,1):
        px=cx+sign*span*.42
        py=beam_y-sign*span*.055
        parts.append(_shape(0,a,b,_rect(px-3,py,6,fs*.72),fg,alpha=105))
        parts.append(_shape(0,a,b,[(px-fs*.54,py+fs*.72),(px+fs*.54,py+fs*.72),
                                    (px+fs*.40,py+fs*.87),(px-fs*.40,py+fs*.87)],accent,alpha=80))
    words=_words(line)
    if words:
        mid=max(1,len(words)//2)
        left=' '.join(t for _,_,t in words[:mid]); right=' '.join(t for _,_,t in words[mid:])
        for sign, txt in [(-1,left),(1,right or left)]:
            if not txt: continue
            text_fs=max(28,min(round(fs*.93),round(w*.32/max(1,len(txt)*.50))))
            px=cx+sign*span*.42; py=beam_y+fs*1.35
            parts.append(_event(3,a,b,rf'\an5\pos({round(px)},{round(py)})\fs{text_fs}\1c{fg}\fad(200,180)',txt))
    return ''.join(parts)


def _draw_split(line:LyricLine,cx:int,cy:int,w:int,h:int,fs:int,fg:str,accent:str) -> str:
    words=_words(line); a,b=line.start,line.end
    split=max(1,(len(words)+1)//2)
    pairs=[(' '.join(t for _,_,t in words[:split]),-1),(' '.join(t for _,_,t in words[split:]),1)]
    parts=[]
    parts.append(_shape(0,a,b,_rect(cx-4,cy-fs*1.15,8,fs*2.3),accent,alpha=60,fade=160))
    for j,(txt,sgn) in enumerate(pairs):
        if not txt: continue
        max_text_w=w*.32
        size=max(28,min(fs,round(max_text_w/max(len(txt)*.57,1))))
        x=round(cx+sgn*w*.22)
        from_x=round(x+sgn*w*.14)
        parts.append(_event(3,a,b,(rf'\an5\move({from_x},{cy},{x},{cy},0,350)'
                     rf'\fs{size}\1c{fg if j==0 else accent}\frz{sgn*4}'
                     rf'\fad(160,150)'),txt))
    return ''.join(parts)


def _draw_reveal(line:LyricLine,cx:int,cy:int,w:int,h:int,fs:int,fg:str,accent:str,intensity:float) -> str:
    a,b=line.start,line.end
    dur=max(140,round((b-a)*1000))
    words=_words(line)
    maxwords=5
    txt=' '.join(word for _,_,word in words[:maxwords])
    if len(words)>maxwords: txt+='…'
    size=max(28,min(fs,round(w*.72/max(1,len(txt)*.56))))
    x0=round(cx-w*.37); x1=round(cx+w*.37)
    y0=round(cy-size*.95); y1=round(cy+size*.95)
    parts=[_shape(1,a,b,_rect(x0,cy+size*.67,x1-x0,max(4,fs*.06)),accent,alpha=65)]
    tag=(rf'\an5\pos({cx},{cy})\fs{size}\1c{fg}\clip({x0},{y0},{x0+1},{y1})'
         rf'\t(0,{min(dur,round(450+intensity*200))},\clip({x0},{y0},{x1},{y1}))'
         rf'\fad(0,{min(250,dur//4)})')
    parts.append(_event(3,a,b,tag,txt))
    return ''.join(parts)


def _draw_orbit(line:LyricLine,cx:int,cy:int,w:int,h:int,fs:int,fg:str,accent:str) -> str:
    a,b=line.start,line.end
    radius=min(w*.23,h*.16,fs*3.4)
    parts=[]
    for k in range(26):
        ang=k*math.tau/26
        x=cx+math.cos(ang)*radius;y=cy+math.sin(ang)*radius
        parts.append(_shape(0,a,b,[(x,y),(x+2,y),(x+1,y+2)],accent,alpha=140,fade=80))
    words=_words(line)
    if len(words)>10: words=words[:10]
    for j,(start,end,word) in enumerate(words):
        ang=((j+.2)/max(1,len(words)))*math.tau-math.pi/2
        x=round(cx+math.cos(ang)*radius*.92)
        y=round(cy+math.sin(ang)*radius*.92)
        size=max(26,min(round(fs*.77),round(w*.36/max(1,len(word)*.56))))
        tag=(rf'\an5\move({x+round(math.cos(ang)*fs)},{y+round(math.sin(ang)*fs)},{x},{y},0,240)'
             rf'\fs{size}\1c{fg if j%2 else accent}\frz{round(math.degrees(ang)/4)}\fad(65,100)')
        parts.append(_event(3,start,end,tag,word))
    return ''.join(parts)


def creative_motion_ass_script(lines: list[LyricLine], opt, *, play_res: tuple[int,int],
                               plan: dict | None = None) -> str:
    """Render ASS motion for one user-selected Creative Kinetic style, 16:9 or 9:16."""
    if plan is None:
        plan = generate_scene_plan(lines, variation=bool(getattr(opt,'motion_variation',True)))
        scenes = validate_scene_plan(plan,lines,require_approval=False)
    else:
        scenes=validate_scene_plan(plan,lines,require_approval=True)
    w,h=play_res
    tp=typography_params(opt,canvas=play_res)
    intensity=max(0.0,min(1.0,float(getattr(opt,'motion_intensity',65))/100))
    fg=_ass_color(tp['primary']);accent=_ass_color(tp['accent'])
    panel=tp['outline']
    fs=max(70,min(260,round(max(tp['size']*1.9, w*(.125 if h>w else .105)))))
    cx=max(round(w*.15),min(round(w*.85),tp['x']))
    cy=max(round(h*.18),min(round(h*.78),tp['y']))
    name=tp['font'].replace(',',' ').replace('{','').replace('}','').replace('\n',' ').strip()
    hdr=f'''[Script Info]\nTitle: HAY Creative Motion Studio 3.7 - local\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Creative,{name},{fs},{fg},{accent},{_ass_color(panel)},&H80000000,-1,0,0,0,100,100,0,0,1,3,1,5,20,20,0,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'''
    result=[hdr]
    for s,ln in zip(scenes,lines):
        if ln.end-ln.start<.04 or not ln.text.strip(): continue
        design=s['design'];symbol=s['symbol']
        a,b=ln.start,ln.end
        # Decorative backplate, deliberately occupies little safe space.
        if design in {'impact','split','reveal'}:
            result.append(_shape(0,a,b,_rect(w*.095,cy-fs*1.25,w*.81,fs*2.5),panel,alpha=160,fade=140))
        if symbol!='none':
            scale=min(fs*.54,w*.065)
            ico_x=min(w*.89,max(w*.11,cx+(w*.32 if design!='balance' else 0)))
            ico_y=max(h*.14,min(h*.80,cy-fs*1.35))
            for coords in _symbol_lines(symbol,ico_x,ico_y,scale):
                result.append(_shape(1,a,b,coords,tp['accent'],alpha=105,fade=120))
        if design=='arch':
            result.append(_draw_arc(ln,w,h,cx,cy,fs,fg,accent,intensity))
        elif design=='impact':
            result.append(_draw_impact(ln,cx,cy,w,h,fs,fg,accent,intensity))
        elif design=='balance':
            result.append(_draw_balance(ln,cx,cy,w,h,fs,fg,accent))
        elif design=='split':
            result.append(_draw_split(ln,cx,cy,w,h,fs,fg,accent))
        elif design=='reveal':
            result.append(_draw_reveal(ln,cx,cy,w,h,fs,fg,accent,intensity))
        elif design=='orbit':
            result.append(_draw_orbit(ln,cx,cy,w,h,fs,fg,accent))
    return ''.join(result)
