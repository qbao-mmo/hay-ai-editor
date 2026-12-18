"""HAY — source-first reference kinetic typography pilot.
Renders original procedural vector/paper-cut animation with word timing from
user's earlier Someday We Die_04.mp4 preview. Does not embed frames from ref.
Uses only PIL/Numpy/FFmpeg, and is NOT yet wired to the main application.
"""
import math, os, sys, subprocess, random
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W,H=960,540
FPS=30
DURATION=15
START=29
OUT=Path('.')
SRC=Path('.')
def _font_path():
    candidates=[
        '/usr/share/fonts/truetype/noto/NotoSans-ExtraCondensedBlack.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf',
        '/System/Library/Fonts/Supplemental/Arial Narrow Bold.ttf',
        '/Library/Fonts/Arial Narrow Bold.ttf',
        'C:/Windows/Fonts/arialbd.ttf',
    ]
    for name in candidates:
        if Path(name).is_file(): return name
    from PIL import ImageFont
    try: return ImageFont.truetype('DejaVuSans-Bold.ttf',26).path
    except Exception: return 'Arial.ttf'
FONT=_font_path()
FONT2=FONT
RED=(201,39,59)
DEEP=(16,15,15)
CREAM=(244,233,210)
MUTED=(195,178,158)

# deterministic paper-grain and irregular graphics
rng=np.random.default_rng(20261105)
noise=rng.normal(0,3.8,(H,W,1)).astype('int16')
smoke=rng.normal(0,1,(H,W,1)).astype('float32')
grain_mask=(rng.random((H,W))<0.018)

def paper(color):
    arr=np.zeros((H,W,3),dtype=np.int16)
    arr[:]=color
    arr=np.uint8(np.clip(arr+noise,0,255))
    return Image.fromarray(arr,'RGB').convert('RGBA')
BG={k:paper(k) for k in [RED,DEEP,CREAM]}

text_cache={}

def text_img(word,maxw,maxh,color,tracking=1.0,distress=True):
    key=(word,maxw,maxh,color,tracking,distress)
    if key in text_cache:return text_cache[key]
    fs=int(maxh*1.14)
    font=ImageFont.truetype(FONT,fs)
    bbox=font.getbbox(word)
    textw=max(1,int(font.getlength(word)))
    texth=max(1,bbox[3]-bbox[1])
    layer=Image.new('L',(textw+28,texth+28),0)
    d=ImageDraw.Draw(layer)
    d.text((14-bbox[0],14-bbox[1]),word,font=font,fill=255,stroke_width=0)
    bb=layer.getbbox()
    if not bb:
        return Image.new('RGBA',(1,1))
    layer=layer.crop(bb)
    sx=maxw/layer.width;sy=maxh/layer.height
    scale=min(sx,sy)
    scaled=(max(1,int(layer.width*scale)), max(1,int(layer.height*scale)))
    layer=layer.resize(scaled,Image.Resampling.LANCZOS)
    if distress:
        # aged printed-letter wear, fixed per word
        seed=sum(ord(c)*(i+1) for i,c in enumerate(word))+42
        rr=random.Random(seed)
        dm=ImageDraw.Draw(layer)
        for j in range(int(layer.width*layer.height/240)):
            x=rr.randrange(0,layer.width);y=rr.randrange(0,layer.height)
            if rr.random()<0.7:
                dm.line((x,y,x+rr.randrange(1,8),y+rr.randrange(-1,2)),fill=0,width=rr.choice([1,1,1,2]))
        for j in range(max(3,layer.width//100)):
            x=rr.randrange(0,layer.width);y=rr.randrange(0,layer.height)
            dm.line((x,y,x+rr.randrange(12,32),y+rr.randrange(-1,3)),fill=0,width=1)
    img=Image.new('RGBA',layer.size,color+(0,));img.putalpha(layer)
    text_cache[key]=img
    return img

def txt(canvas,word,x,y,maxw,maxh,color,anchor='mm',rot=0,scale=1,distress=True):
    im=text_img(word,maxw,maxh,color,distress=distress)
    if scale!=1:
        im=im.resize((max(1,int(im.width*scale)),max(1,int(im.height*scale))),Image.Resampling.BICUBIC)
    if rot:
        im=im.rotate(rot,Image.Resampling.BICUBIC,expand=True)
    ax={'l':0,'m':0.5,'r':1}[anchor[0]]
    ay={'t':0,'m':0.5,'b':1}[anchor[1]]
    canvas.alpha_composite(im,(int(x-ax*im.width),int(y-ay*im.height)))
    return im

def ease(u):
    u=max(0,min(1,u));return u*u*(3-2*u)
def overshoot(u):
    u=max(0,min(1,u));return 1+2.7*(u-1)**3+1.7*(u-1)**2

def vignette(img,amount=.08):
    return img

def small_marks(im,base=CREAM,top=True):
    d=ImageDraw.Draw(im)
    c=base
    d.line([(21,20),(98,20)],fill=c,width=2)
    d.line([(W-98,H-20),(W-21,H-20)],fill=c,width=2)
    for i in range(4):
        d.line([(21+i*10,H-24),(21+i*10,H-18)],fill=c,width=1)

def poly(d,points,fill):
    d.polygon([(int(x),int(y)) for x,y in points],fill=fill)

def stick_figure(d,cx,cy,scale,phase,color=DEEP,pose='run'):
    """Articulated 2D cut-paper silhouette with animated limbs, never emoji/icon."""
    a=math.sin(phase*2*math.pi);b=math.cos(phase*2*math.pi)
    hd=(cx,cy-56*scale)
    d.ellipse((hd[0]-13*scale,hd[1]-13*scale,hd[0]+13*scale,hd[1]+13*scale),fill=color)
    hip=(cx+6*a*scale,cy+19*scale)
    d.line([(cx,cy-38*scale),hip],fill=color,width=max(3,int(21*scale)),joint='curve')
    # shoulders, elbows and hands
    sh=(cx,cy-29*scale)
    for sign in [-1,1]:
        ex=(cx+(15+13*a*sign)*sign*scale,cy-(10+7*b*sign)*scale)
        hx=(ex[0]+(17+7*a)*sign*scale,ex[1]+(13+12*b)*scale)
        d.line([sh,ex,hx],fill=color,width=max(2,int(12*scale)),joint='curve')
        d.ellipse((hx[0]-5*scale,hx[1]-5*scale,hx[0]+5*scale,hx[1]+5*scale),fill=color)
    for sign in [-1,1]:
        knee=(hip[0]+(24+16*a*sign)*sign*scale,cy+(40-8*b*sign)*scale)
        foot=(knee[0]+(17-9*a*sign)*sign*scale,cy+(64+9*b*sign)*scale)
        d.line([hip,knee,foot],fill=color,width=max(2,int(13*scale)),joint='curve')
        d.ellipse((foot[0]-7*scale,foot[1]-5*scale,foot[0]+7*scale,foot[1]+5*scale),fill=color)


def scene_I(t,word="I"):
    im=BG[RED].copy();d=ImageDraw.Draw(im)
    u=t/3
    # Tall I acts as cut-out portal with human entering it.
    door_width=230+45*ease(u)
    d.polygon([(0,0),(W*0.37,0),(W*.27,H),(0,H)],fill=DEEP)
    d.rectangle((W*.57,0,W,H),fill=CREAM)
    d.rectangle((W*.59,0,W*.62,H),fill=RED)
    # long cast shadow attached to giant typographic I
    x=475+80*(1-ease(min(1,u*2)))
    d.polygon([(x-60,490),(x+72,490),(x+320,540),(x-10,540)],fill=DEEP)
    if word: txt(im,word,x,263,290,495,CREAM,rot=2+6*(1-ease(u)))
    # Human figure moves through negative-space between letters
    stick_figure(d,235+135*ease(u),365-10*math.sin(u*math.pi),0.86,u*1.3,CREAM)
    # Lyrics print as the architecture itself, not subtitle
    d.line([(70,98),(268,98)],fill=CREAM,width=4)
    d.arc((670,65,990,480),start=76,end=260,fill=DEEP,width=4)
    small_marks(im,CREAM)
    return im


def scene_LOVE(t,word="LOVE"):
    im=BG[CREAM].copy();d=ImageDraw.Draw(im)
    u=t/3
    # Aggressive screen split with mirrored diagonal paper slices
    d.polygon([(0,0),(W,0),(W,252+30*math.sin(u*math.pi)),(0,197)],fill=RED)
    d.polygon([(0,450),(W,383),(W,H),(0,H)],fill=DEEP)
    # oversized typography with interletter motion; no generic centered caption
    chars=word.replace(' ','')
    if len(chars)>5:
        # Long lyrics remain fully visible: do not drop letters to fit the 4-letter rig.
        z=ease(min(1,max(0,t/.85)))
        txt(im,word,478,270+(1-z)*170,895,290,DEEP,rot=(1-z)*-9)
    else:
        n=max(1,len(chars))
        centers=[W*(i+.5)/n for i in range(n)]
        max_width=min(200,int(W/n*.9))
        for i,ch in enumerate(chars):
            e=ease(min(1,max(0,(t-.13*i)/.65)))
            oy=(1-e)*(-430 if i%2==0 else 440)
            angle=(1-e)*((-17 if i%2 else 15))
            color=DEEP if i%2==0 else RED
            txt(im,ch,centers[i]+(1-e)*(-42+29*i),280+oy,max_width,340,color,rot=angle,scale=.92+.08*e)
    # The 'O' eye watches: pupils & eyelid in negative-space
    eye_x=370
    d.ellipse((eye_x-40,236,eye_x+38,298),fill=CREAM)
    d.ellipse((eye_x-12+27*math.sin(u*3),248,eye_x+17+27*math.sin(u*3),281),fill=DEEP)
    d.ellipse((eye_x+2+27*math.sin(u*3),253,eye_x+10+27*math.sin(u*3),262),fill=RED)
    # red ribbon piercing word to demonstrate masks/layer interactions
    beam_y=356-42*math.sin(u*math.pi)
    d.polygon([(0,beam_y),(W,beam_y-62),(W,beam_y-30),(0,beam_y+25)],fill=RED)
    d.line([(W*.64,beam_y-32),(W*.75,beam_y-42)],fill=CREAM,width=4)
    small_marks(im,DEEP)
    return im


def scene_SURVIVES(t,word="SURVIVES"):
    im=BG[DEEP].copy();d=ImageDraw.Draw(im)
    u=t/3
    # Letterforms as a physical bridge/path that figures run across
    d.polygon([(0,390),(W,350),(W,540),(0,540)],fill=RED)
    d.polygon([(0,460),(W,410),(W,H),(0,H)],fill=CREAM)
    # Huge condensed distressed type cropped at both sides, slanted on a bridge
    z=ease(min(1,u/.55))
    if word: txt(im,word,478,315+(1-z)*120,925,222,CREAM,rot=-5)
    # bold black bridge line cuts through type; silhouette feet align with it
    d.line([(34,391),(920,339)],fill=DEEP,width=18)
    d.line([(34,389),(920,337)],fill=RED,width=7)
    fx=90+770*ease(u)
    fy=384-(fx-90)*.056
    stick_figure(d,fx,fy-53,0.66,u*3.6,RED)
    # Speed scratches and broken letter fragments
    for k in range(7):
        dx=fx-42-22*k
        if 20<dx<W-20:
            d.line([(dx,fy-54+k*3),(dx-20,fy-52+k*3)],fill=RED,width=2)
    # cracks below moving weight; intentional red slashes on ivory
    for j in range(5):
        x=260+j*112
        d.line([(x,458),(x+11,470),(x+2,492)],fill=RED,width=4)
    small_marks(im,CREAM)
    return im


def scene_WE(t,word="WE"):
    im=BG[CREAM].copy();d=ImageDraw.Draw(im)
    u=t/3
    # Two text forms physically pulled toward each other; rope remains taut
    d.polygon([(0,0),(W*.17,0),(W*.35,H),(0,H)],fill=DEEP)
    d.polygon([(W,0),(W*.85,0),(W*.65,H),(W,H)],fill=RED)
    pull=ease(min(1,u/.82))
    lx=210+110*pull; rx=750-110*pull
    parts=word.split()
    if len(parts)>1:
        pivot=max(1,len(parts)//2)
        left,right=' '.join(parts[:pivot]),' '.join(parts[pivot:])
    else:
        pivot=max(1,len(word)//2)
        left,right=word[:pivot],word[pivot:]
    if left: txt(im,left,lx,267,355,355,DEEP,rot=-13+10*pull)
    if right: txt(im,right,rx,267,300,355,RED,rot=15-13*pull)
    # Animated rope passes through center; text is a structural anchor
    y=357-33*math.sin(math.pi*u)
    d.line([(lx+65,y),(470,y-34),(rx-80,y)],fill=DEEP,width=6,joint='curve')
    d.line([(460,y-38),(487,y-38)],fill=RED,width=12)
    # Two cutout people pulling on rope from the ends
    stick_figure(d,170+22*pull,414,0.59,.12+u,RED)
    stick_figure(d,820-22*pull,408,0.58,-u,DEEP)
    # graphic urgency via slashes/bars
    for k in range(7):
        x=385+32*k
        d.line([(x,80),(x+17,57)],fill=RED,width=3)
    small_marks(im,DEEP)
    return im


def scene_BABY(t,word="BABY"):
    im=BG[RED].copy();d=ImageDraw.Draw(im)
    u=t/3
    # A giant black eye-arch controls the reveal of BABY
    d.ellipse((W*.21,-H*.67,W*.81,H*.43),fill=DEEP)
    d.ellipse((W*.34,-H*.15,W*.68,H*.32),fill=CREAM)
    d.ellipse((W*.46,40,W*.56,135),fill=RED)
    # Enormous elongated text, physical displacement not generic fade
    chars=word.replace(' ','')
    if len(chars)>4:
        p=ease(min(1,max(0,u/.7)))
        txt(im,word,480,298+(1-p)*540,885,310,CREAM,rot=(1-p)*-12)
    else:
        n=max(1,len(chars))
        for i,ch in enumerate(chars):
            p=ease(min(1,max(0,(u-i*.10)/.45)))
            y=292+(1-p)*(560+80*i)
            x=W*(i+.5)/n
            txt(im,ch,x,y,min(214,int(W/n*.9)),330,CREAM if i%2==0 else DEEP,rot=(1-p)*(-14+9*i),scale=.97)
    # jagged tear edge follows and obscures bottom of letters
    wipe_y=450-52*ease(u)
    n=11
    poly(d,[(0,H),(0,wipe_y)]+[(i*W/n,wipe_y+12*math.sin(i*2.1)) for i in range(1,n+1)]+[(W,H)],DEEP)
    d.text((48,480),'///',font=ImageFont.truetype(FONT2,30),fill=RED)
    small_marks(im,CREAM)
    return im

SCENES = [scene_I, scene_LOVE, scene_SURVIVES, scene_WE, scene_BABY]

def render_shot(design: int, word: str, progress: float):
    """One deterministic editable shot. `word` comes from timed lyrics, never filename."""
    idx = int(design) % len(SCENES)
    t = max(0, min(2.999, float(progress)*2.999))
    return SCENES[idx](t, word).convert('RGB')
