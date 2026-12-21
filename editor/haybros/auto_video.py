"""HAY Auto Video: isolated audio -> plan -> kinetic scene render.

This is a local deterministic reference-style renderer. It is *not* an autonomous
AI art director. Whisper is optional for lyric transcription; if unavailable,
rendered visuals contain NO fabricated lyrics. No image input is required.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import numpy as np
from .lyrics import find_lyrics, parse_lyrics, ai_runtime_status, transcript_to_files
from . import reference_kinetic as art

SUPPORTED = {'.wav', '.mp3', '.flac', '.m4a', '.aac', '.ogg'}
DESIGN_NAMES = ('Portal', 'Fragmented letters', 'Type bridge', 'Typographic tension', 'Paper-cut type')


@dataclass
class Shot:
    start: float
    end: float
    design: int
    text: str = ''
    energy: float = 0.5


@dataclass
class AutoPlan:
    audio: str
    duration: float
    lyrics_source: str | None
    lyrics_verified: bool
    source_mode: str
    shots: list[Shot]
    seed: int
    version: str = 'auto-0.1'

    def to_dict(self):
        return {**asdict(self), 'shots':[asdict(s) for s in self.shots]}


def _ffmpeg():
    from .core import ffmpeg_path
    return ffmpeg_path()


def _run(args: list[str]) -> subprocess.CompletedProcess:
    from .core import subproc_args
    return subprocess.run(args, capture_output=True, text=True, errors='replace', **subproc_args())


def audio_duration(path: Path) -> float:
    path = Path(path)
    if not path.is_file() or path.suffix.lower() not in SUPPORTED:
        raise ValueError('Chọn file âm thanh WAV/MP3/FLAC/M4A/AAC/OGG hợp lệ.')
    ff = Path(_ffmpeg())
    probe = str(ff.with_name('ffprobe')) if ff.name.lower().startswith('ffmpeg') and ff.with_name('ffprobe').exists() else (shutil.which('ffprobe') or 'ffprobe')
    try:
        p = _run([probe,'-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(path)])
    except FileNotFoundError:
        p = None
    if p is not None and p.returncode == 0:
        try:
            duration = float(p.stdout.strip())
        except ValueError:
            duration = 0.0
    else:
        duration = 0.0
    if duration <= 0:
        # imageio-ffmpeg bundles ffmpeg but not ffprobe on macOS. The file metadata
        # printed by ffmpeg -i is sufficient for WAV, MP3, FLAC and M4A files.
        meta = _run([_ffmpeg(), '-hide_banner', '-i', str(path)])
        match = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', meta.stderr)
        if not match:
            raise RuntimeError('Không đọc được thời lượng audio (FFmpeg): ' + meta.stderr[-500:])
        duration = int(match.group(1))*3600 + int(match.group(2))*60 + float(match.group(3))
    if not (0.1 < duration < 60*60*8): raise ValueError('Thời lượng audio không hợp lệ.')
    return duration


def _quick_audio_features(audio: Path, duration: float, *, progress=None):
    """Read *entire* audio at 4 kHz; analyze RMS dynamics without large ML stack."""
    cmd=[_ffmpeg(),'-v','error','-i',str(audio),'-vn','-ac','1','-ar','4000','-f','f32le','pipe:1']
    from .core import subproc_args
    p=subprocess.run(cmd,capture_output=True,**subproc_args())
    if p.returncode: raise RuntimeError('Không phân tích được audio: '+p.stderr.decode(errors='replace')[-500:])
    mono=np.frombuffer(p.stdout,dtype='<f4')
    if not mono.size: raise ValueError('File âm thanh rỗng.')
    chunk=400 # 100ms at 4kHz
    n=mono.size//chunk
    if not n: return [0.0],[0.0]
    data=mono[:n*chunk].reshape(n,chunk)
    rms=np.sqrt(np.mean(data*data,axis=1)+1e-9)
    # avoid music with long silence causing quantile artefacts
    smoothed=np.convolve(rms,np.ones(5)/5,mode='same')
    scale=max(.001,float(np.percentile(smoothed,90)))
    e=np.clip(smoothed/scale,0,1.4)
    onset=np.maximum(0,np.diff(smoothed,prepend=smoothed[0]))
    return e.astype(float).tolist(), onset.astype(float).tolist()


def _lyric_text(raw: str, max_chars: int=25) -> str:
    """Select a legible phrase. Never substitute filename as lyrics."""
    txt=raw.replace('\\N',' ').strip().upper()
    txt=re.sub(r'\s+',' ',txt)
    txt=''.join(ch for ch in txt if ch.isprintable())
    if len(txt)<=max_chars: return txt
    words=txt.split(' ')
    out=[]
    for word in words:
        if out and len(' '.join(out+[word]))>max_chars: break
        out.append(word)
    return (' '.join(out) or txt[:max_chars]).strip()


def _design_for_lyric(text: str, ordinal: int, seed: int) -> int:
    lower=text.casefold()
    patterns=[(1,('love','heart','yêu','thương')), (2,('run','away','die','death','chạy','đi')), (3,('we','together','us','chúng ta','cùng')), (4,('baby','born','child','em bé')), (0,('i ','alone','mình','tôi'))]
    for design,keys in patterns:
        if any(term in lower for term in keys): return design
    return (ordinal + seed % 5) % 5


def _energy_at(rms: list[float], start: float, end: float) -> float:
    a=min(len(rms)-1,max(0,int(start*10)))
    b=min(len(rms),max(a+1,int(end*10)))
    return float(np.clip(np.mean(rms[a:b]),0,1.3))


def _segment_shots(lines, duration, energy, seed):
    """Fill the whole timeline, including intros/outros and instrumental gaps."""
    shots=[]
    cursor=0.0
    def add_interval(start,end,text):
        nonlocal shots
        # 4s max shot, prevents long static scenes
        total=end-start
        if total<.12: return
        count=max(1,math.ceil(total/4.3))
        for i in range(count):
            a=start+total*i/count
            b=start+total*(i+1)/count
            word=_lyric_text(text)
            d=_design_for_lyric(word,len(shots),seed) if word else (len(shots)+seed%5)%5
            shots.append(Shot(round(a,4),round(b,4),d,word,_energy_at(energy,a,b)))
    for line in lines:
        a=min(duration,max(0,float(line.start)))
        b=min(duration,max(a,float(line.end)))
        if a>=duration:break
        if a>cursor+.15: add_interval(cursor,a,'')
        a=max(a,cursor)
        if b>a+.12:add_interval(a,b,line.text)
        cursor=max(cursor,b)
    if cursor<duration: add_interval(cursor,duration,'')
    return shots


def build_plan(audio: Path, *, lyrics_file: Path|None=None, auto_transcribe: bool=True,
               progress: Callable[[str],None]|None=None, model_size: str='medium', language: str|None=None,
               lyrics_output_dir: Path|None=None, original: str|None=None,filter_promos:bool=True) -> AutoPlan:
    audio=Path(audio).resolve()
    duration=audio_duration(audio)
    digest=hashlib.sha256()
    with audio.open('rb') as f:
        digest.update(f.read(1024*1024))
    seed=int(digest.hexdigest()[:8],16)
    lyrics=Path(lyrics_file) if lyrics_file else find_lyrics(audio)
    if lyrics is not None and not lyrics.exists():
        raise FileNotFoundError(str(lyrics))
    source_mode='provided_timeline' if lyrics else 'instrumental_no_lyrics'
    if lyrics is None and auto_transcribe:
        from .vocal_bridge import is_experiment
        ok = is_experiment(model_size) or ai_runtime_status()[0]
        if ok:
            if progress: progress('Tạo lyrics tự động bằng Whisper trên máy…')
            import uuid
            target=Path(lyrics_output_dir) if lyrics_output_dir else audio.parent
            target.mkdir(parents=True,exist_ok=True)
            from .lyric_exports import new_lyric_base,primary_lyric_output
            base=new_lyric_base(target,audio)
            from .asr_process import transcribe_isolated
            generated,count,_,_=transcribe_isolated(audio,base,model_size=model_size,language=language,original=original,filter_promos=filter_promos,formats=('lrc','srt'),profile='music',progress=progress)
            if count>0:
                lyrics=primary_lyric_output(generated);source_mode='local_whisper_unverified'
    if progress: progress('Phân tích toàn bộ audio và phân cảnh…')
    rms,_=_quick_audio_features(audio,duration)
    lines=parse_lyrics(lyrics,duration) if lyrics else []
    shots=_segment_shots(lines,duration,rms,seed)
    if not shots: raise RuntimeError('Không lập được storyboard.')
    return AutoPlan(str(audio),duration,str(lyrics) if lyrics else None,
                    source_mode=='provided_timeline',source_mode,shots,seed)


def save_plan(plan: AutoPlan,path: Path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(plan.to_dict(),ensure_ascii=False,indent=2),encoding='utf-8')
    return path


def shot_at(plan: AutoPlan,t: float) -> Shot:
    # binary search for long songs
    from bisect import bisect_right
    starts=[s.start for s in plan.shots]  # small list; safe per frame, cached by caller in render
    return plan.shots[min(len(starts)-1,max(0,bisect_right(starts,t)-1))]


def make_frame(plan:AutoPlan,t:float, width:int=960,height:int=540):
    """Portrait is composed from the full 16:9 scene but re-cropped; currently test landscape only."""
    if (width,height)!=(960,540):
        raise ValueError('Renderer tham chiếu hiện chỉ nghiệm thu 16:9; 9:16 chưa đạt chất lượng.')
    shot=shot_at(plan,t)
    u=(t-shot.start)/max(.1,shot.end-shot.start)
    frame=art.render_shot(shot.design,shot.text,u)
    return frame


def render_video(plan: AutoPlan, output: Path, *, start:float=0.0, seconds:float|None=None,
                 fps:int=24, progress:Callable[[float,str],None]|None=None,
                 cancel:threading.Event|None=None,resolution:str|None=None) -> Path:
    """Render real frames, FFmpeg mux original audio. Never draws a guessed title/lyric."""
    start=max(0.0,float(start)); dur=min(plan.duration-start, float(seconds) if seconds is not None else plan.duration)
    if not (dur>.1): raise ValueError('Khoảng thời gian video không hợp lệ.')
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    partial=output.with_suffix('.partial.mp4')
    cmd=[_ffmpeg(),'-hide_banner','-loglevel','error','-y',
         '-f','rawvideo','-vcodec','rawvideo','-s','960x540','-pix_fmt','rgb24','-r',str(fps),'-i','pipe:0',
         '-ss',f'{start:.5f}','-t',f'{dur:.5f}','-i',plan.audio,
         '-map','0:v:0','-map','1:a:0','-c:v','libx264','-preset','veryfast','-crf','19',
         '-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-shortest',
         '-movflags','+faststart',str(partial)]
    if resolution is not None:
        from .export_settings import dimensions
        width,height=dimensions('16:9',resolution)
        index=cmd.index('-c:v');cmd[index:index]=['-vf',f'scale={width}:{height}:flags=lanczos']
    # No stderr PIPE deadlock on extended full-song render.
    import tempfile
    from .core import subproc_args
    total=max(1,math.ceil(dur*fps))
    with tempfile.TemporaryFile() as err:
        p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=err,**subproc_args())
        try:
            for i in range(total):
                if cancel and cancel.is_set(): raise InterruptedError('Đã hủy render theo yêu cầu.')
                ts=min(plan.duration-.0001,start+i/fps)
                im=make_frame(plan,ts)
                p.stdin.write(np.asarray(im,dtype=np.uint8).tobytes())
                if progress and (i%fps==0 or i==total-1):progress(i/total,f'{ts:.1f}s / {plan.duration:.1f}s')
            p.stdin.close()
            rc=p.wait()
            if rc:
                err.seek(0)
                raise RuntimeError('FFmpeg render lỗi: '+err.read().decode(errors='replace')[-1800:])
            partial.replace(output)
            if progress: progress(1.0,'Đã xuất video và ghép audio gốc')
            return output
        except (Exception,BaseException):
            try:p.stdin.close()
            except Exception:pass
            if p.poll() is None:
                p.kill();p.wait()
            partial.unlink(missing_ok=True)
            raise
