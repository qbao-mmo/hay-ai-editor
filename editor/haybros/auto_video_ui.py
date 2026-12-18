"""Unified HAY music editor: automatic lyrics and manual editing share one project."""
from __future__ import annotations

from pathlib import Path
from dataclasses import replace
from PySide6.QtCore import Qt, QThread, Signal, QUrl, QSettings
from PySide6.QtGui import QPixmap, QDesktopServices, QColor, QAction
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QStackedWidget, QFileDialog, QProgressBar, QFrame, QMessageBox, QComboBox, QLineEdit, QColorDialog, QGridLayout, QScrollArea,
)

from .auto_video import build_plan, render_video, save_plan, audio_duration
from .cinematic_lyrics import (CinematicOptions, LyricPalette, LYRIC_COLOR_PRESETS,
    hex_to_rgb, rgb_to_hex, render_cinematic, accepted_lines, draw_cinematic_frame)
from .lyrics import find_lyrics, parse_lyrics
from .ui_qt import APP_NAME, AUDIO_EXT
from .modern_workspace import ModernAutoVideoMixin


class AudioDrop(QFrame):
    dropped=Signal(str)
    def __init__(self):
        super().__init__();self.setAcceptDrops(True)
        self.setStyleSheet('QFrame {border:1px dashed #A6C9AD;border-radius:12px;background:#F2F8F0;}')
        lay=QVBoxLayout(self);lay.setContentsMargins(20,26,20,26)
        title=QLabel('Thả audio vào đây');title.setStyleSheet('font-size:15px;font-weight:700;border:0;color:#315E40;')
        title.setAlignment(Qt.AlignCenter)
        sub=QLabel('WAV · MP3 · FLAC · M4A')
        sub.setObjectName('subtle');sub.setAlignment(Qt.AlignCenter);sub.setStyleSheet('border:0;color:#748C77;')
        lay.addWidget(title);lay.addWidget(sub)
    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls() and any(Path(u.toLocalFile()).suffix.lower() in AUDIO_EXT for u in e.mimeData().urls()):e.acceptProposedAction()
        else:e.ignore()
    def dragMoveEvent(self,e):
        if e.mimeData().hasUrls():e.acceptProposedAction()
    def dropEvent(self,e):
        paths=[Path(u.toLocalFile()) for u in e.mimeData().urls()]
        valid=[p for p in paths if p.is_file() and p.suffix.lower() in AUDIO_EXT]
        if valid:self.dropped.emit(str(valid[0]));e.acceptProposedAction()


class AutoRenderWorker(QThread):
    status=Signal(str)
    progress=Signal(int,str)
    completed=Signal(object,str,bool)
    failed=Signal(str)
    def __init__(self,audio:Path,folder:Path,preview:bool,plan=None,lyrics_file=None,style="cinematic",visual=None,placement="left",palette=None,line_styles=None,aspect_ratio="16:9",fps=30,lyric_lines=None,asr_model='medium',asr_language=None,export_options=None,resolution='1080p',footage=None,preview_start=None):
        super().__init__()
        self.audio,self.folder,self.preview,self.plan=audio,folder,preview,plan
        self.lyrics_file=lyrics_file
        self.style=style;self.visual=visual;self.placement=placement
        self.palette=palette or LyricPalette()
        self.line_styles=line_styles or {}
        self.aspect_ratio=aspect_ratio;self.fps=fps;self.lyric_lines=lyric_lines
        self.asr_model=asr_model;self.asr_language=asr_language;self.export_options=export_options or {}
        self.resolution=resolution;self.footage=footage;self.preview_start=preview_start
    def run(self):
        try:
            show_lyrics=self.export_options.get('show_lyrics',True)
            if not show_lyrics:
                from .auto_video import AutoPlan
                duration=max(audio_duration(self.audio) if self.audio else 0.,self.footage.duration if self.footage else 0.)
                plan=AutoPlan(str(self.audio or ''),duration,None,False,'instrumental_no_lyrics',[],0)
            else:plan=self.plan or build_plan(self.audio,lyrics_file=self.lyrics_file,auto_transcribe=True,progress=self.status.emit,model_size=self.asr_model,language=self.asr_language,lyrics_output_dir=self.folder/'Lyrics',original=self.export_options.get('original_lyrics') or None,filter_promos=self.export_options.get('filter_promos',True))
            if show_lyrics and plan.source_mode=='instrumental_no_lyrics':
                raise RuntimeError('Chưa có lyrics và chưa tạo được bằng AI local. Bấm Cài / sửa AI Lyrics trong tab Nguồn rồi tạo lyrics lại. Không xuất video với lời hát bị thiếu.')
            self.folder.mkdir(parents=True,exist_ok=True)
            save_plan(plan,self.folder/((self.audio.stem if self.audio else 'Video')+'.autovideo.storyboard.json'))
            label='PREVIEW' if self.preview else 'FULL'
            mode={'chorus_impact':'CHORUS_IMPACT','cinematic':'CINEMATIC'}.get(self.style,'KINETIC')
            render_resolution='720p' if self.preview else self.resolution
            dest=self.folder/((self.audio.stem if self.audio else 'Video')+f'_AUTO_{mode}_{label}_{render_resolution}_{self.aspect_ratio.replace(":","x")}.mp4')
            # The preview is picked from the start of the song; 15 s means the *real* audio excerpt.
            total_duration=max(plan.duration,self.footage.duration if self.style=='cinematic' and self.footage else 0.)
            duration=min(15.,total_duration) if self.preview else None
            # Preview starts near first meaningful lyric, skipping recognized ASR artefacts.
            lines=self.lyric_lines if self.lyric_lines is not None else (accepted_lines(parse_lyrics(Path(plan.lyrics_source),plan.duration)) if plan.lyrics_source else [])
            first_vocal=next((line.start for line in lines if line.text),0.)
            clip_start=max(0.,first_vocal-.4) if self.preview and first_vocal>12 else 0.
            if self.preview and self.preview_start is not None:clip_start=max(0.,min(self.preview_start,total_duration-.04))
            duration=min(duration or total_duration,total_duration-clip_start)
            if self.style=='chorus_impact':
                from .chorus_impact import render as render_impact
                from .lyrics_transform import LyricsTransform
                result=render_impact(self.audio,lines,dest,start=clip_start,seconds=duration,line_styles=self.line_styles,
                    aspect_ratio=self.aspect_ratio,palette=self.palette,fps=self.fps,resolution=render_resolution,
                    progress=lambda p,s:self.progress.emit(round(p*90),s),lyrics_transform=LyricsTransform.from_dict(self.export_options.get('lyrics_transform')))
            elif self.style=='cinematic':
                if show_lyrics and plan.lyrics_source is None:raise RuntimeError('Cinematic Lyrics cần file LRC/SRT có timeline')
                opts=CinematicOptions(placement=self.placement,visual=self.visual,palette=self.palette)
                from .background_overlay import BackgroundOverlay
                opts=replace(opts,line_styles=self.line_styles,aspect_ratio=self.aspect_ratio,lyric_lines=self.lyric_lines if show_lyrics else [],resolution=render_resolution,footage=self.footage,background_overlay=BackgroundOverlay.from_dict(self.export_options.get('background_overlay')))
                from .lyrics_transform import LyricsTransform
                opts=replace(opts,lyrics_transform=LyricsTransform.from_dict(self.export_options.get('lyrics_transform')))
                result=render_cinematic(self.audio,Path(plan.lyrics_source) if plan.lyrics_source else None,dest,
                    start=clip_start,seconds=duration,
                    options=opts,
                    fps=self.fps,
                    progress=lambda p,s:self.progress.emit(round(p*100),s))
            else:
                result=render_video(plan,dest,start=clip_start,seconds=duration,fps=self.fps,resolution=render_resolution,
                    progress=lambda p,s:self.progress.emit(round(p*100),s))
            from .unified_tools import apply_export_options
            result=apply_export_options(result,self.export_options,preview=self.preview,
                progress=lambda p,s:self.progress.emit(round(p*100),s))
            self.completed.emit(plan,str(result),self.preview)
        except Exception as exc:self.failed.emit(str(exc))


class AutoVideoPanel(ModernAutoVideoMixin, QWidget):
    projectOpened=Signal(str)
    def __init__(self):
        super().__init__()
        self.audio=None;self.lyrics_file=None;self.plan=None;self.preview_path=None;self.approved=False;self.worker=None
        self.doc=None;self._dirty=False;self._project_dirty=False;self._last_good=None
        self.visual=None
        self._init_footage();self.setAcceptDrops(True)
        self.settings=QSettings('HAY Entertainment','HAY AI Editor')
        saved={}
        for role in ('body','headline','emphasis','accent'):
            value=self.settings.value('CinematicPalette/'+role,'')
            try:
                if value:saved[role]=hex_to_rgb(str(value))
            except ValueError:
                pass
        self.palette=LYRIC_COLOR_PRESETS['impact']
        self.palette_fields={}
        self.palette_buttons={}
        self.folder=Path(str(self.settings.value('Export/folder',str(Path.home()/'Videos'/'HAYBros'/'AutoVideo')))).expanduser()
        self.last_render_path=self.settings.value('Export/last_render','') or None
        self._review_revision=0
        self._build()

    def dragEnterEvent(self,event):
        from .footage import EXTENSIONS
        if event.mimeData().hasUrls() and any(Path(url.toLocalFile()).suffix.lower() in EXTENSIONS|set(AUDIO_EXT) for url in event.mimeData().urls()):event.acceptProposedAction()
    def dropEvent(self,event):
        from .footage import EXTENSIONS
        paths=[url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        audio=next((path for path in paths if Path(path).suffix.lower() in AUDIO_EXT),None)
        if audio:self.set_audio(audio)
        footage=[path for path in paths if Path(path).suffix.lower() in EXTENSIONS]
        if footage:self._import_footage(footage,drop=(self._playhead,0))
        event.acceptProposedAction()

    def _build(self):
        # v3.17: real PySide6 studio matching approved beige/burgundy concept.
        self.build_modern()

    def _refresh_color_buttons(self):
        for role,button in self.palette_buttons.items():
            color=rgb_to_hex(getattr(self.palette,role))
            button.setStyleSheet(f'background:{color};color:{color};border:1px solid #686067;border-radius:6px;')

    def _save_palette(self):
        for role in ('body','headline','emphasis','accent'):
            self.settings.setValue('CinematicPalette/'+role,rgb_to_hex(getattr(self.palette,role)))

    def _set_palette(self,palette):
        self.palette=palette
        self._project_dirty=True
        self._save_palette()
        for role,field in self.palette_fields.items():
            field.setText(rgb_to_hex(getattr(palette,role)))
            field.setStyleSheet('')
        self._refresh_color_buttons()
        self._invalidate_preview()
        self._schedule_live_preview()

    def _apply_palette_preset(self,index):
        preset=self.palette_preset.itemData(index)
        if preset in LYRIC_COLOR_PRESETS:
            self._set_palette(LYRIC_COLOR_PRESETS[preset])

    def _pick_lyric_color(self,role):
        initial=QColor(rgb_to_hex(getattr(self.palette,role)))
        chosen=QColorDialog.getColor(initial,self,'Chọn màu '+role)
        if not chosen.isValid():return
        self.palette_fields[role].setText(chosen.name().upper())
        self._update_lyric_color(role)

    def _update_lyric_color(self,role):
        from dataclasses import replace
        field=self.palette_fields[role]
        try:
            color=hex_to_rgb(field.text())
        except ValueError:
            field.setStyleSheet('border:2px solid #D65C60;')
            self.status.setText('Màu không hợp lệ: dùng mã #RRGGBB')
            return
        field.setStyleSheet('')
        self.palette=replace(self.palette,**{role:color})
        self._save_palette()
        self._refresh_color_buttons()
        idx=self.palette_preset.findData('custom')
        if idx>=0:
            self.palette_preset.blockSignals(True)
            self.palette_preset.setCurrentIndex(idx)
            self.palette_preset.blockSignals(False)
        self._invalidate_preview()
        self._schedule_live_preview()

    def pick_visual(self):
        filename=QFileDialog.getOpenFileName(self,'Chọn hình / footage cho Cinematic Lyrics','',
               'Visual (*.png *.jpg *.jpeg *.webp *.bmp *.mp4 *.mov *.webm *.mkv)')[0]
        if filename:
            self.visual=Path(filename).resolve()
            self.visual_name.setText(self.visual.name)
            self._last_visual_frame=None
            self._invalidate_preview()
            self._schedule_live_preview()

    def pick_audio(self):
        name=QFileDialog.getOpenFileName(self,'Chọn một bài hát','','Audio (*.mp3 *.wav *.flac *.m4a *.ogg *.aac)')[0]
        if name:self.set_audio(name)

    def set_audio(self,name):
        if self._footage_busy():return
        if getattr(self,"lyrics_worker",None) and self.lyrics_worker.isRunning():return
        try:
            path=Path(name).resolve(); dur=audio_duration(path)
        except Exception as exc: QMessageBox.warning(self,'Auto Video',str(exc));return
        if self.audio and not self._allow_replace():return
        if self._footage_playing:self._toggle_footage_clock()
        self._auto_undo=None;self.undo_auto_btn.setEnabled(False)
        if not getattr(self,'_loading_project',False) and not self.footage.assets:self._project_path=None
        self.audio=path
        if not getattr(self,'_loading_project',False):self.original_lyrics_box.clear()
        self._audio_duration_cache=dur
        self.align_btn.setEnabled(True)
        self.motion_samples_btn.setEnabled(True)
        self.projectOpened.emit(str(path))
        saved_source=self._edited_target()
        from .project_store import legacy_lyric_path
        legacy_source=legacy_lyric_path(self.folder,path,'edited.lrc')
        self.lyrics_file=(saved_source if saved_source.is_file() else
                          legacy_source if legacy_source.is_file() else find_lyrics(path))
        if self.lyrics_file and self.lyrics_file.suffix.lower()=='.lrc' and self.lyrics_file.with_suffix('.srt').is_file():
            try:
                candidate=parse_lyrics(self.lyrics_file,dur)
                if not any(line.words for line in candidate):self.lyrics_file=self.lyrics_file.with_suffix('.srt')
            except (OSError,ValueError):pass  # _load_document reports invalid imports without crashing source selection.
        self.lyrics_name.setText((self.lyrics_file.name+' · Đã tìm thấy lyrics') if self.lyrics_file else 'Chưa có lyrics · bấm Tạo lyrics từ audio')
        self._invalidate_preview()
        self.name.setText(f'{path.name}  ·  {dur:.1f} giây')
        if hasattr(self,'project_header'):self.project_header.setText(path.stem)
        self.status.setText('Đã nhận audio. Chọn tạo preview để kiểm tra trước.')
        self.ai_create_btn.setEnabled(True)
        self.preview_btn.setEnabled(True);self.approve_btn.setEnabled(False);self.full_btn.setEnabled(False)
        self.open_video.setEnabled(False);self.progress.setValue(0)
        self.preview_image.setText('Chưa render preview')
        self._dirty=False;self._project_dirty=False
        self._load_document()
        self.audio_timeline.load_audio(self.audio,dur)
        if self._player:
            from PySide6.QtCore import QUrl
            self._player.setSource(QUrl.fromLocalFile(str(self.audio)))
        self._playhead=next((r.start+.35 for r in self.doc.rows if r.text),0.0) if self.doc else 0.0
        self._sync_scrubber();self._snapshot_document();self._schedule_live_preview()
        if self.footage.assets and not getattr(self,'_loading_project',False):self._project_dirty=True

    def pick_lyrics(self):
        if not self.audio:
            QMessageBox.information(self,'Chọn audio trước','Hãy chọn file audio trước khi chọn LRC / SRT.')
            return
        filename=QFileDialog.getOpenFileName(self,'Chọn file lời hát có thời gian','','Lyrics (*.lrc *.srt)')[0]
        if not filename:return
        path=Path(filename).resolve()
        try:
            parse_lyrics(path,self._duration())
        except Exception as exc:
            QMessageBox.warning(self,'Lyrics không hợp lệ',str(exc));return
        if not self._allow_replace():return
        self.lyrics_file=path
        self.lyrics_name.setText(path.name+' · Đã chọn thủ công')
        self._dirty=False;self._project_dirty=False
        self._load_document()
        self._snapshot_document()
        self._invalidate_preview()
        self._schedule_live_preview()

    def _current_palette(self):
        # Ensure manually typed values are committed before the render thread starts.
        return LyricPalette(**{role:hex_to_rgb(field.text())
                               for role,field in self.palette_fields.items()})

    def _duration(self):
        return getattr(self,'_audio_duration_cache',None) if self.audio else None

    def _invalidate_preview(self):
        self._review_revision+=1
        self.plan=None;self.approved=False;self.preview_path=None
        self.approve_btn.setEnabled(False);self.full_btn.setEnabled(False);self.open_video.setEnabled(False)
        self.progress.setValue(0)
        if not self.doc and not self.footage.clips:self.preview_image.setText('Chọn lyrics để xem trước')
        self.preview_btn.setEnabled(bool(self.audio or self.footage.clips))

    def render_preview(self):self._render(True)
    def render_full(self):
        if not self.approved:
            QMessageBox.warning(self,'Chưa duyệt','Xem và duyệt preview trước khi render toàn bài.');return
        self._render(False)

    def approve(self):
        if not self.preview_path or not Path(self.preview_path).exists():return
        self.approved=True;self.approve_btn.setEnabled(False);self.full_btn.setEnabled(True)
        self.status.setText('Đã duyệt preview · Có thể render toàn bộ bài hát')

    def _render(self,preview):
        if self._footage_busy():return
        if getattr(self,"lyrics_worker",None) and self.lyrics_worker.isRunning():return
        if not (self.audio or self.footage.clips) or (self.worker and self.worker.isRunning()):return
        if not self.audio and self.show_lyrics.isChecked():
            QMessageBox.information(self,'Lyrics','Nạp audio để tạo lyrics, hoặc tắt Hiện lyrics trong tab Footage.');return
        if self.style_choice.currentData()=='kinetic' and self.aspect_choice.currentData()!='16:9':
            QMessageBox.information(self,'Định dạng video','Chọn Lyrics Studio để xuất video dọc hoặc vuông.');return
        self.progress.setValue(0)
        self.preview_btn.setEnabled(False);self.full_btn.setEnabled(False)
        try:
            palette=self._current_palette()
            export_options=self._export_options()
            if not export_options['show_lyrics']:self.style_choice.setCurrentIndex(self.style_choice.findData('cinematic'))
        except ValueError as exc:
            QMessageBox.warning(self,'Màu lyrics',str(exc))
            self.preview_btn.setEnabled(True)
            return
        # Never render stale source lyrics: edits are committed to an owned copy.
        if self.doc and (self._dirty or not self.lyrics_file or self.lyrics_file!=self._edited_target()):
            if self._save_edits() is None:
                self.preview_btn.setEnabled(bool(self.audio or self.footage.clips))
                return
        styles=self.doc.visual_mapping() if self.doc else {}
        self.worker=AutoRenderWorker(self.audio,self.folder,preview,self.plan,self.lyrics_file,
                        self.style_choice.currentData(),self.visual,self.placement.currentData(),palette,styles,
                        self.aspect_choice.currentData(),self.fps_choice.currentData(),self._render_lines(),
                        self.asr_model.currentData(),self.asr_language.currentData(),export_options,self.resolution_choice.currentData(),__import__('copy').deepcopy(self.footage) if self.footage.clips else None,self._footage_preview_start if preview else None)
        self._footage_preview_start=None
        self.worker.review_revision=self._review_revision
        self.worker.status.connect(self.status.setText)
        self.worker.progress.connect(lambda p,s:(self.progress.setValue(p),self.status.setText(s)))
        self.worker.completed.connect(self._done);self.worker.failed.connect(self._failed)
        self.worker.start()

    def _done(self,plan,path,preview):
        if Path(path).is_file():
            self.last_render_path=str(Path(path).resolve())
            self.settings.setValue('Export/last_render',self.last_render_path)
            self.render_folder_btn.setEnabled(True)
            self.render_folder_btn.setToolTip('Bản xuất gần nhất: '+self.last_render_path)
        # A render completing after lyrics/style changes is NOT valid for approval.
        if getattr(self.worker,'review_revision',-1)!=self._review_revision:
            self.preview_btn.setEnabled(bool(self.audio or self.footage.clips))
            self.approve_btn.setEnabled(False);self.full_btn.setEnabled(False)
            self.status.setText('Preview đã cũ do lyrics/thiết kế thay đổi; hãy render lại.')
            return
        self.progress.setValue(100)
        self.plan=plan;self.preview_btn.setEnabled(True)
        if not self.doc and plan.lyrics_source and Path(plan.lyrics_source).is_file():
            self.lyrics_file=Path(plan.lyrics_source)
            self._load_document()
            self._show_lyric_exports(self.lyrics_file)
            self._snapshot_document()
        if preview:
            self.preview_path=path;self.approved=False
            self.approve_btn.setEnabled(True);self.open_video.setEnabled(True)
            self.full_btn.setEnabled(False)
            self._show_frame(path)
        else:
            self.preview_path=path;self.open_video.setEnabled(True)
            self.full_btn.setEnabled(True)
        source={'provided_timeline':'Lyrics LRC/SRT có sẵn',
                'local_whisper_unverified':'Whisper tạo lyrics — cần kiểm tra',
                'instrumental_no_lyrics':'Footage · lyrics tắt'}[plan.source_mode]
        self.status.setText('Hoàn tất: '+Path(path).name+' · '+source)
        QMessageBox.information(self,'HAY Auto Video',f'Video đã xuất:\n{path}\n\nLyrics: {source}')

    def _show_frame(self,path):
        import tempfile,subprocess
        from .core import ffmpeg_path
        import uuid
        output=Path(tempfile.gettempdir())/('hay-preview-'+uuid.uuid4().hex+'.jpg')
        subprocess.run([ffmpeg_path(),'-v','error','-y','-i',str(path),'-vf','thumbnail=30','-frames:v','1',str(output)],capture_output=True)
        if output.is_file():self.preview_image.setPixmap(QPixmap(str(output)))
        output.unlink(missing_ok=True)

    def _failed(self,msg):
        self.preview_btn.setEnabled(bool(self.audio or self.footage.clips));self.full_btn.setEnabled(self.approved)
        self.status.setText('Lỗi: '+msg[:180]);QMessageBox.warning(self,'Auto Video lỗi',msg[-1500:])

    def _open(self,path):
        if path and Path(path).exists():QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


# One visible workspace; all built-in templates share source media and timing.
from .studio_theme import STUDIO_STYLE as MODERN_STYLE

class TaskShell(QMainWindow):
    """One editor, one timeline, one project shared by automatic and manual tools."""
    def __init__(self):
        super().__init__()
        self.setWindowTitle('HAY AI Editor v3.36 · Music & Lyrics')
        self.resize(1500,940);self.setMinimumSize(1180,790)
        self.settings=QSettings('HAY Entertainment','HAY AI Editor')
        help_menu=self.menuBar().addMenu('Trợ giúp')
        help_action=QAction('Cách dùng & Auto Lyrics tiếng Việt',self);help_action.triggered.connect(self._show_help);help_menu.addAction(help_action)
        footage_help=QAction('Footage · Phủ nền · Chữ 30%',self);footage_help.triggered.connect(self._show_footage_help);help_menu.addAction(footage_help)
        group_help=QAction('Di chuyển / thu phóng cả cụm lyrics',self);group_help.triggered.connect(self._show_group_help);help_menu.addAction(group_help)
        root=QWidget();root.setObjectName('studioRoot');self.setCentralWidget(root)
        shell=QHBoxLayout(root);shell.setContentsMargins(12,12,12,12)
        rail=QFrame();rail.setObjectName('sideBar');rail.setFixedWidth(190)
        rl=QVBoxLayout(rail);rl.addWidget(label_for_shell('HAY','sideLogo'))
        rl.addWidget(label_for_shell('MUSIC & LYRICS','sideTitle'))
        rl.addWidget(label_for_shell('Một dự án · một timeline','muted'))
        for caption,key in [('♫  Nguồn & AI Lyrics','source'),('✎  Biên tập lời','edit'),('A  Font & mẫu chữ','typography'),('↔  Bố trí lyrics','lyrics_group'),('◇  Chuyển động','motion'),('▧  Hình ảnh / video','visual'),('▰  Phủ nền đen','background'),('♪  Âm thanh & lặp','audio'),('◫  Phổ âm','spectrum')]:
            button=QPushButton(caption);button.setObjectName('sidebarTool')
            button.clicked.connect(lambda checked=False,k=key:self.open_tool(k));rl.addWidget(button)
        rl.addWidget(hairline_widget());rl.addWidget(label_for_shell('MỞ GẦN ĐÂY','overline'))
        self.recent_layout=QVBoxLayout();rl.addLayout(self.recent_layout);rl.addStretch(1)
        rl.addWidget(label_for_shell('v3.36 · Chorus Impact','muted'));shell.addWidget(rail)
        workspace=QFrame();workspace.setObjectName('workspaceSurface');outer=QVBoxLayout(workspace)
        header=QHBoxLayout();brand=label_for_shell('Music & Lyrics Studio','brand');brand.setWordWrap(False);header.addWidget(brand)
        header.addStretch(1);self.project_title=label_for_shell('Chưa mở dự án','muted');self.project_title.setMaximumWidth(180);header.addWidget(self.project_title)
        for title,callback in [('Mở dự án',self._open_project),('Lưu dự án',self._save_active),('Xuất video ↗',self._export_active)]:
            button=QPushButton(title);button.clicked.connect(callback);header.addWidget(button)
        outer.addLayout(header)
        self.studio=AutoVideoPanel();outer.addWidget(self.studio,1)
        self.studio.projectOpened.connect(self._remember_audio)
        shell.addWidget(workspace,1);self._refresh_recents()

    def _show_group_help(self):
        QMessageBox.information(self,'Bố trí cả cụm lyrics',
            '1. Mở audio, footage gốc và lyrics trong cùng dự án.\n2. Đặt playhead vào đoạn có lời, bấm Kéo lyrics ngay trên preview hoặc Bố trí lyrics ở thanh trái. Preview sẽ mở rộng.\n3. Kéo bên trong khung xanh để di chuyển cả cụm. Kéo bốn góc để thu/phóng cả chữ và khoảng cách dòng, giữ đúng tỷ lệ.\n4. Dùng Vùng trái / Vùng phải / Chân hình để thu gọn các câu trong cả bài vào vùng chọn, rồi kéo chỉnh thêm.\n5. Dịch ngang/dọc và Thu/phóng cả cụm ở tab Cụm lyrics áp dụng toàn bài. Font và cỡ chữ riêng từng câu vẫn chỉnh ở Font & mẫu chữ.\n6. Mũi tên dịch 1 px, giữ Shift để dịch 10 px. Cmd-Z / Cmd-Shift-Z hoặc Hoàn tác / Làm lại ở tab Cụm lyrics. Tắt Kéo lyrics để hiện lại bảng lời.\n7. Lưu dự án giữ vị trí và kích thước. Tạo preview mới, duyệt rồi xuất; khung xanh không xuất vào MP4.\n\nCinematic Lyrics và Chorus Impact dùng cùng thông số cụm. Chữ đã ghi sẵn trong MP4 cần dựng lại từ footage gốc để chỉnh như một lớp lyrics.')

    def _show_footage_help(self):
        QMessageBox.information(self,'Footage · Phủ nền · Chữ 30%',
            'FOOTAGE\nBấm + Footage để chọn nhiều ảnh / video (Cmd-click). Thả từ Finder vào timeline để đặt ngay, hoặc thả vào thư viện rồi kéo các mục chọn xuống V1/V2. V2 nằm trên V1. Video thêm đủ độ dài nguồn; ảnh mặc định 4 giây.\n\nKéo thân clip để chuyển vị trí; bật Hít mép để kéo đổi thứ tự cùng track. Kéo hai mép để trim. Chọn clip và đặt playhead rồi bấm B để tách. Cmd-Z / Cmd-Shift-Z hoàn tác / làm lại khi timeline có focus. Các thông số ở tab Footage cần bấm Áp dụng chỉnh clip.\n\nPHỦ NỀN\nDùng mẫu Cinematic Lyrics. Mở Phủ nền đen ở thanh trái. Bỏ Bật lớp phủ đen để tắt. Chọn Thanh phủ đen, bật Kéo lớp phủ trực tiếp rồi kéo trong viền vàng trên preview. Độ đậm, rộng, cao và mềm viền chỉnh riêng; chữ không đi theo. Cần footage gốc để xuất lại; MP4 đã có lớp tối ghi sẵn không còn lớp rời.\n\nCHỮ 30%\nChọn câu lyrics, vào Font & mẫu chữ và kéo Kích thước chữ từ 30–160%. Bấm Áp dụng kiểu chữ cho cả bài nếu muốn dùng chung.\n\nXUẤT / LƯU\nPreview từ playhead ở tab Footage. Duyệt MP4 preview rồi xuất 1080p / 2K / 4K. Mở thư mục video để lấy bản xuất. Lưu dự án giữ timeline và tham chiếu tới file nguồn.\n\nÂm gốc footage đang tắt; dùng nhạc chính. Đây là hai track dựng hình cơ bản, chưa có keyframe, mask hoặc trộn tiếng từng clip.')

    def _show_help(self):
        QMessageBox.information(self,'HAY AI Editor · Cách dùng',
            '1. Chọn audio trong Nguồn.\n2. Chọn đúng Tiếng Việt / English; dùng medium hoặc large-v3 cho bài hát khó nghe.\n3. Tạo lyrics từ audio, nghe và sửa trên cùng timeline. Có thể dán lời chuẩn để giữ chính tả; timing vẫn cần kiểm tra.\n4. Mẫu Chorus Impact đã chọn sẵn. Đổi font/màu hoặc chọn mẫu khác trong cùng dự án.\n5. Chọn chất lượng xuất 1080p / 2K / 4K. Preview 720p để nghe/duyệt nhanh rồi xuất toàn bài.\n6. Bấm Mở thư mục video để đến đúng bản vừa xuất; Mở thư mục lyrics để xem LRC/SRT.\n\nNếu chưa có AI Lyrics: bấm Cài / sửa AI Lyrics; lần đầu cần mạng để tải thư viện/model. Nhận diện và render chạy trên máy.\n\nÂm lượng, lặp, chuyển giữa lần lặp và phổ âm ở các tab cùng dự án. Phổ âm/âm lượng được kiểm tra trong preview MP4; phát trực tiếp trên timeline dùng audio nguồn.')

    def _recent_files(self):
        values=self.settings.value('RecentAudioFiles',[])
        if isinstance(values,str):values=[values]
        return [str(p) for p in values if Path(p).is_file()][:4]

    def _remember_audio(self,path):
        self.settings.setValue('RecentAudioFiles',([path]+[p for p in self._recent_files() if p!=path])[:4])
        self.project_title.setText(Path(path).stem);self._refresh_recents()

    def _refresh_recents(self):
        while self.recent_layout.count():
            item=self.recent_layout.takeAt(0)
            if item.widget():item.widget().hide();item.widget().deleteLater()
        for name in self._recent_files():
            button=QPushButton('♪ '+Path(name).stem[:22]);button.setObjectName('recentProject');button.setToolTip(name)
            button.clicked.connect(lambda checked=False,p=name:self._open_recent(p));self.recent_layout.addWidget(button)

    def _open_recent(self,path):
        if self.studio.isEnabled():self.studio.set_audio(path)

    def open_tool(self,key):self.studio.open_project_tool(key)
    def _save_active(self):
        if self.studio.isEnabled():self.studio._save_project_file()
    def _open_project(self):
        if self.studio.isEnabled():self.studio._open_project_file()
    def _export_active(self):
        if self.studio.isEnabled():self.studio.render_full()

    def closeEvent(self,event):
        if self.studio._footage_busy():
            QMessageBox.information(self,'Đang nhập footage','Đợi nhập media xong trước khi đóng.');event.ignore();return
        for worker in (getattr(self.studio,'lyrics_worker',None),self.studio.worker,self.studio._footage_importer):
            if worker and worker.isRunning():
                QMessageBox.information(self,'Đang xử lý','Đợi tác vụ lyrics / render hoàn tất trước khi đóng.')
                event.ignore();return
        if not self.studio._allow_replace():event.ignore();return
        self.studio._close_footage()
        self.studio._close_wall_preview()
        super().closeEvent(event)


def label_for_shell(text,name=None):
    w=QLabel(text)
    if name:w.setObjectName(name)
    w.setWordWrap(True)
    return w


def hairline_widget():
    f=QFrame();f.setFrameShape(QFrame.HLine);f.setObjectName('hairline');return f


def main():
    import sys
    from PySide6.QtWidgets import QApplication
    app=QApplication(sys.argv);app.setApplicationName('HAY AI Editor')
    app.setStyle('Fusion');app.setStyleSheet(MODERN_STYLE)
    window=TaskShell();window.show();sys.exit(app.exec())
