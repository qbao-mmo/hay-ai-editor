"""HAY Visual Designer v3.8: offline visual assets and scene reel.

No network requests. Rule-based concepts and procedural editable PNG layers work
without AI weights. Optional AI paths are explicitly local GGUF and Diffusers
model directories; they never download missing weights.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw, ImageFilter
from .lyrics import LyricLine
from .core import ffmpeg_path, ffmpeg_info, subproc_args

STYLES = {
    "editorial": "Editorial Collage · đồ họa giấy, đỏ rượu",
    "noir": "Noir Cinema · đen, kem, vàng ánh kim",
    "neon": "Neon Electric · màu phát sáng, tương phản",
    "minimal": "Minimal Monochrome · đen trắng tinh tế",
    "paper": "Paper Cut · các lớp giấy và hình học",
}
PALETTES = {
    "editorial": ("#1A171A", "#B84848", "#E6D8C0", "#97704A"),
    "noir": ("#10151C", "#B48D60", "#F4EBDD", "#3A4B5B"),
    "neon": ("#10101A", "#ED4873", "#E8F0EF", "#25B8AE"),
    "minimal": ("#171717", "#C7C7C7", "#F4F1EB", "#545454"),
    "paper": ("#E8D9BB", "#7E343F", "#282322", "#C29562"),
}
CONCEPTS = {
    "clock": "Đồng hồ / thời gian",
    "heart": "Trái tim / tình cảm",
    "rain": "Mưa / ký ức",
    "money": "Tiền / cái giá",
    "star": "Sao / hy vọng",
    "fire": "Lửa / cảm xúc",
    "wave": "Sóng / đại dương",
    "city": "Thành phố / đêm",
    "road": "Con đường / hành trình",
    "flower": "Hoa / sinh trưởng",
    "eye": "Con mắt / quan sát",
    "hourglass": "Đồng hồ cát / kết thúc",
    "abstract": "Hình học trừu tượng",
}
_HINTS = {
    "clock": ["time", "hours", "hour", "clock", "minute", "thời gian", "đồng hồ", "giờ", "phút"],
    "heart": ["love", "heart", "kiss", "lover", "yêu", "trái tim", "nhớ em", "thương"],
    "rain": ["rain", "tears", "cry", "storm", "mưa", "khóc", "giọt lệ", "bão"],
    "money": ["gold", "money", "price", "rich", "coin", "tiền", "giàu", "đắt giá"],
    "star": ["star", "light", "bright", "sun", "shine", "sky", "ánh sáng", "ngôi sao", "mặt trời"],
    "fire": ["fire", "burn", "flame", "heat", "lửa", "cháy", "đốt"],
    "wave": ["sea", "ocean", "wave", "water", "river", "biển", "sóng", "nước", "sông"],
    "city": ["city", "street", "building", "town", "thành phố", "phố", "đô thị"],
    "road": ["road", "run", "walk", "journey", "away", "go", "đường", "đi", "chạy", "xa"],
    "flower": ["flower", "rose", "petal", "garden", "bloom", "hoa", "hồng", "vườn"],
    "eye": ["eye", "look", "watch", "see", "eyes", "mắt", "nhìn", "thấy"],
    "hourglass": ["die", "death", "end", "last", "gone", "dust", "chết", "kết thúc", "cuối", "tàn"],
}
VARIATIONS = ("left", "right", "center", "diagonal", "edge")


def _rgb(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    x = hex_color.removeprefix("#")
    return (int(x[0:2],16), int(x[2:4],16), int(x[4:6],16), alpha)


def _norm(s: str) -> str:
    return ' '.join(s.replace('\\N', ' ').lower().split())


def suggest_concept(text: str, index: int = 0) -> str:
    s = _norm(text)
    scores = {k: sum(2 if re.search(r'(?<!\w)' + re.escape(word) + r'(?!\w)', s) else 0
                     for word in words) for k, words in _HINTS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else ("abstract", "star", "eye", "wave", "road")[index % 5]


def _ai_concepts_gguf(texts: list[str], gguf: Path) -> list[str]:
    """Optional local llama-cpp-python adapter; NO downloads or external API."""
    gguf = Path(gguf).expanduser()
    if not gguf.is_file() or gguf.suffix.lower() != '.gguf':
        raise ValueError('Chưa có model .gguf lưu sẵn trên máy.')
    try:
        from llama_cpp import Llama
    except ImportError as exc:
        raise RuntimeError('Chưa cài llama-cpp-python. Model AI concept là tùy chọn, không tự tải qua Internet.') from exc
    model = Llama(model_path=str(gguf), n_ctx=4096, n_gpu_layers=-1, verbose=False)
    result = []
    for chunk_start in range(0, len(texts), 8):
        chunk = texts[chunk_start:chunk_start+8]
        allowed = ', '.join(CONCEPTS)
        prompt = ('You are a conceptual motion art director. For each lyric fragment choose a distinct '
                  'concrete visual metaphor. Output strictly JSON array of single strings, one per fragment. '
                  'Allowed values: ' + allowed + '. No extra prose. Fragments: ' + json.dumps(chunk, ensure_ascii=False))
        answer = model.create_chat_completion(messages=[{'role':'user','content':prompt}], max_tokens=260, temperature=.5)
        message = answer['choices'][0]['message']['content']
        try:
            values = json.loads(message.strip().removeprefix('```json').removesuffix('```').strip())
        except Exception as exc:
            raise ValueError('Local AI trả về JSON không hợp lệ; hãy đổi model hoặc dùng chế độ procedural.') from exc
        if not isinstance(values, list) or len(values) != len(chunk) or any(x not in CONCEPTS for x in values):
            raise ValueError('Local AI chưa trả về đủ concept hợp lệ cho từng cảnh.')
        result.extend(values)
    return result


def build_plan(lines: list[LyricLine], audio_duration: float, *, aspect: str = '16:9', style: str = 'editorial',
               group_size: int = 2, gguf_model: Path | None = None) -> dict:
    if aspect not in ('16:9', '9:16') or style not in STYLES:
        raise ValueError('Tỷ lệ / phong cách Visual Designer không được hỗ trợ.')
    if not lines or audio_duration <= 0:
        raise ValueError('Cần audio có thời lượng và file LRC/SRT hợp lệ.')
    if not 1 <= group_size <= 6:
        raise ValueError('Mỗi cảnh hỗ trợ 1 đến 6 dòng lyrics.')
    segments = [lines[i:i+group_size] for i in range(0,len(lines),group_size)]
    texts = [' '.join(x.text.replace('\\N',' ') for x in chunk) for chunk in segments]
    concepts = _ai_concepts_gguf(texts, gguf_model) if gguf_model else [suggest_concept(s, i) for i,s in enumerate(texts)]
    scenes = []
    for i, (chunk, text, concept) in enumerate(zip(segments,texts,concepts)):
        start = 0.0 if i==0 else max(0.0,chunk[0].start)
        end = min(audio_duration,segments[i+1][0].start) if i+1<len(segments) else audio_duration
        if end <= start: continue
        scenes.append({'id': f'scene-{i+1:03d}', 'index': i, 'start': round(start,3), 'end': round(end,3),
                       'lyrics':text, 'concept':concept, 'composition':VARIATIONS[i%len(VARIATIONS)],
                       'approved':False, 'source':'local-gguf' if gguf_model else 'procedural-rules'})
    signature = hashlib.sha256(json.dumps([[x.start,x.end,x.text] for x in lines],ensure_ascii=False).encode()).hexdigest()
    return {'format':'HAY-VisualDesigner','version':1,'aspect':aspect,'style':style,
            'audio_duration':round(audio_duration,3),'lyrics_signature':signature,
            'concept_engine':'local-gguf' if gguf_model else 'procedural-rules', 'scenes':scenes}


def image_prompt(scene: dict, style: str) -> str:
    guidance = {
        'editorial': 'Editorial graphic art, bold wine-red ink, rough cream paper texture, cutout collage, sophisticated',
        'noir': 'Cinematic noir poster art, rich gold accents, moody shadows, elegant matte texture',
        'neon': 'High-contrast neon graphic illustration, dark midnight backdrop, crisp neon lighting',
        'minimal': 'Modern black and white Swiss graphic design, sparse geometry, thoughtful negative space',
        'paper': 'Handmade layered paper-cut illustration, beautiful tactile paper edges, refined colors',
    }[style]
    return (f'{guidance}, visual metaphor for {CONCEPTS[scene["concept"]]}, '
            f'composition {scene["composition"]}, decorative illustration only, NO LETTERS, NO WORDS, '
            'NO TYPOGRAPHY, NO WATERMARK, clean space for animated lyric text.')


def generate_local_ai_image(model_dir: Path, scene: dict, style: str, size: tuple[int,int]) -> Image.Image:
    """Run installed local Diffusers model in-process; no remote connections/downloads."""
    model_dir = Path(model_dir).expanduser().resolve()
    if not (model_dir.is_dir() and (model_dir/'model_index.json').exists()):
        raise ValueError('Chọn một thư mục model Diffusers local có model_index.json. Không dùng URL.')
    try:
        import torch
        from diffusers import DiffusionPipeline
    except ImportError as exc:
        raise RuntimeError('Tùy chọn AI tạo ảnh yêu cầu torch + diffusers cài local. Không có model sẽ dùng họa tiết vector tích hợp.') from exc
    dtype = torch.float16 if torch.backends.mps.is_available() else torch.float32
    # The flag forbids Hugging Face retrieval when weights are incomplete.
    pipe=DiffusionPipeline.from_pretrained(str(model_dir), torch_dtype=dtype, local_files_only=True)
    device='mps' if torch.backends.mps.is_available() else 'cpu'
    pipe=pipe.to(device)
    w,h=size
    # 64-aligned for diffusion backbones; result is resized to graphic canvas.
    kwargs={'prompt':image_prompt(scene,style), 'width':max(512,(w//64)*64),
            'height':max(512,(h//64)*64), 'num_inference_steps':18}
    try:
        img=pipe(**kwargs).images[0]
    finally:
        del pipe
        if device == 'mps': torch.mps.empty_cache()
    return img.convert('RGBA').resize(size,Image.Resampling.LANCZOS)


def _draw_rim(draw: ImageDraw.ImageDraw, x:int,y:int,r:int, color, width:int):
    draw.ellipse((x-r,y-r,x+r,y+r), outline=color, width=max(1,width))


def _object_layer(size:tuple[int,int],scene:dict,palette:tuple[str,...],seed:int) -> Image.Image:
    w,h=size; rng=random.Random(seed); img=Image.new('RGBA',size,(0,0,0,0)); d=ImageDraw.Draw(img,'RGBA')
    concept=scene['concept']; comp=scene.get('composition','center')
    x=int(w*({'left':.29,'right':.73,'center':.50,'diagonal':.65,'edge':.82}.get(comp,.5))); y=int(h*(.44 if h<w else .40))
    R=int(min(w,h)*(.31 if h<w else .25)); accent=_rgb(palette[1]); cream=_rgb(palette[2]); metal=_rgb(palette[3]); bg=_rgb(palette[0]); S=max(2,int(R*.045))
    if concept in ('clock','hourglass'):
        if concept=='clock':
            _draw_rim(d,x,y,R,cream,S); _draw_rim(d,x,y,int(R*.85),metal,max(2,S//2))
            for k in range(12):
                a=math.tau*k/12-math.pi/2
                r1,r2=.71,.83; d.line((x+R*r1*math.cos(a),y+R*r1*math.sin(a),x+R*r2*math.cos(a),y+R*r2*math.sin(a)), fill=cream,width=max(2,S//2))
            d.line((x,y,x+R*.43,y-R*.26),fill=accent,width=S*2); d.line((x,y,x-R*.21,y-R*.51),fill=cream,width=S*2); d.ellipse((x-S,y-S,x+S,y+S),fill=metal)
        else:
            d.line((x-R*.7,y-R,x+R*.7,y-R),fill=cream,width=S*2);d.line((x-R*.7,y+R,x+R*.7,y+R),fill=cream,width=S*2)
            d.polygon([(x-R*.55,y-R*.92),(x+R*.55,y-R*.92),(x,y),(x-R*.55,y+R*.92),(x+R*.55,y+R*.92)], outline=cream)
            d.polygon([(x-R*.38,y+R*.68),(x+R*.38,y+R*.68),(x,y+R*.12)], fill=accent)
    elif concept=='heart':
        # polygon-style heart with scalable rim and shadow
        pts=[(-.98,-.2),(-.87,-.70),(-.50,-1),(-.10,-.72),(0,-.52),(.10,-.72),(.50,-1),(.87,-.70),(.98,-.2),(.75,.26),(0,1),(-.75,.26)]
        d.polygon([(x+int(a*R),y+int(b*R)) for a,b in pts],fill=accent,outline=cream,width=S)
        d.line((x-R*.6,y+R*.1,x-R*.2,y-R*.22,x+R*.1,y+R*.07,x+R*.4,y-R*.1), fill=cream,width=S)
    elif concept=='rain':
        for k in range(21):
            px=x+rng.randint(-R,R);py=y+rng.randint(-R,R)
            d.line((px,py,px-R*.12,py+R*.29),fill=cream if k%3 else accent,width=rng.randint(3,8))
        d.arc((x-R,y-R*.7,x+R,y+R*.4),188,354,fill=accent,width=S*3)
    elif concept=='money':
        for k in range(4):
            r=R*(.25+.14*k); px=x+R*(.12*k-.4);py=y+R*(.1*k-.2)
            _draw_rim(d,int(px),int(py),int(r),cream,S)
            d.arc((px-r*.65,py-r*.55,px+r*.65,py+r*.55),25,230,fill=accent,width=S)
    elif concept=='star':
        for k in range(8):
            theta=k*math.tau/8; d.line((x+R*.18*math.cos(theta),y+R*.18*math.sin(theta),x+R*math.cos(theta),y+R*math.sin(theta)),fill=accent if k%2 else cream,width=S)
        for k in range(25):
            px=x+rng.randint(-int(R*1.5),int(R*1.5));py=y+rng.randint(-int(R*1.3),int(R*1.3));rr=rng.randint(1,max(2,S))
            d.ellipse((px-rr,py-rr,px+rr,py+rr),fill=cream)
    elif concept=='fire':
        for k in range(8):
            xx=x+int(R*(-.7+.2*k)); tipy=y-int(R*rng.uniform(.5,1.4)); bottom=y+int(R*.8)
            d.polygon([(xx-R*.11,bottom),(xx+R*.14,bottom),(xx+R*.22,tipy+R*.38),(xx,tipy)],fill=accent if k%2 else metal)
    elif concept=='wave':
        for k in range(5):
            yy=y+int(R*(-.8+.4*k));pts=[]
            for m in range(100):
                px=x-R*1.5+m*(R*3/99);py=yy+math.sin(m/100*math.tau*2+k*.4)*R*.11;pts.append((px,py))
            d.line(pts,fill=cream if k%2 else accent,width=S)
    elif concept=='city':
        for k in range(15):
            xx=x-R+int(k*R*.15); ww=int(R*.115);hh=rng.randint(int(R*.25),int(R*1.1))
            d.rectangle((xx,y+R*.76-hh,xx+ww,y+R*.76),fill=accent if k%3 else metal)
            for j in range(hh//max(10,S*4)):
                d.rectangle((xx+ww*.3,y+R*.73-hh+j*S*4,xx+ww*.5,y+R*.73-hh+j*S*4+S),fill=cream)
    elif concept=='road':
        d.polygon([(x-R*.15,y-R),(x+R*.15,y-R),(x+R*1.2,y+R),(x-R*1.2,y+R)],fill=metal)
        for k in range(6):
            f=(k+1)/7; d.line((x,y-R+2*R*f,x,y-R+2*R*(f+.06)),fill=cream,width=S)
        d.line((x-R*.15,y-R,x-R*1.2,y+R),fill=cream,width=S)
    elif concept=='flower':
        for k in range(9):
            a=k*math.tau/9;px=x+math.cos(a)*R*.5;py=y+math.sin(a)*R*.5
            d.ellipse((px-R*.27,py-R*.27,px+R*.27,py+R*.27),fill=accent if k%2 else cream)
        d.ellipse((x-R*.20,y-R*.20,x+R*.20,y+R*.20),fill=metal)
        d.line((x,y+R*.8,x-R*.2,y+R*1.5),fill=metal,width=S*2)
    elif concept=='eye':
        pts_top=[(x-R,y),(x-R*.65,y-R*.4),(x,y-R*.56),(x+R*.65,y-R*.4),(x+R,y)]
        pts_bottom=[(x+R,y),(x+R*.65,y+R*.4),(x,y+R*.56),(x-R*.65,y+R*.4),(x-R,y)]
        d.line(pts_top+pts_bottom,fill=cream,width=S*2,joint='curve')
        d.ellipse((x-R*.42,y-R*.42,x+R*.42,y+R*.42),fill=accent,outline=cream,width=S)
        d.ellipse((x-R*.16,y-R*.16,x+R*.16,y+R*.16),fill=bg)
    else:
        for k in range(9):
            ang=k*math.tau/9+rng.random()*.3;rr=R*(.3+.65*rng.random());size2=R*(.1+.2*rng.random())
            px=x+math.cos(ang)*rr;py=y+math.sin(ang)*rr
            if k%2: d.ellipse((px-size2,py-size2,px+size2,py+size2),outline=cream,width=S)
            else: d.polygon([(px,py-size2),(px+size2,py),(px,py+size2),(px-size2,py)],fill=accent)
    return img


def _background_layer(size:tuple[int,int], palette,seed:int, scene:dict) -> Image.Image:
    w,h=size;rng=random.Random(seed); base=_rgb(palette[0]); im=Image.new('RGBA',size,base); d=ImageDraw.Draw(im,'RGBA')
    accent=_rgb(palette[1],65); muted=_rgb(palette[3],100)
    # Textured block-composition: keep negative space for foreground typography.
    for k in range(6):
        x=int(w*(.11*k-.2));b=int(w*.11)
        d.polygon([(x,0),(x+b,0),(x+b-int(h*.08),h),(x-int(h*.08),h)],fill=muted if k%2 else accent)
    for k in range(45):
        x=rng.randrange(w);y=rng.randrange(h);r=rng.randint(1,max(2,w//420));d.ellipse((x-r,y-r,x+r,y+r),fill=_rgb(palette[2],rng.randrange(12,58)))
    x=int(w*.78);y=int(h*.4);r=int(min(w,h)*.46)
    d.arc((x-r,y-r,x+r,y+r),0,350,fill=_rgb(palette[2],60),width=max(2,w//260))
    d.rectangle((0,int(h*.96),w,h),fill=_rgb(palette[1],100))
    return im


def _accent_layer(size:tuple[int,int],palette,seed:int) -> Image.Image:
    w,h=size; rng=random.Random(seed); im=Image.new('RGBA',size,(0,0,0,0));d=ImageDraw.Draw(im,'RGBA')
    for k in range(10):
        x=rng.randint(int(w*.03),int(w*.96));y=rng.randint(int(h*.08),int(h*.9));rr=rng.randint(4,max(8,int(min(w,h)*.028)))
        col=_rgb(palette[1] if k%3==0 else palette[2],rng.randint(70,170))
        d.line((x-rr,y-rr,x+rr,y+rr),fill=col,width=max(2,rr//5))
    return im


def export_scene_assets(plan:dict, folder:Path, *, size:tuple[int,int]|None=None,
                        diffusers_model:Path|None=None, progress:Callable[[str],None]|None=None) -> dict:
    """Persist editable PNG layers and manifest. Does not change original lyrics."""
    if plan.get('format')!='HAY-VisualDesigner' or plan.get('version')!=1:
        raise ValueError('Visual plan không đúng định dạng.')
    if plan.get('aspect') not in ('16:9','9:16') or plan.get('style') not in STYLES:
        raise ValueError('Kiểu visual không hợp lệ.')
    if not plan.get('scenes'):
        raise ValueError('Không có cảnh nào.')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    size=size or ((1280,720) if plan['aspect']=='16:9' else (720,1280))
    if (size[0]*9 != size[1]*16 if plan['aspect']=='16:9' else size[0]*16 != size[1]*9):
        raise ValueError('Kích thước asset không đúng tỷ lệ.')
    palette=PALETTES[plan['style']]
    out={**plan,'canvas':list(size),'assets_version':'v3.8','scenes':[]}
    for i,raw in enumerate(plan['scenes']):
        scene=dict(raw)
        if scene['concept'] not in CONCEPTS or scene['composition'] not in VARIATIONS:
            raise ValueError('Concept / bố cục không hợp lệ.')
        seed=int(hashlib.sha256((plan['lyrics_signature']+str(i)+scene['concept']).encode()).hexdigest()[:8],16)
        target=folder/scene['id'];target.mkdir(exist_ok=True)
        bg=_background_layer(size,palette,seed,scene)
        if diffusers_model is not None:
            # This is genuine optional AI generation only with pre-downloaded local weights.
            bg=generate_local_ai_image(diffusers_model,scene,plan['style'],size)
        obj=_object_layer(size,scene,palette,seed)
        accents=_accent_layer(size,palette,seed+33)
        bg.save(target/'background.png');obj.save(target/'object.png');accents.save(target/'accent.png')
        comp=Image.alpha_composite(Image.alpha_composite(bg,obj),accents)
        comp.convert('RGB').save(target/'composite.jpg',quality=90)
        scene['assets']={key:str((target/filename).relative_to(folder)) for key,filename in [
            ('background','background.png'),('object','object.png'),('accent','accent.png'),('preview','composite.jpg')]}
        scene['prompt']=image_prompt(scene,plan['style'])
        scene['image_engine']='local-diffusers' if diffusers_model else 'procedural-vector'
        out['scenes'].append(scene)
        if progress: progress(f'Đã thiết kế cảnh {i+1}/{len(plan["scenes"])} · {CONCEPTS[scene["concept"]]}')
    (folder/'visual_manifest.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    return out


def render_reel(manifest:dict, folder:Path, dest:Path, *, fps:int=24,
                max_scenes:int|None=None, progress:Callable[[str],None]|None=None) -> Path:
    """Render actual moving layered artwork, scene-timed to LRC, with local FFmpeg."""
    folder=Path(folder);dest=Path(dest);dest.parent.mkdir(parents=True,exist_ok=True)
    scenes=manifest['scenes'] if max_scenes is None else manifest['scenes'][:max_scenes]
    if not scenes: raise ValueError('Storyboard trống.')
    w,h=manifest['canvas'];tmpdir=folder/'_scene_clips';tmpdir.mkdir(exist_ok=True)
    produced=[]
    for idx,scene in enumerate(scenes):
        a,b=scene['start'],scene['end'];duration=max(.05,float(b)-float(a))
        if duration<.06:continue
        inputs=[]
        for layer in ('background','object','accent'):
            path=(folder/scene['assets'][layer]).resolve()
            if not path.is_file() or not path.is_relative_to(folder.resolve()):
                raise ValueError('Thiếu asset hoặc đường dẫn layer không hợp lệ.')
            inputs += ['-loop','1','-framerate',str(fps),'-t',f'{duration:.6f}','-i',str(path)]
        shift=max(6,int(min(w,h)*.012)); dy=max(6,int(min(w,h)*.008))
        filtergraph=(
            '[0:v]format=rgba[base];'
            '[1:v]format=rgba[obj];'
            f"[base][obj]overlay=x='{shift}*sin(t*0.9)':y='{dy}*cos(t*1.1)':format=auto[one];"
            '[2:v]format=rgba[decor];'
            f"[one][decor]overlay=x='{-shift}*sin(t*0.5)':y='{dy}*sin(t*0.7)':format=auto,"
            f'fade=t=in:st=0:d={min(.12,duration*.15):.3f},'
            f'fade=t=out:st={max(0,duration-min(.12,duration*.15)):.3f}:d={min(.12,duration*.15):.3f},'
            'format=yuv420p[out]'
        )
        clip=tmpdir/f'{idx:04d}.mp4'
        cmd=[ffmpeg_path(),'-hide_banner','-loglevel','error','-y',*inputs,
             '-filter_complex',filtergraph,'-map','[out]','-an','-r',str(fps),
             '-c:v','libx264','-preset','veryfast','-crf','21','-pix_fmt','yuv420p',str(clip)]
        r=subprocess.run(cmd,capture_output=True,text=True,errors='replace',**subproc_args())
        if r.returncode or not clip.is_file():
            raise RuntimeError('Render hình ảnh scene thất bại: '+(r.stderr or '')[-750:])
        produced.append(clip)
        if progress:progress(f'Video cảnh {idx+1}/{len(scenes)} · {duration:.1f}s')
    if not produced:raise ValueError('Không có scene clip.')
    listfile=tmpdir/'concat.txt'
    # Paths are controlled by our own clip generator; quote for concat demuxer.
    with listfile.open('w',encoding='utf-8') as f:
        for p in produced:f.write("file '"+str(p.resolve()).replace("'", "'\\''")+"'\n")
    target=dest.with_name(dest.stem+'.partial.mp4')
    cmd=[ffmpeg_path(),'-hide_banner','-loglevel','error','-y','-f','concat','-safe','0',
         '-i',str(listfile),'-an','-c:v','copy','-movflags','+faststart',str(target)]
    r=subprocess.run(cmd,capture_output=True,text=True,errors='replace',**subproc_args())
    if r.returncode or not target.is_file():
        raise RuntimeError('Ghép các cảnh visual thất bại: '+(r.stderr or '')[-750:])
    target.replace(dest)
    if progress:progress('Đã xuất creative scene reel (chưa kèm audio/lyrics).')
    return dest
