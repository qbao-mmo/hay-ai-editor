"""HAY Creative Kinetic Studio v3.10 — standalone scene-graph motion compositor.

No lyric overlay, static background reel, web API, or network access.  The
renderer paints typography, vector assets, camera/scene motion together on a
shared canvas, writes frames to local ffmpeg, and muxes the original audio.

The builtin art director is DETERMINISTIC RULE-BASED, not generative AI.
A local ASR / local GGUF art director can feed this schema separately; the
renderer does not silently claim to understand metaphor or fabricate lyrics.
"""
from __future__ import annotations
import json, math, random, hashlib, os, shutil, subprocess
from dataclasses import dataclass, asdict
from functools import lru_cache
from pathlib import Path
from typing import Callable
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from .core import ffmpeg_path, ffmpeg_info, subproc_args
from .lyrics import LyricLine

PALETTES = {
    'ink': {'bg':'#171717', 'bg2':'#E9E0D0', 'text':'#EEE6D6','accent':'#C9433F', 'accent2':'#C8A46B'},
    'paper': {'bg':'#E5D8BB','bg2':'#6B2535', 'text':'#191717','accent':'#A23943','accent2':'#98734C'},
    'scarlet': {'bg':'#A52E33','bg2':'#171619','text':'#F0E3D0','accent':'#181618','accent2':'#E5BB8C'},
}
SCENE_TYPES = ('impact','curve','balance','hourglass','orbit','stairs','silhouette','split')
SCENE_LABELS = {'impact':'IMPACT · Typography khổng lồ','curve':'TYPE ON PATH · Chữ chạy trên đường cong',
                'balance':'BALANCE · Chữ tương tác với chiếc cân','hourglass':'TIME · Đồng hồ cát và chữ rơi',
                'orbit':'ORBIT · Vòng xoay ký tự','stairs':'STAIRS · Chữ hình bậc thang',
                'silhouette':'SILHOUETTE · Người đi qua typography','split':'SPLIT · Cắt lớp & bố cục đối xứng'}
KEYWORDS = {
 'balance':('price','gold','weight','money','rich','cost','weigh','heavy','light','tiền','giá','nặng','nhẹ','cân'),
 'hourglass':('time','hour','end','wait','die','gone','moment','giờ','thời gian','chết','chờ','hết'),
 'silhouette':('walk','run','chase','move','escape','go','road','đi','chạy','đường','bước'),
 'orbit':('world','circle','round','spin','dream','sky','planet','thế giới','quay','tròn','mơ'),
 'curve':('wave','flow','dance','wind','river','rain','sóng','gió','mưa','trôi','nhảy'),
}

@dataclass
class Scene:
    id: str
    start: float
    end: float
    text: str
    design: str
    approved: bool = False
    palette: str = 'ink'
    # Word offsets in absolute seconds, preserving enhanced LRC timestamps.
    words: list[tuple[float,str]] | None = None


def _sanitize_text(s:str) -> str:
    return ' '.join(s.replace('\\N',' ').replace('\n',' ').split())


def plan_from_lyrics(lines:list[LyricLine], duration:float, *, palette='ink', max_seconds=0.0) -> dict:
    if palette not in PALETTES: raise ValueError('Palette không được hỗ trợ')
    if not lines or duration <= 0: raise ValueError('Cần lyrics có timestamp và audio hợp lệ')
    cap = min(float(duration),float(max_seconds)) if max_seconds else duration
    scenes=[]
    used=[]
    for i,line in enumerate(lines):
        if line.start >= cap: break
        txt=_sanitize_text(line.text)
        if not txt: continue
        start=max(0.0, float(line.start));end=min(cap,float(line.end))
        if end-start<.08: continue
        scores={k:sum(1 for w in keys if w in txt.casefold()) for k,keys in KEYWORDS.items()}
        candidate=max(scores, key=scores.get) if any(scores.values()) else None
        # Avoid repetition even if one keyword repeats in a chorus.
        if not candidate or (used and used[-1] == candidate):
            opts=[x for x in SCENE_TYPES if x not in used[-2:]]
            candidate=opts[(i*5+len(txt))%len(opts)]
        used.append(candidate)
        scene_words=[]
        for ts,word in line.words:
            if word.strip():scene_words.append([round(max(start,float(ts)),3),word.strip()])
        scenes.append(Scene(f'KC-{len(scenes)+1:03}',round(start,3),round(end,3),txt,candidate,False,palette,scene_words).__dict__)
    if not scenes:raise ValueError('Không có dòng lyrics trong khoảng thời gian chọn')
    return {'schema':'hay.kinetic.scenegraph','version':1,'aspect':'16:9','palette':palette,
            'duration':round(cap,3),'scenes':scenes,'renderer':'native-local-type-and-vector'}


def validate_plan(plan:dict) -> None:
    if plan.get('schema')!='hay.kinetic.scenegraph':raise ValueError('Sai schema storyboard')
    if plan.get('aspect') not in ('16:9','9:16'):raise ValueError('Sai tỷ lệ')
    if plan.get('palette') not in PALETTES:raise ValueError('Sai art palette')
    if not plan.get('scenes'):raise ValueError('Storyboard trống')
    for s in plan['scenes']:
        if s['design'] not in SCENE_TYPES: raise ValueError('Kiểu cảnh không hợp lệ')
        if float(s['end']) <= float(s['start']):raise ValueError('Timeline không hợp lệ')
        if not _sanitize_text(s['text']):raise ValueError('Một cảnh thiếu lyrics')


def save_plan(plan:dict,path:Path)->Path:
    validate_plan(plan)
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding='utf-8')
    return path


def load_plan(path:Path)->dict:
    plan=json.loads(Path(path).read_text(encoding='utf-8'))
    for scene in plan.get('scenes',[]):
        if scene.get('design')=='type_lab':
            scene['design']='impact'  # Retired M05: explicit migration to a supported scene.
        scene.pop('typography_mode',None)
    validate_plan(plan);return plan


def _font_candidates(bold=True):
    env=os.environ.get('HAY_KINETIC_FONT','')
    return [env,
       '/System/Library/Fonts/Supplemental/Arial Bold.ttf' if bold else '/System/Library/Fonts/Supplemental/Arial.ttf',
       '/System/Library/Fonts/Supplemental/Helvetica Neue.ttc',
       '/Library/Fonts/Arial Bold.ttf',
       '/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf' if bold else '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
       '/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf',
       '/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf',
    ]


@lru_cache(maxsize=100)
def font(size:int,bold=True):
    for name in _font_candidates(bold):
        if name and Path(name).is_file():
            try:return ImageFont.truetype(name,max(8,int(size)))
            except OSError:pass
    return ImageFont.load_default()


def color(s):
    s=s.lstrip('#');return tuple(int(s[i:i+2],16) for i in (0,2,4))


def lerp(a,b,t):return a+(b-a)*t

def ease(x):
    x=max(0,min(1,x));return x*x*(3-2*x)


def clamp(x,a,b):return max(a,min(b,x))


def bounding(draw,text,f):
    b=draw.textbbox((0,0),text,font=f,stroke_width=0);return b[2]-b[0],b[3]-b[1]


def fit_font(draw,text,max_w,max_h,prefer, min_size=12):
    size=max(min_size,int(prefer));text=text or ' '
    while size>min_size:
        f=font(size)
        w,h=bounding(draw,text,f)
        if w<=max_w and h<=max_h:return f
        size=int(size*.91)
        if size==int(size/.91):size-=1
    return font(min_size)


def _safe_draw_text(im,text,x,y,sz,fill,*,anchor='mm',angle=0,stroke=0,stroke_fill=None,max_w=None):
    """Draw a small text sprite rather than rotating a full-frame transparent image.

    The original implementation allocated and rotated a 960x540/1920x1080
    RGBA canvas FOR EVERY LETTER.  On a 16-GB Mac this caused huge memory
    churn and sluggish render for curved typography.  A tight glyph sprite
    is cropped to its actual content and composited at the requested anchor.
    """
    if not text:return
    W,H=im.size
    f=fit_font(ImageDraw.Draw(im),text,max_w or W*.89,H*.24,sz)
    # Determine a tight drawing region, with extra room for the outline.
    measure=ImageDraw.Draw(Image.new('RGBA',(1,1)))
    try: bb=measure.textbbox((0,0),text,font=f,anchor=anchor,stroke_width=stroke)
    except ValueError:bb=measure.textbbox((0,0),text,font=f,stroke_width=stroke)
    pad=max(4,stroke+3)
    ww=max(1,bb[2]-bb[0]+pad*2);hh=max(1,bb[3]-bb[1]+pad*2)
    sprite=Image.new('RGBA',(ww,hh),(0,0,0,0))
    sd=ImageDraw.Draw(sprite)
    kwargs={'font':f,'fill':fill,'stroke_width':stroke,'stroke_fill':stroke_fill}
    try:sd.text((pad-bb[0],pad-bb[1]),text,anchor=anchor,**kwargs)
    except ValueError:sd.text((pad-bb[0],pad-bb[1]),text,**kwargs)
    if angle:sprite=sprite.rotate(angle,expand=True,resample=Image.Resampling.BICUBIC)
    left=int(round(x-sprite.width/2));top=int(round(y-sprite.height/2))
    x0=max(0,left);y0=max(0,top)
    x1=min(W,left+sprite.width);y1=min(H,top+sprite.height)
    if x1<=x0 or y1<=y0:return
    sprite=sprite.crop((x0-left,y0-top,x1-left,y1-top))
    im.alpha_composite(sprite,(x0,y0))


def _base_canvas(w,h,p,design,t,idx):
    # Construct underlying art board; intentionally NOT a user-photo/background layer.
    bg=p['bg'] if idx%3!=1 else p['bg2']
    ink=p['text'] if idx%3!=1 else p['bg']
    accent=p['accent'] if idx%3!=1 else p['accent']
    im=Image.new('RGBA',(w,h),color(bg)+(255,))
    d=ImageDraw.Draw(im,'RGBA')
    rng=random.Random(1120+idx)
    # Print-like tactile texture: sparse strokes, not a visualizer.
    for j in range(38 if w<1000 else 80):
        x=rng.randrange(w);y=rng.randrange(h)
        sz=rng.randrange(1,4)
        d.ellipse((x,y,x+sz,y+sz),fill=color(ink)+(28,))
    pad=int(min(w,h)*.07)
    d.rectangle((pad*.5,pad*.5,w-pad*.5,h-pad*.5),outline=color(ink)+(28,),width=max(1,w//1250))
    # Small corner design marks, not audio title.
    d.line((pad,pad,pad*1.65,pad),fill=color(accent)+(155,),width=max(1,w//450))
    d.line((w-pad,pad,w-pad*1.65,pad),fill=color(accent)+(155,),width=max(1,w//450))
    return im,ink,accent


def _split_words(text):
    words=text.replace('\\N',' ').split()
    if len(words)<2:return text,''
    cut=(len(words)+1)//2
    return ' '.join(words[:cut]),' '.join(words[cut:])


def _active_word(scene,t):
    words=scene.get('words') or []
    if words:
        ts=[float(x[0]) for x in words]
        k=0
        for i,st in enumerate(ts):
            if t>=st:k=i
        return k,len(words)
    n=len(scene['text'].split())
    return min(n-1,int(clamp((t-scene['start'])/max(.01,scene['end']-scene['start']),0,.999)*max(1,n))),n


def draw_frame(plan:dict,t:float,*,size=(960,540),intensity=65)->Image.Image:
    """Render one independent frame at arbitrary time. Stateless/deterministic seek.

    Only storyboard-approved semantic elements are drawn; lyrics live in this
    scene as movable type objects, never in a bottom-of-frame subtitle layer.
    """
    validate_plan(plan)
    w,h=map(int,size);p=PALETTES[plan['palette']]
    scenes=plan['scenes'];idx=0
    for i,s in enumerate(scenes):
        if t>=s['start']:idx=i
        else:break
    s=scenes[idx];design=s['design'];start=float(s['start']);end=float(s['end'])
    dur=max(.1,end-start);u=clamp((t-start)/dur,0,1)
    r=.55+.45*intensity/100
    enter=ease(clamp(u/.16,0,1))
    out=ease(clamp((1-u)/.13,0,1))
    motion=enter*out
    im,ink,accent=_base_canvas(w,h,p,design,t,idx)
    # Never anticipate a lyric before its timestamp or freeze words through a long instrumental gap.
    if not (start <= t < end):return im.convert('RGB')
    d=ImageDraw.Draw(im,'RGBA');ac=color(accent);textc=color(ink)
    q=min(w,h); cx=w/2;cy=h/2
    primary=_sanitize_text(s['text'])
    left,right=_split_words(primary)
    # Keep text visible and integrated, not outside the visual bounds.
    if design=='impact':
        spread=1+0.09*math.sin(math.pi*u)*r
        y=cy-0.07*h
        for j,phrase in enumerate((left,right)):
            if not phrase:continue
            fsz=int(q*(.24 if j==0 else .18)*spread)
            yy=y+(j-.5)*q*.23+(1-enter)*(h if j==0 else -h)*.18
            col=ink if j==0 else accent
            _safe_draw_text(im,phrase.upper(),cx,yy,fsz,col,max_w=w*.9)
        d=ImageDraw.Draw(im,'RGBA')
        for j in range(6):
            xx=int(cx+(j-2.5)*q*.17);yy=int(cy+(1-u)*q*.6+j*13)
            d.line((xx,yy,xx+q*.06,yy-q*.03),fill=ac+(int(155*motion),),width=max(2,int(q*.009)))

    elif design=='curve':
        # Each glyph follows its OWN bezier-like path and rotates with the tangent.
        glyphs=[c for c in primary.upper() if c!='\\'][:40]
        radius=q*.28;span=math.pi*1.18
        for j,ch in enumerate(glyphs):
            a=-math.pi*.92+(j/max(1,len(glyphs)-1))*span+u*.22*r
            x=cx+math.cos(a)*radius*1.25
            y=cy+math.sin(a)*radius*.82
            if ch.isspace():continue
            if x < .055*w or x>.945*w:continue
            _safe_draw_text(im,ch,x,y,int(q*.091),ink if j%5 else accent,angle=math.degrees(a)+90,max_w=q*.2)
        d=ImageDraw.Draw(im,'RGBA')
        d.arc((cx-radius*1.25,cy-radius*.82,cx+radius*1.25,cy+radius*.82),178,359,fill=ac+(120,),width=max(2,int(q*.006)))
        d.ellipse((cx-q*.025,cy-q*.025,cx+q*.025,cy+q*.025),fill=ac+(170,))

    elif design=='balance':
        # Typographic objects are visually attached to the two scales.
        ang=math.sin(u*math.pi*1.6)*.14*r
        pole_h=q*.35
        d.line((cx,cy-q*.22,cx,cy+q*.34),fill=textc+(240,),width=max(3,int(q*.012)))
        d.polygon([(cx-q*.10,cy+q*.34),(cx+q*.10,cy+q*.34),(cx,cy+q*.19)],fill=ac+(255,))
        X=min(q*.36,w*.27)  # Avoid clipping the left/right typography on 9:16 canvases.
        x1,y1=cx-X,cy-q*.16+ang*q
        x2,y2=cx+X,cy-q*.16-ang*q
        d.line((x1,y1,x2,y2),fill=ac+(255,),width=max(3,int(q*.013)))
        for x,y,phrase in ((x1,y1,left),(x2,y2,right or left)):
            plate=y+q*.23
            d.line((x,y,x,plate),fill=textc+(180,),width=max(2,int(q*.006)))
            d.arc((x-q*.17,plate-q*.07,x+q*.17,plate+q*.07),3,178,fill=ac+(255,),width=max(3,int(q*.009)))
            _safe_draw_text(im,phrase.upper(),x,plate-q*.045,int(q*.08),ink,max_w=q*.32)
        _safe_draw_text(im,'≠',cx,cy-q*.4,int(q*.12),accent,max_w=q*.3)

    elif design=='hourglass':
        top=cy-q*.37;bottom=cy+q*.34;wid=q*.30
        d.line((cx-wid,top,cx+wid,top),fill=ac+(240,),width=max(3,int(q*.01)))
        d.line((cx-wid,bottom,cx+wid,bottom),fill=ac+(240,),width=max(3,int(q*.01)))
        d.line((cx-wid,top,cx+wid,bottom),fill=textc+(190,),width=max(2,int(q*.008)))
        d.line((cx+wid,top,cx-wid,bottom),fill=textc+(190,),width=max(2,int(q*.008)))
        k,n=_active_word(s,t)
        for j,word in enumerate(primary.split()[:10]):
            yy=lerp(top+q*.09,bottom-q*.09,(j+.5)/max(1,min(10,len(primary.split()))))
            x=cx+math.sin(t*1.8+j*1.7)*q*.12
            _safe_draw_text(im,word.upper(),x,yy,int(q*.1),accent if j==k else ink,max_w=wid*1.8)
        for j in range(11):
            sy=(u*1.8+j/11)%1
            d.ellipse((cx+math.sin(j*5)*q*.05,top+sy*(bottom-top),cx+math.sin(j*5)*q*.05+3,top+sy*(bottom-top)+3),fill=ac+(170,))

    elif design=='orbit':
        ring=q*.29
        for j in range(3):
            rr=ring*(.75+j*.24)
            d.arc((cx-rr,cy-rr,cx+rr,cy+rr),15+j*35,316-j*17,fill=ac+(115,),width=max(1,int(q*.004)))
        words=primary.split()[:12]
        for j,word in enumerate(words):
            a=(j/max(1,len(words)))*math.tau-u*1.2*r-math.pi/2
            x=cx+math.cos(a)*ring*1.25;y=cy+math.sin(a)*ring*.90
            _safe_draw_text(im,word.upper(),x,y,int(q*.095),accent if j==_active_word(s,t)[0] else ink,angle=-math.degrees(a)-90,max_w=q*.33)
        d=ImageDraw.Draw(im,'RGBA')
        d.ellipse((cx-q*.05,cy-q*.05,cx+q*.05,cy+q*.05),fill=ac+(255,))
        d.ellipse((cx-q*.022,cy-q*.022,cx+q*.022,cy+q*.022),fill=color(p['bg'])+(255,))

    elif design=='stairs':
        words=primary.split()[:9]
        if len(words)==1:words=[words[0]]
        count=len(words)
        for j,word in enumerate(words):
            x=w*(.15+.7*(j+.5)/max(1,count))
            y=h*(.22+.53*(j+.5)/max(1,count))+(1-enter)*q*.2
            bw=w*.76/max(1,count)
            d.rectangle((x-bw*.55,y+q*.065,x+bw*.55,y+q*.085),fill=ac+(90+int(80*motion),))
            _safe_draw_text(im,word.upper(),x,y,int(q*.13),accent if j==_active_word(s,t)[0] else ink,max_w=max(bw*.85,q*.1))
        d.line((w*.1,h*.79,w*.92,h*.79),fill=ac+(150,),width=max(2,int(q*.009)))

    elif design=='silhouette':
        # A simple walking figure moves through and in FRONT of the main type.
        _safe_draw_text(im,left.upper(),cx*.98,cy-q*.18,int(q*.24),ink,max_w=w*.85)
        if right:_safe_draw_text(im,right.upper(),cx*1.02,cy+q*.20,int(q*.21),accent,max_w=w*.86)
        d=ImageDraw.Draw(im,'RGBA')
        x=w*(-.10+1.2*u);y=h*.62
        k=math.sin(2*math.pi*4*u)*q*.07
        opaque=color(p['bg'] if idx%3!=1 else p['bg2'])
        # walking silhouette: foreground cutout in accent.
        d.ellipse((x-q*.075,y-q*.3,x+q*.075,y-q*.15),fill=ac+(255,))
        d.line((x,y-q*.14,x,y+q*.1),fill=ac+(255,),width=max(5,int(q*.09)))
        d.line((x,y-q*.03,x-q*.14,y+q*.01+k/2),fill=ac+(255,),width=max(4,int(q*.035)))
        d.line((x,y-q*.03,x+q*.14,y+q*.01-k/2),fill=ac+(255,),width=max(4,int(q*.035)))
        d.line((x,y+q*.05,x-q*.12,y+q*.25+k),fill=ac+(255,),width=max(4,int(q*.045)))
        d.line((x,y+q*.05,x+q*.12,y+q*.25-k),fill=ac+(255,),width=max(4,int(q*.045)))

    elif design=='split':
        # Static cut paper shape reacts to words appearing at opposite sides.
        xmid=cx+math.sin(u*math.pi)*q*.11
        d.polygon([(xmid,0),(w,0),(w,h),(xmid-q*.2,h)],fill=ac+(235,))
        _safe_draw_text(im,left.upper(),w*.27,cy-q*.04,int(q*.17),ink,max_w=w*.44)
        _safe_draw_text(im,(right or left).upper(),w*.75,cy+q*.1,int(q*.15),p['bg'],max_w=w*.42)
        d.line((xmid,0,xmid-q*.2,h),fill=textc+(220,),width=max(3,int(q*.009)))

    # Print flashes on every scene entry, subdued and deterministic.
    if u < .065:
        a=int(105*(1-u/.065));o=Image.new('RGBA',(w,h),color(p['text'])+(a,));im.alpha_composite(o)
    return im.convert('RGB')


def _command_output(cmd, timeout=40):
    p=subprocess.run(cmd, capture_output=True,text=True, errors='replace',timeout=timeout, **subproc_args())
    if p.returncode:raise RuntimeError((p.stderr or p.stdout)[-1400:])
    return p


def render_video(plan:dict,audio:Path,output:Path,*,resolution='preview',fps=24,
                 max_seconds=0.0,intensity=65,progress:Callable[[int,int],None]|None=None,
                 stop_check:Callable[[],bool]|None=None)->Path:
    """Video + original audio. No media or model downloads.

    Old HAY render remains available; this is a NEW selectable render path.
    """
    validate_plan(plan)
    audio=Path(audio);output=Path(output)
    if not audio.is_file():raise FileNotFoundError(audio)
    if resolution not in ('preview','1080p'):raise ValueError('Unsupported resolution')
    if fps not in (24,30,60):raise ValueError('FPS must be 24/30/60')
    W,H=((960,540) if resolution=='preview' else (1920,1080)) if plan['aspect']=='16:9' else ((540,960) if resolution=='preview' else (1080,1920))
    duration=min(float(plan['duration']),float(max_seconds)) if max_seconds else float(plan['duration'])
    if duration<=0:raise ValueError('Duration must be positive')
    output.parent.mkdir(parents=True,exist_ok=True)
    tmp=output.with_name(output.stem+'.part.mp4')
    ff=ffmpeg_path();total=math.ceil(duration*fps)
    # Read frames from stdin; audio is passed as an input and muxed unchanged in pitch/pace.
    cmd=[ff,'-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24',
         '-s',f'{W}x{H}','-r',str(fps),'-i','pipe:0','-i',str(audio),'-map','0:v:0','-map','1:a:0',
         '-t',f'{duration:.3f}','-c:v','libx264','-pix_fmt','yuv420p','-preset','veryfast',
         '-crf','19' if resolution=='1080p' else '23','-c:a','aac','-b:a','192k','-movflags','+faststart',str(tmp)]
    proc=subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **subproc_args())
    error=b''
    try:
        for i in range(total):
            if stop_check and stop_check():raise InterruptedError('User cancelled render')
            frame=draw_frame(plan,i/fps,size=(W,H),intensity=intensity)
            proc.stdin.write(frame.tobytes())
            if progress and (i%max(1,fps//2)==0 or i==total-1):progress(i+1,total)
        proc.stdin.close();proc.stdin=None
        error=proc.stderr.read()
        rc=proc.wait(timeout=100)
        if rc:raise RuntimeError('FFmpeg render error: '+error.decode(errors='replace')[-1600:])
        tmp.replace(output)
        return output
    except BaseException:
        try:
            if proc.stdin:proc.stdin.close()
        except Exception:pass
        try:proc.kill();proc.wait(timeout=5)
        except Exception:pass
        if tmp.exists():tmp.unlink()
        raise
    finally:
        if proc.stderr:proc.stderr.close()


def preview_contact_sheet(plan:dict,dest:Path,*,width=640)->Path:
    """Output thumbnails from the EXACT same renderer used for export."""
    validate_plan(plan);n=min(len(plan['scenes']),8);aspect=plan['aspect'];w=width;h=round(w*9/16) if aspect=='16:9' else round(w*16/9)
    gutter=18;cols=2;rows=math.ceil(n/cols)
    sheet=Image.new('RGB',(w*cols+gutter*(cols+1),h*rows+gutter*(rows+1)),(29,28,31))
    for i,s in enumerate(plan['scenes'][:n]):
        t=float(s['start'])+.56*(float(s['end'])-float(s['start']))
        tile=draw_frame(plan,t,size=(w,h))
        sheet.paste(tile,(gutter+(i%cols)*(w+gutter),gutter+(i//cols)*(h+gutter)))
    dest=Path(dest);dest.parent.mkdir(parents=True,exist_ok=True);sheet.save(dest,quality=92)
    return dest
