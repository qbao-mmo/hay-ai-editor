"""Native Qt timeline: real audio waveform, timed lyric clip lanes, click-to-seek."""
from __future__ import annotations
from pathlib import Path
import math
import subprocess

import numpy as np
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QFont
from PySide6.QtWidgets import QWidget


class AudioLyricTimeline(QWidget):
    def __init__(self, on_seek=None, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(116);self.setMaximumHeight(124)
        self.setCursor(Qt.PointingHandCursor)
        self.duration=0.0;self.playhead=0.0
        self.rows=[];self.peaks=[];self.on_seek=on_seek

    def load_audio(self,audio:Path, duration:float):
        self.duration=max(0.0,float(duration));self.peaks=[]
        try:
            from .core import ffmpeg_path, subproc_args
            cmd=[ffmpeg_path(),'-hide_banner','-loglevel','error',
                 '-i',str(audio),'-vn','-ac','1','-ar','600','-f','f32le','pipe:1']
            result=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  timeout=16,**subproc_args())
            if result.returncode == 0 and result.stdout:
                signal=np.frombuffer(result.stdout,dtype='<f4')
                count=450
                if signal.size:
                    step=math.ceil(signal.size/count)
                    chunks=[signal[i:i+step] for i in range(0,signal.size,step)]
                    values=np.array([float(np.sqrt(np.mean(chunk*chunk))) for chunk in chunks])
                    top=max(float(np.percentile(values,95)),.0001)
                    self.peaks=np.clip(values/top,0,1).tolist()
        except (OSError,ValueError,subprocess.SubprocessError):
            self.peaks=[]  # never draw made-up audio samples
        self.update()

    def set_rows(self,rows):
        self.rows=list(rows or []);self.update()

    def set_playhead(self,t:float):
        self.playhead=max(0.,float(t));self.update()

    def mousePressEvent(self,event):
        if self.duration>0 and self.on_seek:
            x=max(0,min(1,(event.position().x()-12)/max(1,self.width()-24)))
            self.on_seek(round(x*self.duration*1000))
        super().mousePressEvent(event)

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing,True)
        w=float(self.width());h=float(self.height());m=12.
        total=max(self.duration,.01);inner=max(1.,w-2*m)
        p.fillRect(self.rect(),QColor('#f7faf7'))
        p.setFont(QFont('Arial',9))
        p.setPen(QColor('#7e9586'))
        tick=5 if total<=90 else 15 if total<=240 else 30
        t=0
        while t <= total:
            x=m+inner*t/total
            p.drawText(QRectF(x,1,50,15),Qt.AlignLeft,str(int(t//60))+':'+f'{int(t%60):02}')
            p.setPen(QPen(QColor('#e5ede6'),1))
            p.drawLine(round(x),19,round(x),round(h-2))
            p.setPen(QColor('#7e9586'))
            t+=tick
        # Each lyric is a true timestamped lane, not a sample placeholder.
        for index,row in enumerate(self.rows):
            x=m+inner*row.start/total
            end=m+inner*min(row.end,total)/total
            cw=max(2.,end-x)
            color=QColor('#d7ead9') if row.start<=self.playhead<row.end else QColor('#eaf3eb')
            p.setPen(QPen(QColor('#b7d3bb'),1))
            p.setBrush(QBrush(color))
            p.drawRoundedRect(QRectF(x,26,cw-1,29),5,5)
            if cw>53:
                p.setPen(QColor('#396448'))
                text=row.text.replace('\\N',' ')[:40]
                p.drawText(QRectF(x+4,26,cw-8,27),Qt.AlignVCenter|Qt.AlignLeft,
                           p.fontMetrics().elidedText(text,Qt.ElideRight,int(cw-8)))
        # Real waveform samples (or intentionally empty until audio is loaded).
        p.setPen(QPen(QColor('#76aa86'),1.5))
        if self.peaks:
            mid=(h+57)/2
            size=len(self.peaks)
            for i,val in enumerate(self.peaks):
                x=m+inner*i/max(1,size-1)
                amp=2+val*(h-70)/2
                p.drawLine(round(x),round(mid-amp),round(x),round(mid+amp))
        if self.duration>0:
            x=m+inner*min(self.playhead,total)/total
            p.setPen(QPen(QColor('#245c4f'),2))
            p.drawLine(round(x),18,round(x),round(h-3))
            p.setPen(Qt.NoPen);p.setBrush(QColor('#245c4f'))
            p.drawEllipse(QRectF(x-5,14,10,10))
        p.end()
