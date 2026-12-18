"""One project's audio, looping, transitions and spectrum controls."""
from pathlib import Path
import json
import math
import subprocess
import tempfile

DEFAULTS = dict(gain_db=0., fade_in=0., fade_out=0., repeat_count=1,
                crossfade=0., spectrum=False, spectrum_color='#F5E8DA', original_lyrics='',filter_promos=True,show_lyrics=True,background_overlay=None,lyrics_transform=None)


def validate_options(options):
    from .cinematic_lyrics import hex_to_rgb
    from .background_overlay import BackgroundOverlay
    from .lyrics_transform import LyricsTransform
    data = {**DEFAULTS, **(options or {})}
    if set(data)-set(DEFAULTS):raise ValueError('Thiết lập xuất chứa trường không hỗ trợ.')
    for key, low, high in [('gain_db',-30,12),('fade_in',0,10),('fade_out',0,10),('crossfade',0,2)]:
        value=data[key]
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not low<=value<=high:
            raise ValueError('Thiết lập không hợp lệ: '+key)
    if type(data['repeat_count']) is not int or not 1<=data['repeat_count']<=8:raise ValueError('Số lần lặp phải từ 1 đến 8.')
    if type(data['show_lyrics']) is not bool:raise ValueError('Thiết lập lyrics không hợp lệ.')
    if type(data['filter_promos']) is not bool:raise ValueError('Thiết lập lọc ASR không hợp lệ.')
    if type(data['spectrum']) is not bool:raise ValueError('Thiết lập phổ âm không hợp lệ.')
    hex_to_rgb(data['spectrum_color'])
    if not isinstance(data['original_lyrics'],str) or len(data['original_lyrics'])>150000:raise ValueError('Lời gốc quá dài.')
    data['background_overlay']=BackgroundOverlay.from_dict(data['background_overlay']).to_dict()
    data['lyrics_transform']=LyricsTransform.from_dict(data['lyrics_transform']).to_dict()
    return data


def apply_export_options(source, options, *, preview=False, progress=None):
    """Only run a finishing pass when the user enabled a real effect."""
    from .core import ffmpeg_path,subproc_args
    data=validate_options(options)
    repeats=1 if preview else data['repeat_count']
    if not any((data['gain_db'],data['fade_in'],data['fade_out'],data['spectrum'],repeats>1)):
        return Path(source)
    source=Path(source)
    # FFmpeg can probe duration itself through a decode-independent WAV? Use the
    # application's existing media-duration helper, compatible with bundled ffmpeg.
    from .core import ffmpeg_path
    import re
    meta=subprocess.run([ffmpeg_path(),'-hide_banner','-i',str(source)],capture_output=True,**subproc_args())
    match=re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)',meta.stderr.decode('utf-8','replace'))
    if not match:raise RuntimeError('Không đọc được thời lượng video vừa xuất.')
    duration=int(match[1])*3600+int(match[2])*60+float(match[3])
    cross=min(data['crossfade'],duration/3) if repeats>1 else 0.
    if progress:progress(.93,'Đang áp dụng âm lượng, phổ âm và lặp đoạn…')
    with tempfile.TemporaryDirectory(prefix='hay-finish-',dir=source.parent) as folder:
        output=Path(folder)/'finished.mp4'
        command=[ffmpeg_path(),'-hide_banner','-loglevel','error','-nostdin','-y']
        for _ in range(repeats):command += ['-i',str(source)]
        filters=[]
        video='0:v';audio='0:a'
        for i in range(1,repeats):
            v=f'v{i}';a=f'a{i}'
            if cross:
                filters.append(f'[{video}][{i}:v]xfade=transition=fade:duration={cross}:offset={i*(duration-cross)}[{v}]')
                filters.append(f'[{audio}][{i}:a]acrossfade=d={cross}[{a}]')
            else:
                filters.append(f'[{video}][{audio}][{i}:v][{i}:a]concat=n=2:v=1:a=1[{v}][{a}]')
            video,audio=v,a
        total=duration*repeats-cross*(repeats-1)
        af=[f'volume={data["gain_db"]}dB']
        if data['fade_in']:af.append(f'afade=t=in:d={min(data["fade_in"],total)}')
        if data['fade_out']:
            length=min(data['fade_out'],total)
            af.append(f'afade=t=out:st={total-length}:d={length}')
        filters.append(f'[{audio}]'+','.join(af)+'[sound]')
        audio='sound'
        if data['spectrum']:
            filters.append('[sound]asplit=2[aout][waveaudio]')
            # Keep spectral graphics clear of the main lyric and within any ratio.
            size=re.search(r'\b(\d{3,5})x(\d{3,5})\b',meta.stderr.decode('utf-8','replace'))
            width,height=(int(size[1]),int(size[2])) if size else (1280,720)
            wave_width=max(20,round(width*.469)//2*2);wave_height=max(12,round(height*.067)//2*2)
            filters.append(f'[waveaudio]showwaves=s={wave_width}x{wave_height}:mode=cline:colors='+data['spectrum_color'].replace('#','0x')+':r=30,format=rgba,colorkey=0x000000:0.08:0.1[wave]')
            filters.append(f'[{video}][wave]overlay=(W-w)/2:H-h-18:shortest=1[vout]')
            audio,video='aout','vout'
        command += ['-filter_complex',';'.join(filters),'-map',f'[{video}]' if ':' not in video else video,
                    '-map',f'[{audio}]','-c:v','libx264','-preset','veryfast','-crf','19','-pix_fmt','yuv420p',
                    '-c:a','aac','-b:a','192k','-movflags','+faststart',str(output)]
        result=subprocess.run(command,capture_output=True,**subproc_args())
        if result.returncode:raise RuntimeError(result.stderr.decode('utf-8','replace')[-2200:])
        output.replace(source)
    return source


class UnifiedToolsMixin:
    def _apply_approved_template(self):
        from .cinematic_lyrics import LYRIC_COLOR_PRESETS
        if self.doc:self._remember_automation()
        self.style_choice.setCurrentIndex(self.style_choice.findData('chorus_impact'))
        self._set_palette(LYRIC_COLOR_PRESETS['impact'])
        if self.doc:
            for row in self.doc.rows:
                row.visual.font='anton';row.visual.font_path=''
                row.visual.scale=100;row.visual.x=0.;row.visual.y=0.
            self._row_selected();self._accept_edit();self._snapshot_document()
        self.status.setText('Đã áp dụng Chorus Impact cho cùng dự án: audio và timing được giữ nguyên.')

    def _refresh_wall_preview(self):
        from PySide6.QtCore import QProcess,Qt
        from PySide6.QtGui import QPixmap
        from .chorus_impact import prepare_scene,frame_command
        import hashlib
        self._wall_requested_at=self._playhead
        process=getattr(self,'_wall_process',None)
        if process is not None and process.state()!=QProcess.NotRunning:
            return
        if not self.doc:return
        key=hashlib.sha256(json.dumps([self._review_revision,self.doc.visual_mapping(),
            [r.__dict__ | {'visual':r.visual.__dict__} for r in self.doc.rows],
            self.palette.__dict__,self.aspect_choice.currentData()],ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:16]
        if not getattr(self,'_wall_preview_dir',None):self._wall_preview_dir=tempfile.TemporaryDirectory(prefix='hay-live-')
        if getattr(self,'_wall_scene_key',None)!=key:
            self._wall_scene=prepare_scene(Path(self._wall_preview_dir.name)/key,self._render_lines(),
                line_styles=self.doc.visual_mapping(),aspect_ratio=self.aspect_choice.currentData(),palette=self.palette,lyrics_transform=self.lyrics_transform)
            self._wall_scene_key=key
        at=self._playhead;revision=self._review_revision
        command=frame_command(*self._wall_scene,at,self.aspect_choice.currentData())
        process=QProcess(self);self._wall_process=process
        def finished(code,status):
            payload=bytes(process.readAllStandardOutput())
            error=bytes(process.readAllStandardError()).decode('utf-8','replace')
            self._wall_process=None;process.deleteLater()
            if self.style_choice.currentData()!='chorus_impact':return
            if revision==self._review_revision and payload:
                pixmap=QPixmap();pixmap.loadFromData(payload)
                target=self.preview_image.size()
                self.preview_image.setPixmap(pixmap)
            elif error and code:self.preview_image.setText('Preview lỗi: '+error[-350:])
            if abs(getattr(self,'_wall_requested_at',at)-at)>.04 or revision!=self._review_revision:
                self._schedule_live_preview()
        process.finished.connect(finished)
        process.start(command[0],command[1:])

    def _close_wall_preview(self):
        from PySide6.QtCore import QProcess
        process=getattr(self,'_wall_process',None)
        if process is not None and process.state()!=QProcess.NotRunning:
            process.blockSignals(True);process.kill();process.waitForFinished(2000)
        self._wall_process=None
        if getattr(self,'_wall_preview_dir',None):
            self._wall_preview_dir.cleanup();self._wall_preview_dir=None

    def _export_options(self):
        return validate_options(dict(gain_db=self.gain_db.value(),fade_in=self.fade_in.value(),
            fade_out=self.fade_out.value(),repeat_count=self.repeat_count.value(),crossfade=self.loop_crossfade.value(),
            spectrum=self.spectrum_on.isChecked(),spectrum_color=self.spectrum_color.text(),
            original_lyrics=self.original_lyrics_box.toPlainText(),filter_promos=self.asr_filter_promos.isChecked(),show_lyrics=self.show_lyrics.isChecked(),background_overlay=self.background_overlay.to_dict(),lyrics_transform=self.lyrics_transform.to_dict()))

    def _restore_export_options(self, data):
        data=validate_options(data)
        for name in ('gain_db','fade_in','fade_out','repeat_count'):
            getattr(self,name).setValue(data[name])
        self.loop_crossfade.setValue(data['crossfade'])
        self.spectrum_on.setChecked(data['spectrum'])
        self.spectrum_color.setText(data['spectrum_color'])
        self.original_lyrics_box.setPlainText(data['original_lyrics'])
        self.asr_filter_promos.setChecked(data['filter_promos'])
        self.show_lyrics.setChecked(data['show_lyrics'])
        self._restore_background_overlay(data['background_overlay'])
        self._restore_lyrics_transform(data['lyrics_transform'])

    def _build_unified_tools(self):
        from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QDoubleSpinBox,QSpinBox,QCheckBox,QLineEdit
        self.tool_tabs={}
        for key, title in [('audio','Âm thanh'),('spectrum','Phổ âm')]:
            page=QWidget();layout=QVBoxLayout(page)
            self.tool_tabs[key]=self.inspector_tabs.addTab(page,title)
            def text(value):
                label=QLabel(value);label.setWordWrap(True);layout.addWidget(label)
            if key=='audio':
                text('Âm lượng và chuyển đầu/cuối áp dụng cho cùng video đang biên tập.')
                for name,title,lo,hi in [('gain_db','Âm lượng (dB)',-30,12),('fade_in','Vào nhạc (giây)',0,10),('fade_out','Ra nhạc (giây)',0,10),('loop_crossfade','Chuyển giữa các lần lặp (giây)',0,2)]:
                    text(title);control=QDoubleSpinBox();control.setRange(lo,hi);control.setSingleStep(.1);control.valueChanged.connect(self._aspect_changed)
                    setattr(self,name,control);layout.addWidget(control)
                text('Số lần lặp toàn bài khi xuất; lyrics lặp cùng audio.')
                self.repeat_count=QSpinBox();self.repeat_count.setRange(1,8);self.repeat_count.valueChanged.connect(self._aspect_changed);layout.addWidget(self.repeat_count)
                text('Preview xuất một lượt. Chuyển cảnh chỉ áp dụng khi số lần lặp lớn hơn 1.')
            else:
                self.spectrum_on=QCheckBox('Hiện sóng âm ở chân video');self.spectrum_on.toggled.connect(self._aspect_changed);layout.addWidget(self.spectrum_on)
                text('Màu sóng âm (#RRGGBB)')
                self.spectrum_color=QLineEdit('#F5E8DA');self.spectrum_color.editingFinished.connect(self._aspect_changed);layout.addWidget(self.spectrum_color)
                text('Sóng âm lấy từ audio thật, xuất hiện trong bản preview MP4 và bản xuất cuối.')
            layout.addStretch(1)

    def open_project_tool(self,key):
        if key=='visual':self.inspector_tabs.setCurrentIndex(self.footage_tab_index);return
        if key=='background':self.inspector_tabs.setCurrentIndex(self.overlay_tab_index);return
        if key=='lyrics_group':self.inspector_tabs.setCurrentIndex(self.lyrics_group_tab_index);self.lyrics_drag.setChecked(True);return
        aliases={'crossfade':'audio','loop':'audio','ai_lyrics':'source','visual':'source','storyboard':'edit','typography':'style','motion':'motion'}
        key=aliases.get(key,key)
        if key in getattr(self,'tool_tabs',{}):self.inspector_tabs.setCurrentIndex(self.tool_tabs[key])
        elif key=='motion':self.inspector_tabs.setCurrentIndex(4)
        elif key=='lyrics' or key=='edit':self.lyrics_edit_card.show();self.lyrics_table.setFocus();self._mark_stage('edit')
        elif key=='style':self.inspector_tabs.setCurrentIndex(2)
        else:self.inspector_tabs.setCurrentIndex(0)

    def _render_style_changed(self):
        if not hasattr(self,'palette_fields'):return
        if hasattr(self,'background_overlay'):self._overlay_sync_preview()
        if hasattr(self,'lyrics_transform'):self._sync_lyrics_group_preview()
        from .cinematic_lyrics import LYRIC_COLOR_PRESETS
        impact=self.style_choice.currentData()=='chorus_impact'
        if self.palette in (LYRIC_COLOR_PRESETS['impact'],LYRIC_COLOR_PRESETS['original']):
            self._set_palette(LYRIC_COLOR_PRESETS['impact' if impact else 'original'])
        self._update_export_size()
        if hasattr(self,'layout_choice'):
            self.layout_choice.setEnabled(not impact);self.effect_choice.setEnabled(not impact)
        self._aspect_changed()
