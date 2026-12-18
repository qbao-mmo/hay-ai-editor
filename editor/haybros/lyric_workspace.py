"""Editable Cinematic Lyrics timeline. Keeps original audio and imported file untouched.

Word timing is preserved when only spelling changes; a change in token count is
explicitly re-timed within its own line. No automatic interpolation affects other
lines.  Project sidecar stores visual edits separately from standard LRC.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
import json
import math
import re

from .lyrics import LyricLine, parse_lyrics
from .cinematic_lyrics import accepted_lines


def stamp(t: float) -> str:
    t=max(0.0, float(t))
    c=round(t*100)
    return f'{c//6000:02}:{(c//100)%60:02}.{c%100:02}'


def read_stamp(value: str) -> float:
    value=value.strip().replace(',', '.')
    m=re.fullmatch(r'(?:(\d+):)?(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?', value)
    if m:
        h,mins,sec,frac=m.groups()
        return int(h or 0)*3600+int(mins)*60+int(sec)+int((frac or '0').ljust(3,'0'))/1000
    m=re.fullmatch(r'(\d+):(\d{2})(?:\.(\d{1,3}))?', value)
    if m:
        mins,sec,frac=m.groups()
        return int(mins)*60+int(sec)+int((frac or '0').ljust(3,'0'))/1000
    raise ValueError('Thời gian phải là MM:SS.xx hoặc HH:MM:SS.xxx')


@dataclass
class LyricVisual:
    font: str = 'serif'  # serif, sans, mono
    emphasis: int = -1  # -1 = auto-detect; otherwise the exact word index
    scale: int = 100  # 30...160 % of original typography
    x: float = 0.0  # normalized displacement from placement default
    y: float = 0.0  # normalized displacement from placement default
    effect: str = 'rise'
    layout: str = 'cinematic'
    font_path: str = ''

    def validate(self, word_count: int):
        if self.layout not in ('cinematic','karaoke','subtitle','outline'):raise ValueError('Bố cục chữ không hợp lệ')
        if not isinstance(self.font_path,str) or (self.font_path and Path(self.font_path).suffix.lower() not in ('.ttf','.otf')):raise ValueError('Font tùy chỉnh phải là TTF/OTF')
        if self.font not in ('serif','sans','mono','display','condensed','italic','anton'):raise ValueError('Font chỉ hỗ trợ Serif / Sans / Mono')
        if self.effect not in ('rise','fade','pop','typewriter'):raise ValueError('Hiệu ứng chữ không hợp lệ')
        if not (30<=self.scale<=160):raise ValueError('Cỡ chữ ngoài giới hạn 30–160%')
        if not (-.30<=self.x<=.30 and -.22<=self.y<=.22):raise ValueError('Vị trí ngoài vùng an toàn')
        if self.emphasis < -1 or self.emphasis >= word_count:raise ValueError('Chỉ số từ nhấn không hợp lệ')


@dataclass
class LyricsRow:
    start: float
    end: float
    text: str
    words: list[tuple[float,str]] = field(default_factory=list)
    visual: LyricVisual = field(default_factory=LyricVisual)
    timing_source: str = 'imported'

    def validate(self, duration: float):
        if not (math.isfinite(self.start) and math.isfinite(self.end)):raise ValueError('Thời gian không hợp lệ')
        if not (0 <= self.start < self.end <= duration+.001):raise ValueError('Thời gian dòng vượt thời lượng bài hát')
        if not self.text.strip():raise ValueError('Dòng lyrics rỗng')
        if self.timing_source not in ('imported','line_only','estimated','manual','asr','forced'):raise ValueError('Nguồn timing không hợp lệ')
        times=[float(t) for t,_ in self.words]
        if any(not math.isfinite(t) for t in times):raise ValueError('Timestamp từng từ không hữu hạn')
        if any(not (self.start-.001 <= t < self.end+.001) for t in times):raise ValueError('Timestamp từng từ nằm ngoài dòng')
        if times!=sorted(times):raise ValueError('Timestamp từng từ phải tăng dần')
        self.visual.validate(len(self.text.split()))

    def replace_text(self, new_text: str) -> bool:
        """Returns True when the new token count requires local re-timing."""
        new_text=' '.join(new_text.split())
        if not new_text:raise ValueError('Lời hát không được để trống')
        old_words=self.words[:]
        old_tokens=[w.strip() for _,w in old_words if w.strip()]
        tokens=new_text.split()
        retimed = len(tokens)!=len(old_tokens)
        if old_words and len(tokens)==len(old_words):
            self.words=[(t,token) for (t,_),token in zip(old_words,tokens)]
        else:
            # Never synthesize timing outside the line; signal the change in UI.
            interval=(self.end-self.start)/max(1,len(tokens))
            self.words=[(round(self.start+i*interval,3), token) for i,token in enumerate(tokens)]
        if retimed:self.timing_source='estimated'
        self.text=new_text
        if self.visual.emphasis >= len(tokens):self.visual.emphasis=-1
        return retimed

    def change_interval(self, start:float, end:float):
        old_start,old_end=self.start,self.end
        if end<=start:raise ValueError('Thời gian kết thúc phải sau bắt đầu')
        if old_end<=old_start:raise ValueError('Dòng cũ không hợp lệ')
        old_d=old_end-old_start
        self.words=[(round(start+max(0.0,min(1.0,(t-old_start)/old_d))*(end-start),3),w)
                    for t,w in self.words]
        self.start,self.end=float(start),float(end)
        self.timing_source='manual'


@dataclass
class LyricsProject:
    duration: float
    rows: list[LyricsRow]
    excluded_count: int = 0

    @classmethod
    def load(cls, lyrics_path: Path, duration:float):
        original=parse_lyrics(lyrics_path,duration)
        lines=accepted_lines(original)
        rows=[]
        for row in lines:
            words=[(float(t),str(word).strip()) for t,word in row.words if str(word).strip()]
            # Enhanced-LRC exports sometimes place the first word slightly ahead
            # of the line marker. Respect that earliest sung-word timestamp.
            earliest=min((t for t,_ in words),default=row.start)
            start=earliest if 0 <= row.start-earliest <= .30 else row.start
            end=max(row.end,max((t+.10 for t,_ in words),default=row.end))
            rows.append(LyricsRow(start,min(duration,end),row.text,words,timing_source='imported' if words else 'line_only'))
        return cls(duration, rows, excluded_count=len(original)-len(lines))

    def validate(self):
        if not math.isfinite(self.duration) or self.duration<=0:raise ValueError('Thời lượng dự án không hợp lệ')
        if not self.rows:raise ValueError('Chưa có lyrics')
        for row in self.rows:row.validate(self.duration)
        if any(a.start > b.start for a,b in zip(self.rows,self.rows[1:])):
            raise ValueError('Dòng lyrics phải xếp theo thời gian tăng dần')

    def insert_after(self, index: int):
        before=self.rows[index] if self.rows and index>=0 else None
        following=self.rows[index+1] if before and index+1<len(self.rows) else None
        start=before.end+.01 if before else 0.
        limit=following.start if following else self.duration
        if limit-start<.30:
            raise ValueError('Không đủ khoảng trống giữa hai câu. Hãy chỉnh thời gian để tạo chỗ trước.')
        end=min(limit-.01,start+1.5)
        words=['Lời','hát','mới']
        times=[round(start+(end-start)*i/len(words),2) for i in range(len(words))]
        self.rows.insert(index+1,LyricsRow(start,end,' '.join(words),list(zip(times,words)),timing_source='estimated'))

    def to_lrc(self) -> str:
        self.validate()
        output=['[re: HAY AI Editor · Edited Lyrics]']
        for row in self.rows:
            prefix=f'[{stamp(row.start)}]'
            if row.words:
                # Enhanced LRC: preserve the sequence and original onset time.
                content=''.join(f'<{stamp(t)}>{" " if i else ""}{word}' for i,(t,word) in enumerate(row.words))
            else:content=row.text
            output.append(prefix+content)
        return '\n'.join(output)+'\n'

    def to_srt(self) -> str:
        self.validate()
        def srt_time(t):
            ms=round(t*1000)
            return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
        return '\n\n'.join(f'{i}\n{srt_time(row.start)} --> {srt_time(row.end)}\n{row.text}' for i,row in enumerate(self.rows,1))+'\n'

    def save(self, target:Path):
        target=Path(target);target.parent.mkdir(parents=True,exist_ok=True)
        payload=self.to_srt() if target.suffix.lower()=='.srt' else self.to_lrc()
        from .project_store import atomic_write
        return atomic_write(target,payload,encoding='utf-8-sig')

    def save_visuals(self,target:Path):
        target=Path(target);target.parent.mkdir(parents=True,exist_ok=True)
        data={'schema':1,'rows':[{'start':round(row.start,3),'visual':asdict(row.visual)} for row in self.rows]}
        from .project_store import atomic_write
        return atomic_write(target,json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')

    def load_visuals(self,target:Path):
        target=Path(target)
        if not target.is_file():return
        data=json.loads(target.read_text(encoding='utf-8'))
        if data.get('schema')!=1:raise ValueError('Phiên bản thiết lập lyrics không hỗ trợ')
        for row,item in zip(self.rows,data.get('rows',[])):
            if abs(row.start-float(item['start']))<.011:
                row.visual=LyricVisual(**item['visual'])
                row.visual.validate(len(row.text.split()))

    def visual_mapping(self) -> dict[str,dict]:
        return {f'{round(r.start,2):.3f}':asdict(r.visual) for r in self.rows if r.visual!=LyricVisual()}
