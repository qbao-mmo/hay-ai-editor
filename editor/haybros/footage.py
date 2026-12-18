"""Non-destructive footage library and two-track editing model. Original files stay intact."""
from __future__ import annotations
from dataclasses import dataclass,field,asdict,replace
from pathlib import Path
import math,re,subprocess,json,uuid,shutil

IMAGES={'.png','.jpg','.jpeg','.webp','.bmp'}
VIDEOS={'.mp4','.mov','.m4v','.mkv','.webm','.avi','.mts'}
EXTENSIONS=IMAGES|VIDEOS

def uid():return uuid.uuid4().hex
def number(value,name,lo,hi):
    if isinstance(value,bool) or not isinstance(value,(float,int)) or not math.isfinite(value) or not lo<=value<=hi:
        raise ValueError(name+' không hợp lệ.')
    return float(value)

@dataclass
class MediaAsset:
    id:str
    path:str
    kind:str
    duration:float=0.
    width:int=0
    height:int=0

    @classmethod
    def probe(cls,path):
        from .core import ffmpeg_path,subproc_args
        path=Path(path).expanduser().resolve()
        if not path.is_file() or path.suffix.lower() not in EXTENSIONS:raise ValueError('Không đọc được ảnh/video: '+str(path))
        if path.suffix.lower() in IMAGES:
            from PIL import Image,ImageOps
            with Image.open(path) as im:w,h=ImageOps.exif_transpose(im).size
            return cls(uid(),str(path),'image',0.,w,h)
        ff=ffmpeg_path();probe=shutil.which('ffprobe')
        if probe:
            result=subprocess.run([probe,'-v','error','-select_streams','v:0','-show_streams','-show_format','-of','json',str(path)],capture_output=True,timeout=30,**subproc_args())
            try:
                data=json.loads(result.stdout);stream=data['streams'][0]
                duration=float(stream.get('duration') or data['format']['duration']);w,h=int(stream['width']),int(stream['height'])
                rotation=float(next((s.get('rotation',0) for s in stream.get('side_data_list',[]) if 'rotation' in s),stream.get('tags',{}).get('rotate',0)))
                if abs(rotation)%180==90:w,h=h,w
                if duration>0:return cls(uid(),str(path),'video',duration,w,h)
            except (ValueError,KeyError,IndexError):pass
        result=subprocess.run([ff,'-hide_banner','-i',str(path)],capture_output=True,timeout=30,**subproc_args())
        text=result.stderr.decode('utf-8','replace')
        stamp=re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)',text)
        size=re.search(r'Video:.*?\b(\d{2,5})x(\d{2,5})\b',text)
        if not stamp or not size:raise ValueError('Video thiếu hình/thời lượng hợp lệ: '+path.name)
        duration=int(stamp[1])*3600+int(stamp[2])*60+float(stamp[3]);w,h=map(int,size.groups())
        angle=re.search(r'rotation of (-?[\d.]+)',text)
        if angle and abs(float(angle[1]))%180==90:w,h=h,w
        return cls(uid(),str(path),'video',duration,w,h)

@dataclass
class FootageClip:
    id:str
    asset_id:str
    start:float
    duration:float
    inpoint:float=0.
    track:int=0
    speed:float=1.
    fit:str='fill'
    scale:float=1.
    x:float=.5
    y:float=.5
    opacity:float=1.
    fade_in:float=0.
    fade_out:float=0.
    loop:bool=False

    @property
    def end(self):return self.start+self.duration

@dataclass
class FootageSequence:
    assets:list[MediaAsset]=field(default_factory=list)
    clips:list[FootageClip]=field(default_factory=list)

    @property
    def duration(self):return max((clip.end for clip in self.clips),default=0.)
    def asset(self,id):return next(asset for asset in self.assets if asset.id==id)
    def clip(self,id):return next(clip for clip in self.clips if clip.id==id)
    def validate(self,*,files=False):
        if len(self.assets)>500 or len(self.clips)>2000:raise ValueError('Dự án vượt 500 media / 2000 clip.')
        ids=set();used={c.asset_id for c in self.clips if isinstance(c.asset_id,str)}
        for asset in self.assets:
            if not isinstance(asset.id,str) or not asset.id or asset.id in ids:raise ValueError('ID media trùng/không hợp lệ.')
            ids.add(asset.id)
            if asset.kind not in ('image','video') or not isinstance(asset.path,str) or Path(asset.path).suffix.lower() not in EXTENSIONS:raise ValueError('Media không hợp lệ.')
            number(asset.duration,'Thời lượng nguồn',0,604800)
            if asset.kind=='video' and asset.duration<=0:raise ValueError('Video không có thời lượng.')
            if files and asset.id in used and not Path(asset.path).is_file():raise FileNotFoundError('Thiếu footage: '+asset.path)
        clip_ids=set()
        for clip in self.clips:
            if not isinstance(clip.id,str) or not clip.id or clip.id in clip_ids or not isinstance(clip.asset_id,str) or clip.asset_id not in ids:raise ValueError('Clip mất liên kết media hoặc trùng ID.')
            clip_ids.add(clip.id);asset=self.asset(clip.asset_id)
            number(clip.start,'Vị trí clip',0,604800);number(clip.duration,'Độ dài clip',.04,604800)
            number(clip.inpoint,'Điểm vào nguồn',0,604800);number(clip.speed,'Tốc độ',.25,4)
            number(clip.scale,'Tỷ lệ',.1,4);number(clip.x,'X',-2,3);number(clip.y,'Y',-2,3)
            number(clip.opacity,'Độ trong',0,1);number(clip.fade_in,'Fade vào',0,clip.duration);number(clip.fade_out,'Fade ra',0,clip.duration)
            if type(clip.track) is not int or clip.track not in (0,1) or clip.fit not in ('fill','fit'):raise ValueError('Track / cách khung hình không hợp lệ.')
            if type(clip.loop) is not bool:raise ValueError('Thiết lập lặp clip không hợp lệ.')
            if asset.kind=='video' and not clip.loop and clip.inpoint+clip.duration*clip.speed>asset.duration+.035:raise ValueError('Clip vượt cuối video nguồn; giảm điểm vào hoặc thời lượng.')
        for track in (0,1):
            clips=sorted((c for c in self.clips if c.track==track),key=lambda c:c.start)
            if any(a.end>b.start+.001 for a,b in zip(clips,clips[1:])):raise ValueError('Clip chồng trên cùng track. Đưa clip lên V2 hoặc chọn vùng trống.')
        return self

    def append(self,asset_id,*,start=None,track=0):
        asset=self.asset(asset_id)
        duration=4. if asset.kind=='image' else asset.duration
        if start is None:start=max((c.end for c in self.clips if c.track==track),default=0.)
        clip=FootageClip(uid(),asset.id,float(start),duration,track=track,scale=.4 if track else 1.)
        self.clips.append(clip)
        try:self.validate()
        except Exception:self.clips.remove(clip);raise
        return clip

    def update(self,id,**values):
        old=self.clip(id);new=replace(old,**values);index=self.clips.index(old);self.clips[index]=new
        try:self.validate()
        except Exception:self.clips[index]=old;raise
        return new

    def split(self,id,at):
        clip=self.clip(id);left=at-clip.start
        if left<.04 or clip.duration-left<.04:raise ValueError('Đặt playhead bên trong clip, cách mép ít nhất 0.04 giây.')
        right=replace(clip,id=uid(),start=at,inpoint=clip.inpoint+left*clip.speed,duration=clip.duration-left,fade_in=0.,fade_out=min(clip.fade_out,clip.duration-left))
        self.update(id,duration=left,fade_out=0.,fade_in=min(clip.fade_in,left));self.clips.append(right);self.validate();return right

    def delete(self,id,ripple=False):
        clip=self.clip(id);self.clips.remove(clip)
        if ripple:
            for item in self.clips:
                if item.track==clip.track and item.start>=clip.end-.001:item.start=max(0.,item.start-clip.duration)
        self.validate()

    def pack(self,track=0):
        position=0.
        for clip in sorted((c for c in self.clips if c.track==track),key=lambda c:c.start):clip.start=position;position=clip.end
        self.validate()

    def to_dict(self):return asdict(self)

    @classmethod
    def from_dict(cls,data):
        if not isinstance(data,dict) or set(data)-{'assets','clips'}:raise ValueError('Dữ liệu footage không hợp lệ.')
        try:result=cls([MediaAsset(**a) for a in data.get('assets',[])],[FootageClip(**c) for c in data.get('clips',[])])
        except (TypeError,KeyError) as exc:raise ValueError('Dữ liệu footage không hợp lệ.') from exc
        return result.validate()


def frame_count(seconds,fps):
    """A partial final frame is retained; floating integer boundaries stay stable."""
    number(seconds,'Khoảng dựng',.000001,604800)
    number(fps,'FPS',1,120)
    return max(1,math.ceil(seconds*fps-1e-7))


def decoder_command(sequence,width,height,fps,start,seconds,*,png=False,script=None):
    """Shared compositor for scrubbing and final rendering. Clips' original audio is muted."""
    from .core import ffmpeg_path
    sequence.validate(files=True)
    count=frame_count(seconds,fps)
    command=[ffmpeg_path(),'-hide_banner','-loglevel','error','-nostdin','-xerror','-filter_complex_threads','2',
             '-f','lavfi','-i',f'color=c=black:s={width}x{height}:r={fps}:d={(count+1)/fps:.9f}']
    graph=['[0:v]format=rgba,setpts=PTS-STARTPTS[base0]'];base='base0';index=0
    for clip in sorted(sequence.clips,key=lambda c:(c.track,c.start)):
        a=max(start,clip.start);b=min(start+seconds,clip.end)
        if b<=a:continue
        asset=sequence.asset(clip.asset_id);index+=1;offset=a-clip.start;length=b-a
        lookback=0.
        if asset.kind=='image':command+=['-loop','1','-framerate',str(fps),'-t',str(length),'-i',asset.path]
        else:
            desired=clip.inpoint+offset*clip.speed
            if clip.loop:desired%=asset.duration
            # Near EOF an accurate input seek can discard the final visible frame.
            # Decode a short tail behind it, then trim after extending its real last frame.
            lookback=min(1.,desired) if desired>asset.duration-1. else 0.
            command+=(['-stream_loop','-1'] if clip.loop else [])+['-threads','1','-ss',f'{desired-lookback:.8f}','-t',f'{length*clip.speed+lookback+.25:.8f}','-i',asset.path]
        boxw=max(2,round(width*clip.scale)//2*2);boxh=max(2,round(height*clip.scale)//2*2)
        sizing=(f'scale={boxw}:{boxh}:force_original_aspect_ratio=increase,crop={boxw}:{boxh}' if clip.fit=='fill' else
                f'scale={boxw}:{boxh}:force_original_aspect_ratio=decrease,format=rgba,pad={boxw}:{boxh}:(ow-iw)/2:(oh-ih)/2:color=black@0')
        lead=f'tpad=stop_mode=clone:stop_duration=1,setpts=PTS-STARTPTS,trim=start={lookback:.8f},' if asset.kind=='video' else ''
        filters=f'[{index}:v]{lead}setpts=(PTS-STARTPTS)/{clip.speed:.8f}+{offset:.8f}/TB,{sizing},setsar=1,format=rgba'
        filters+=f',colorchannelmixer=aa={clip.opacity:.6f}'
        if clip.fade_in:filters+=f',fade=t=in:st=0:d={clip.fade_in:.6f}:alpha=1'
        if clip.fade_out:filters+=f',fade=t=out:st={clip.duration-clip.fade_out:.6f}:d={clip.fade_out:.6f}:alpha=1'
        filters+=f',setpts=PTS-STARTPTS+{a-start:.8f}/TB,fps={fps}[clip{index}]';graph.append(filters)
        x=round(width*clip.x-boxw/2);y=round(height*clip.y-boxh/2)
        graph.append(f'[{base}][clip{index}]overlay=x={x}:y={y}:eof_action=pass:repeatlast=0:enable=\'gte(t,{a-start:.8f})*lt(t,{b-start:.8f})\'[base{index}]')
        base=f'base{index}'
    graph.append(f'[{base}]format=rgb24[out]');text=';'.join(graph)
    if script:
        Path(script).write_text(text,encoding='utf-8')
    command+=['-filter_complex',text]
    # FFmpeg 7 otherwise assumes 25 fps for rawvideo from a complex filtergraph.
    # A 15-second/60fps render then ends at 375/900 frames (~40% in the UI).
    # Bound by frame count instead of -t: fractional tails must not lose a frame.
    command+=['-map','[out]','-an','-r',str(fps),'-fps_mode','cfr','-frames:v','1' if png else str(count)]
    if png:command+=['-f','image2pipe','-vcodec','png','pipe:1']
    else:command+=['-pix_fmt','rgb24','-f','rawvideo','pipe:1']
    return command


class FootageReader:
    """Decode only the active interval's one/two layers, with bounded memory."""
    def __init__(self,sequence,width,height,fps,start,seconds):
        import tempfile
        self.sequence=sequence;self.width=width;self.height=height;self.fps=fps;self.start=start
        self.total=frame_count(seconds,fps);self.index=0;self.process=None;self.log=None
        self.temp=tempfile.TemporaryDirectory(prefix='hay-footage-')
        self.boundaries=sorted({0,self.total}|{min(self.total,max(0,math.ceil((time-start)*fps-1e-7))) for clip in sequence.clips for time in (clip.start,clip.end)})
        self.segment_end=0
        sequence.validate(files=True)
        for asset in sequence.assets:
            used=[c for c in sequence.clips if c.asset_id==asset.id]
            if used and asset.kind=='video':
                actual=MediaAsset.probe(asset.path)
                if any(not c.loop and c.inpoint+c.duration*c.speed>actual.duration+.05 for c in used):
                    raise ValueError('Video nguồn đã ngắn hơn clip đang sửa: '+asset.path)

    def _stop(self):
        if self.process:
            self.process.stdout.close()
            try:code=self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:self.process.kill();code=self.process.wait()
            self.log.seek(0);error=self.log.read().decode('utf-8','replace')[-2000:];self.log.close();self.process=None
            if code:raise RuntimeError('Không dựng được footage: '+error)

    def read(self):
        from .core import subproc_args
        if self.index>=self.total:return None
        if self.index>=self.segment_end:
            self._stop()
            import tempfile
            self.segment_end=next(value for value in self.boundaries if value>self.index)
            count=self.segment_end-self.index
            command=decoder_command(self.sequence,self.width,self.height,self.fps,self.start+self.index/self.fps,count/self.fps,
                script=Path(self.temp.name)/'scene.txt')
            self.log=tempfile.TemporaryFile();self.process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=self.log,**subproc_args())
        size=self.width*self.height*3;data=bytearray()
        while len(data)<size:
            part=self.process.stdout.read(size-len(data))
            if not part:break
            data.extend(part)
        if len(data)!=size:
            self._stop()
            sources=', '.join(Path(a.path).name for a in self.sequence.assets if any(c.asset_id==a.id for c in self.sequence.clips))
            raise RuntimeError(f'Footage dừng tại khung {self.index}/{self.total} ({self.fps} fps). Nguồn: {sources[:300]}. Đã đọc {len(data)}/{size} byte của khung hiện tại.')
        self.index+=1
        if self.index==self.segment_end:self._stop()
        from PIL import Image
        return Image.frombytes('RGB',(self.width,self.height),bytes(data))

    def close(self):
        try:
            if self.process:
                if self.process.poll() is None:self.process.kill()
                self.process.wait();self.process.stdout.close();self.log.close();self.process=None
        finally:self.temp.cleanup()
