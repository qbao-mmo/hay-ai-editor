"""Original kinetic typography presets. Native FFmpeg/libass, no frame-by-frame Python loop.
Samples with audio=None are explicitly motion-only, not an audio transcription.
"""
from dataclasses import dataclass
from pathlib import Path
import subprocess,time,json,math,textwrap,re
from PIL import Image
import numpy as np

PRESETS=('red_wall','paper_cut','electric_echo')
@dataclass
class Line:
    start:float
    end:float
    text:str

def stamp(t):
    c=round(max(0,t)*100);return f'{c//360000}:{c//6000%60:02}:{c//100%60:02}.{c%100:02}'
def escape(text):return text.replace('\\','\\\\').replace('{','\\{').replace('}','\\}').replace('\n','\\N')
def color(hex):return '&H'+hex[4:6]+hex[2:4]+hex[:2]+'&'
def header():return '''[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
ScaledBorderAndShadow: yes
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,DejaVu Sans,100,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
def event(a,b,text,tags='',layer=1):
    return f'Dialogue: {layer},{stamp(a)},{stamp(b)},Main,,0,0,0,,{{{tags}}}{escape(text)}\n'
def drawing(a,b,path,tags='',layer=0):
    return f'Dialogue: {layer},{stamp(a)},{stamp(b)},Main,,0,0,0,,{{\\an7\\pos(0,0)\\p1{tags}}}{path}{{\\p0}}\n'
def background(path,preset):
    colors={'red_wall':(228,29,20),'paper_cut':(237,228,208),'electric_echo':(13,15,48)}
    base=np.zeros((720,1280,3),np.float32);base[:]=colors[preset]
    yy,xx=np.mgrid[:720,:1280];light=np.clip(1-((xx-650)**2/1300**2+(yy-350)**2/1000**2),.60,1)
    base*=light[:,:,None];base+=np.random.default_rng(113).normal(0,2.3,(720,1280,1))
    if preset=='paper_cut':base+=((xx%29==0)|(yy%31==0))[:,:,None]*1.7
    if preset=='electric_echo':
        glow=np.exp(-((xx-950)**2+(yy-180)**2)/80000.)
        base[:,:,0]+=42*glow;base[:,:,2]+=70*glow
    Image.fromarray(np.clip(base,0,255).astype('uint8')).save(path)

def make_ass(preset,lines,seconds=10,motion_only=False):
    if preset not in PRESETS:raise ValueError('Unknown preset')
    out=header()
    ink='171410' if preset=='paper_cut' else '11100F' if preset=='red_wall' else 'F3F1FF'
    # These captions disclose prototype data; they are not present in normal audio rendering.
    if motion_only:
        out+=event(0,seconds,'THỬ CHUYỂN ĐỘNG / CHỮ LẤY TỪ TÊN FILE',f'\\an7\\pos(48,30)\\fs15\\b0\\c{color(ink)}',20)
        out+=event(0,seconds,'CHƯA GHÉP AUDIO GỐC',f'\\an1\\pos(48,690)\\fs14\\b0\\c{color(ink)}',20)
    for i,line in enumerate(lines):
        a=max(0,line.start);b=min(seconds,line.end)
        if b<=a:continue
        d=round((b-a)*1000);words=line.text.upper().split();groups=textwrap.wrap(' '.join(words),width=12) or ['']
        if preset=='red_wall':
            # A typographic wall: small context lanes plus a large, asymmetrical headline.
            text='\n'.join(groups);size=min(200,500/max(1,len(groups)),1050/max(1,max(map(len,groups)))/.81)
            x=610+(-1 if i%2 else 1)*85
            out+=event(a,b,' '.join(words),f'\\an5\\move(640,660,640,65)\\fs48\\fscx115\\fsp14\\c{color("6B130D")}\\alpha&H70&\\fad(100,180)',0)
            out+=event(a,b,text,f'\\an5\\move({x+80},380,{x-35},340)\\fs{size:.0f}\\fscx108\\fscy105\\c{color(ink)}\\frz{-3 if i%2 else 2}\\fad(70,80)\\t(0,180,\\fscx121\\fscy116)\\t(180,{d},\\fscx107\\fscy102)',3)
            out+=event(a,b,f'0{i+1}',f'\\an9\\pos(1220,72)\\fs32\\b0\\c{color(ink)}',4)
            # Fast diagonal cut bar is spatial punctuation, not a color-only variation.
            out+=drawing(a,a+.16,'m 0 0 l 1280 0 1280 50 0 50',f'\\c{color(ink)}\\move(0,600,0,-100)',8)
        elif preset=='paper_cut':
            out+=drawing(a,b,'m 74 160 l 1180 118 1210 555 104 605',f'\\c{color("E0D4BA")}',0)
            out+=event(a,b,'FIELD NOTES / 0'+str(i+1),f'\\an7\\pos(105,112)\\fs21\\fsp5\\b0\\c{color(ink)}',2)
            paper_size=min(115,1000/max(1,len(' '.join(words[:max(1,len(words)//2)])),len(' '.join(words[max(1,len(words)//2):])))/.75)
            out+=event(a,b,' '.join(words[:max(1,len(words)//2)]),f'\\an7\\move(-600,210,110,210,0,260)\\fs{paper_size:.0f}\\fscx88\\c{color(ink)}\\frz3\\fad(70,90)',4)
            # A separate cut-paper block carries the second phrase.
            out+=drawing(a+.18,b,'m 110 380 l 1185 355 1195 515 120 540',f'\\c{color(ink)}\\fad(80,100)',3)
            out+=event(a+.18,b,' '.join(words[max(1,len(words)//2):]) or words[-1],f'\\an5\\move(720,470,660,445)\\fs{paper_size*.94:.0f}\\fscx86\\c{color("F5EDD9")}\\frz2\\fad(80,100)',5)
            out+=event(a,b,'TYPE STUDY / PAPER CUT',f'\\an1\\pos(110,615)\\fs17\\b0\\fsp2\\c{color(ink)}',2)
        else:
            # Echo tunnel: outline type forms depth; solid word rides through its center.
            for k in range(4):
                y=135+k*145
                out+=event(a,b,' '.join(words),f'\\an5\\move({-220 if k%2 else 1450},{y},{1450 if k%2 else -220},{y})\\fs120\\fscx90\\bord1.5\\1a&HFF&\\3c{color("635DB4")}\\3a&H55&\\fad(80,80)',0)
            out+=drawing(a,b,'m 82 80 l 1198 80 1198 640 82 640 82 80',f'\\1a&HFF&\\bord2\\3c{color("7068EF")}',1)
            for j,word in enumerate(words):
                onset=a+(b-a)*j/len(words);end=min(b,onset+(b-a)/len(words)+.09)
                size=min(235,1020/max(1,len(word))/.68)
                out+=event(onset,end,word,f'\\an5\\pos(640,360)\\fs{size:.0f}\\c{color("F5EFFF")}\\bord2\\3c{color("AA82EF")}\\shad0\\fscx135\\fscy135\\t(0,160,\\fscx100\\fscy100)\\fad(35,60)',6)
                out+=drawing(onset,end,'m 380 492 l 900 492 900 502 380 502',f'\\c{color("D75FDB")}\\fad(20,80)',5)
    return out

def render(output,preset,lines,*,audio=None,start=0,seconds=10,fps=30,ffmpeg='ffmpeg',motion_only=False,assets=None,fonts_dir=None):
    output=Path(output);folder=output.parent;folder.mkdir(parents=True,exist_ok=True)
    assets=Path(assets or folder/'assets');assets.mkdir(parents=True,exist_ok=True)
    bg=assets/(preset+'.png');background(bg,preset)
    ass=assets/(output.stem+'.ass');ass.write_text(make_ass(preset,lines,seconds,motion_only),encoding='utf-8')
    def filtpath(p):return str(p.resolve()).replace('\\','/').replace(':','\\:').replace("'",r"\'")
    fonts=Path(fonts_dir) if fonts_dir else Path('/usr/share/fonts/truetype/dejavu')
    vf=f"ass=filename='{filtpath(ass)}'"
    if fonts.exists():vf+=f":fontsdir='{filtpath(fonts)}'"
    command=[ffmpeg,'-hide_banner','-loglevel','error','-y','-loop','1','-framerate',str(fps),'-i',str(bg)]
    if audio:command+=['-ss',str(start),'-i',str(audio)]
    command+=['-t',str(seconds),'-vf',vf,'-r',str(fps),'-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p']
    if audio:command+=['-map','0:v','-map','1:a:0','-c:a','aac','-b:a','192k']
    else:command+=['-an']
    command+=['-movflags','+faststart',str(output)]
    then=time.perf_counter();result=subprocess.run(command,capture_output=True,text=True)
    if result.returncode:raise RuntimeError(result.stderr[-1800:])
    return {'file':str(output),'render_seconds':round(time.perf_counter()-then,3),'duration':seconds,'fps':fps,'source_audio':str(audio) if audio else None,'motion_only':motion_only}

if __name__=='__main__':
    folder=Path('work/kinetic-prototypes')
    # This is the user-provided filename phrase, not ASR or invented song lyrics.
    lines=[Line(0,2.7,"WHY'D YOU"),Line(2.7,5.3,'MAKE ME'),Line(5.3,7.8,'FEEL THIS'),Line(7.8,10,'WAY')]
    results=[render(folder/(key+'.mp4'),key,lines,motion_only=True) for key in PRESETS]
    (folder/'render-report.json').write_text(json.dumps(results,indent=2))
    print(json.dumps(results,indent=2))


def select_excerpt(audio,seconds=10,ffmpeg='ffmpeg',rows=None):
    """Choose a 10s region with supplied lyric coverage, otherwise audio energy.
    Energy is not vocal/chorus recognition; report the selection method explicitly.
    """
    audio=Path(audio)
    metadata=subprocess.run([ffmpeg,'-hide_banner','-i',str(audio)],capture_output=True,text=True)
    import re
    found=re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)',metadata.stderr)
    if not found:raise ValueError('Không đọc được thời lượng audio.')
    duration=int(found[1])*3600+int(found[2])*60+float(found[3]);length=min(float(seconds),duration)
    if length<=0:raise ValueError('Audio rỗng.')
    if rows:
        choices=[max(0,min(duration-length,float(row.start))) for row in rows]
        def score(start):return sum(max(0,min(start+length,r.end)-max(start,r.start)) for r in rows)
        chosen=max(choices,key=score)
        return chosen,length,'Đoạn có nhiều thời lượng lyrics nhất trong timeline đang nạp'
    command=[ffmpeg,'-v','error','-i',str(audio),'-vn','-ac','1','-ar','1000','-f','f32le','pipe:1']
    result=subprocess.run(command,capture_output=True)
    if result.returncode:raise RuntimeError(result.stderr.decode(errors='replace')[-1000:])
    mono=np.frombuffer(result.stdout,dtype='<f4');block=200
    count=len(mono)//block
    if not count:return 0,length,'Audio quá ngắn; dùng từ đầu'
    rms=np.sqrt(np.mean(mono[:count*block].reshape(count,block)**2,axis=1))
    window=max(1,min(len(rms),round(length/.2)))
    power=np.convolve(rms,np.ones(window)/window,mode='valid')
    # An energetic excerpt helps inspect typography with music; it is not a chorus detector.
    chosen=min(duration-length,float(np.argmax(power))*.2)
    return chosen,length,'Đoạn có năng lượng âm thanh cao; chưa xác định vocal/điệp khúc'


def generate_samples(audio,folder,*,rows=None,seconds=10,ffmpeg='ffmpeg',progress=None,fonts_dir=None):
    """Local source -> automatic cut -> 3 actual MP4s with the source audio.
    No web service, upload, API billing or full-length render is required.
    """
    from datetime import datetime
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    start,length,method=select_excerpt(audio,seconds,ffmpeg,rows)
    cache=folder/'.motion-cache';cache.mkdir(exist_ok=True)
    clip=cache/'audio-excerpt.wav'
    if progress:progress(f'Cắt {start:.2f}s → {start+length:.2f}s · '+method)
    cut=subprocess.run([ffmpeg,'-v','error','-y','-ss',str(start),'-i',str(audio),'-t',str(length),'-vn','-c:a','pcm_s16le',str(clip)],capture_output=True)
    if cut.returncode:raise RuntimeError(cut.stderr.decode(errors='replace')[-1000:])
    if rows:
        lines=[Line(max(0,r.start-start),min(length,r.end-start),r.text) for r in rows if r.start<start+length and r.end>start]
        text_source='Lyrics trong timeline; chưa đánh giá độ khớp với giọng hát'
    else:
        title=Path(audio).stem
        title=re.sub(r'(?i)[_\s-]+demo$','',title).replace('_',' ').strip()
        words=title.split();chunks=[' '.join(words[i:i+2]) for i in range(0,len(words),2)] or ['YOUR SONG']
        lines=[Line(i*length/len(chunks),(i+1)*length/len(chunks),chunk) for i,chunk in enumerate(chunks)]
        text_source='Dùng tên file để thử thiết kế; không phải lyrics nhận diện'
    results=[]
    for index,preset in enumerate(PRESETS):
        if progress:progress(f'Render mẫu {index+1}/3 · '+preset)
        results.append(render(folder/(preset+'.mp4'),preset,lines,audio=clip,seconds=length,ffmpeg=ffmpeg,fonts_dir=fonts_dir,assets=cache))
    report={'audio':str(audio),'selection_start':start,'selection_seconds':length,'selection_method':method,'text_source':text_source,'outputs':results}
    (folder/'.sample-info.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'THONG_TIN_MAU.txt').write_text(f"Ba mẫu: Poster chữ lớn / Paper Cut / Electric Echo\nAudio: {Path(audio).name}\nĐoạn: {start:.2f}s – {start+length:.2f}s\n{method}\n{text_source}\nAudio gốc được giữ nguyên.\n",encoding='utf-8')
    return report
