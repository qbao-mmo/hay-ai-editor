"""HAY v3.17 creative workspace: new Qt view of the existing Auto Video pipeline.

No fake demo controls: all edit operations affect the same model that gets
serialized and passed into Cinematic Lyrics render. Cinematic and motion templates share this workspace.
"""
from __future__ import annotations

from pathlib import Path
import subprocess

from PIL import Image
from PySide6.QtCore import Qt, QTimer, Signal, QSize, QRectF
from PySide6.QtGui import QImage, QPixmap, QPainter, QPen, QColor
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QComboBox,
    QLineEdit, QFileDialog, QMessageBox, QColorDialog, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QSlider, QSpinBox,
    QDoubleSpinBox, QSplitter, QCheckBox, QDialog, QDialogButtonBox, QProgressBar, QScrollArea, QTabWidget, QSizePolicy,
)

from .lyric_workspace import LyricsProject, LyricVisual, stamp, read_stamp
from .timeline_widget import AudioLyricTimeline
from .lyrics import LyricLine
from .cinematic_lyrics import draw_cinematic_frame, rgb_to_hex, hex_to_rgb, LYRIC_COLOR_PRESETS


def btn(text, action=None, *, primary=False, name=None):
    b=QPushButton(text)
    if primary:b.setObjectName('primary')
    if name:b.setObjectName(name)
    if action:b.clicked.connect(action)
    return b


def label(text, kind=None):
    l=QLabel(text)
    if kind:l.setObjectName(kind)
    l.setWordWrap(True)
    return l


def hline():
    d=QFrame();d.setFrameShape(QFrame.HLine);d.setObjectName('hairline');return d


class PreviewSurface(QLabel):
    """Keep the source frame and fit it again when the splitter/window changes."""
    overlayDragged=Signal(float,float)
    lyricsChanged=Signal(float,float,float)
    lyricsGestureStarted=Signal()
    lyricsGestureFinished=Signal()
    lyricsUndo=Signal(bool)
    def __init__(self,text=''):
        super().__init__(text);self._source_pixmap=None;self.overlay_drag_enabled=False;self.overlay_state=None;self._overlay_grab=None
        self.lyrics_drag_enabled=False;self.lyrics_box=None;self.lyrics_state=None;self.lyrics_anchor=(.5,.55);self.lyrics_canvas_size=(1920,1080);self._lyrics_grab=None;self.setFocusPolicy(Qt.StrongFocus);self.setMouseTracking(True)
    def sizeHint(self):return QSize(480,270)
    def minimumSizeHint(self):return QSize(100,90)
    def setPixmap(self,pixmap):
        self._source_pixmap=QPixmap(pixmap);self._fit_frame()
    def setText(self,text):
        self._source_pixmap=None;super().setText(text)
    def _fit_frame(self):
        if self._source_pixmap is not None:
            super().setPixmap(self._source_pixmap.scaled(max(1,self.width()-12),max(1,self.height()-12),Qt.KeepAspectRatio,Qt.SmoothTransformation))
    def resizeEvent(self,event):
        super().resizeEvent(event);self._fit_frame()
    def _frame_rect(self):
        pix=self.pixmap()
        return QRectF((self.width()-pix.width())/2,(self.height()-pix.height())/2,pix.width(),pix.height()) if pix and not pix.isNull() else QRectF()
    def _overlay_rect(self,frame):
        opts=self.overlay_state
        return QRectF(frame.x()+(opts.x-opts.width/2)*frame.width(),frame.y()+(opts.y-opts.height/2)*frame.height(),opts.width*frame.width(),opts.height*frame.height())
    def _lyrics_rect(self,frame):
        x,y,w,h=self.lyrics_box
        return QRectF(frame.x()+x*frame.width(),frame.y()+y*frame.height(),w*frame.width(),h*frame.height())
    def _lyrics_corners(self,rect):return [rect.topLeft(),rect.topRight(),rect.bottomRight(),rect.bottomLeft()]
    def paintEvent(self,event):
        super().paintEvent(event)
        if self.overlay_drag_enabled and self.overlay_state:
            frame=self._frame_rect()
            if not frame.isEmpty():
                p=QPainter(self);p.setClipRect(frame);p.setPen(QPen(QColor('#f0cc72'),2,Qt.DashLine));p.drawRect(self._overlay_rect(frame));p.end()
        if self.lyrics_drag_enabled and self.lyrics_box:
            frame=self._frame_rect()
            if not frame.isEmpty():
                p=QPainter(self);p.setClipRect(frame);p.setPen(QPen(QColor('#52c9ff'),2));rect=self._lyrics_rect(frame);p.drawRect(rect);p.setBrush(QColor('#f4fbff'))
                for point in self._lyrics_corners(rect):p.drawRect(QRectF(point.x()-4,point.y()-4,8,8))
                p.end()
    def mousePressEvent(self,event):
        frame=self._frame_rect()
        if event.button()==Qt.LeftButton and self.lyrics_drag_enabled and self.lyrics_box and not frame.isEmpty():
            rect=self._lyrics_rect(frame);corners=self._lyrics_corners(rect);corner=next((i for i,p in enumerate(corners) if abs(event.position().x()-p.x())<=10 and abs(event.position().y()-p.y())<=10),None)
            if corner is not None or rect.adjusted(-5,-5,5,5).contains(event.position()):
                self.setFocus();point=((event.position().x()-frame.x())/frame.width(),(event.position().y()-frame.y())/frame.height())
                box=self.lyrics_box;opts=self.lyrics_state
                norm=[(box[0],box[1]),(box[0]+box[2],box[1]),(box[0]+box[2],box[1]+box[3]),(box[0],box[1]+box[3])]
                self._lyrics_grab=(point,opts,box,corner,norm[(corner+2)%4] if corner is not None else None,self.lyrics_anchor)
                self.setCursor(Qt.ClosedHandCursor if corner is None else Qt.SizeFDiagCursor);self.lyricsGestureStarted.emit();event.accept();return
        if self.overlay_drag_enabled and self.overlay_state and not frame.isEmpty() and self._overlay_rect(frame).contains(event.position()):
            self._overlay_grab=(self.overlay_state.x-(event.position().x()-frame.x())/frame.width(),self.overlay_state.y-(event.position().y()-frame.y())/frame.height());event.accept();return
        super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        if self._lyrics_grab:
            frame=self._frame_rect()
            if not frame.isEmpty():
                point=((event.position().x()-frame.x())/frame.width(),(event.position().y()-frame.y())/frame.height())
                start,old,box,corner,fixed,anchor=self._lyrics_grab
                if corner is None:x=old.x+point[0]-start[0];y=old.y+point[1]-start[1];scale=old.scale
                else:
                    u=(start[0]-fixed[0],start[1]-fixed[1]);v=(point[0]-fixed[0],point[1]-fixed[1]);ratio=(v[0]*u[0]+v[1]*u[1])/max(1e-9,u[0]*u[0]+u[1]*u[1]);scale=max(.1,min(3.,old.scale*ratio));r=scale/old.scale
                    x=fixed[0]-anchor[0]-(fixed[0]-anchor[0]-old.x)*r;y=fixed[1]-anchor[1]-(fixed[1]-anchor[1]-old.y)*r
                self.lyricsChanged.emit(x,y,scale)
            event.accept();return
        if self._overlay_grab:
            frame=self._frame_rect()
            if not frame.isEmpty():self.overlayDragged.emit((event.position().x()-frame.x())/frame.width()+self._overlay_grab[0],(event.position().y()-frame.y())/frame.height()+self._overlay_grab[1])
            event.accept();return
        if self.lyrics_drag_enabled and self.lyrics_box:
            frame=self._frame_rect()
            if not frame.isEmpty():
                rect=self._lyrics_rect(frame);corner=next((i for i,p in enumerate(self._lyrics_corners(rect)) if abs(event.position().x()-p.x())<=10 and abs(event.position().y()-p.y())<=10),None)
                self.setCursor((Qt.SizeBDiagCursor if corner in (1,3) else Qt.SizeFDiagCursor) if corner is not None else Qt.OpenHandCursor if rect.contains(event.position()) else Qt.ArrowCursor)
        else:self.unsetCursor()
        super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        if self._lyrics_grab:self.mouseMoveEvent(event);self._lyrics_grab=None;self.setCursor(Qt.OpenHandCursor);self.lyricsGestureFinished.emit();event.accept();return
        if self._overlay_grab:self.mouseMoveEvent(event);self._overlay_grab=None;event.accept();return
        super().mouseReleaseEvent(event)
    def keyPressEvent(self,event):
        if self.lyrics_drag_enabled and self.lyrics_state:
            if event.key()==Qt.Key_Z and event.modifiers()&(Qt.ControlModifier|Qt.MetaModifier):self.lyricsUndo.emit(bool(event.modifiers()&Qt.ShiftModifier));event.accept();return
            direction={Qt.Key_Left:(-1,0),Qt.Key_Right:(1,0),Qt.Key_Up:(0,-1),Qt.Key_Down:(0,1)}.get(event.key())
            if direction:
                step=10 if event.modifiers()&Qt.ShiftModifier else 1;w,h=self.lyrics_canvas_size;opts=self.lyrics_state
                self.lyricsGestureStarted.emit();self.lyricsChanged.emit(opts.x+direction[0]*step/w,opts.y+direction[1]*step/h,opts.scale);self.lyricsGestureFinished.emit();event.accept();return
        super().keyPressEvent(event)


from .studio_tools import StudioToolsMixin
from .product_studio import ProductStudioMixin
from .unified_tools import UnifiedToolsMixin
from .delivery_tools import DeliveryToolsMixin
from .footage_ui import FootageMixin,FootageTimeline
from .overlay_ui import OverlayMixin
from .lyrics_group_ui import LyricsGroupMixin

class ModernAutoVideoMixin(LyricsGroupMixin,OverlayMixin,FootageMixin,DeliveryToolsMixin,UnifiedToolsMixin,ProductStudioMixin,StudioToolsMixin):
    def build_modern(self):
        """v3.21 · approved cream/burgundy studio composition.

        All controls are backed by the existing AutoVideo/LyricsProject callbacks.
        Automatic lyrics and manual edits share the same project and timeline.
        """
        self.legacy_open_callback=None
        page=QVBoxLayout(self);page.setContentsMargins(0,0,0,0);page.setSpacing(12)

        # 4-step navigation, using real destinations.
        stages=QFrame();stages.setObjectName('stepRail')
        steps=QHBoxLayout(stages);steps.setContentsMargins(8,6,8,6);steps.setSpacing(8)
        self.step_source=btn('01   Nguồn & Lyrics',lambda:self._navigate_stage('source'),name='stepSelected')
        self.step_edit=btn('02   Biên tập lời',lambda:self._navigate_stage('edit'),name='step')
        self.step_style=btn('03   Kiểu chữ & Màu',lambda:self._navigate_stage('style'),name='step')
        self.step_output=btn('04   Xem trước & Xuất',lambda:self._navigate_stage('output'),name='step')
        for b in (self.step_source,self.step_edit,self.step_style,self.step_output):steps.addWidget(b,1)
        page.addWidget(stages)

        body=QSplitter(Qt.Horizontal);body.setHandleWidth(12);page.addWidget(body,1)
        center=QSplitter(Qt.Vertical);center.setHandleWidth(10);body.addWidget(center)

        # Player card: genuine render preview, never a fake embedded image.
        preview_card=QFrame();preview_card.setObjectName('surfacePanel')
        pl=QVBoxLayout(preview_card);pl.setContentsMargins(12,12,12,12);pl.setSpacing(9)
        row=QHBoxLayout();row.addWidget(label('VIDEO PREVIEW','overline'))
        row.addStretch(1)
        self.style_choice=QComboBox();self.style_choice.addItem('Chorus Impact · đã duyệt','chorus_impact')
        self.style_choice.addItem('Cinematic Lyrics · bản cũ','cinematic')
        self.style_choice.addItem('Kinetic · cổ điển','kinetic')
        self.style_choice.currentIndexChanged.connect(self._invalidate_preview)
        self.style_choice.currentIndexChanged.connect(self._schedule_live_preview)
        self.style_choice.setMaximumWidth(240)
        self.style_choice.currentIndexChanged.connect(self._render_style_changed)
        self.style_choice.activated.connect(self._activate_video_template)
        row.addWidget(self.style_choice)
        self.fps_choice=QComboBox()
        for fps in (24,30,60):self.fps_choice.addItem(f'{fps} fps',fps)
        self.fps_choice.setCurrentIndex(1);self.fps_choice.setMaximumWidth(82)
        self.fps_choice.currentIndexChanged.connect(self._aspect_changed)
        row.addWidget(self.fps_choice)
        self.aspect_choice=QComboBox()
        for aspect in ('16:9','9:16','1:1'):self.aspect_choice.addItem(aspect,aspect)
        self.aspect_choice.setMaximumWidth(82)
        self.aspect_choice.currentIndexChanged.connect(self._aspect_changed)
        row.addWidget(self.aspect_choice)
        pl.addLayout(row)
        export_row=QHBoxLayout();export_row.addWidget(label('CHẤT LƯỢNG XUẤT','overline'))
        self.resolution_choice=QComboBox()
        for value in ('1080p','2K','4K'):self.resolution_choice.addItem(value,value)
        self.resolution_choice.setCurrentIndex(max(0,self.resolution_choice.findData(self.settings.value('Export/resolution','1080p'))))
        self.resolution_choice.currentIndexChanged.connect(self._resolution_changed)
        export_row.addWidget(self.resolution_choice);export_row.addStretch(1)
        self.group_drag_button=btn('↔ Kéo lyrics');self.group_drag_button.setCheckable(True);self.group_drag_button.setToolTip('Kéo cả cụm chữ hoặc kéo bốn góc để thu/phóng');export_row.addWidget(self.group_drag_button)
        self.export_size_label=label('','muted');export_row.addWidget(self.export_size_label)
        pl.addLayout(export_row)
        self.preview_image=PreviewSurface('Bắt đầu với bài nhạc của bạn\nNạp audio → tạo lyrics → chọn kiểu chữ → xuất video')
        self.preview_image.setObjectName('videoSurface')
        self.preview_image.setAlignment(Qt.AlignCenter)
        self.preview_image.setMinimumHeight(120)
        self.preview_image.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        pl.addWidget(self.preview_image,1)
        transport=QHBoxLayout();transport.setSpacing(8)
        self.play_btn=btn('▷',self._toggle_play,name='play')
        self.play_btn.setFixedWidth(42)
        transport.addWidget(self.play_btn)
        self.time_label=label('00:00.00 / 00:00.00','muted');transport.addWidget(self.time_label)
        self.scrubber=QSlider(Qt.Horizontal);self.scrubber.setRange(0,100)
        self.scrubber.valueChanged.connect(self._scrub_to);transport.addWidget(self.scrubber,1)
        self.open_video=btn('↗ MP4',lambda:self._open(self.preview_path));self.open_video.setEnabled(False)
        transport.addWidget(self.open_video)
        pl.addLayout(transport)
        center.addWidget(preview_card)

        self.audio_timeline=AudioLyricTimeline(on_seek=self._scrub_to)
        self.audio_timeline.setObjectName('audioTimeline')
        self.audio_timeline.setMinimumHeight(84);self.audio_timeline.setMaximumHeight(112)
        self.audio_timeline.hide()
        self.footage_timeline=FootageTimeline(self);center.addWidget(self.footage_timeline)

        tools=QFrame();tools.setObjectName('toolStrip')
        toolrow=QHBoxLayout(tools);toolrow.setContentsMargins(6,4,6,4);toolrow.setSpacing(3)
        self.workspace_actions={}
        for caption,key in [
            ('✎  Chỉnh sửa Lyrics','lyrics'),('♫  Âm thanh','audio'),('▧  Hình ảnh / Visual','visual'),
            ('▤  Storyboard','storyboard'),('◇  Motion','motion'),('◫  Phổ âm','spectrum')]:
            act=btn(caption,lambda checked=False,k=key:self._open_legacy_tool(k),name='toolAction')
            self.workspace_actions[key]=act
            toolrow.addWidget(act,1)
        center.addWidget(tools)

        # Editable lyrics is the main part of the reference, not hidden behind a dialog.
        edit_card=QFrame();edit_card.setObjectName('surfacePanel')
        el=QVBoxLayout(edit_card);el.setContentsMargins(10,8,10,10);el.setSpacing(6)
        row=QHBoxLayout();row.addWidget(label('Lyrics','panelTitle'))
        row.addStretch(1)
        row.addWidget(btn('Timing',self._automation_dialog))
        self.undo_auto_btn=btn('Hoàn tác',self._undo_automation);self.undo_auto_btn.setEnabled(False)
        self.undo_auto_btn.setToolTip('Hoàn tác thao tác tự động gần nhất')
        row.addWidget(self.undo_auto_btn)
        row.addWidget(btn('＋ Dòng',self._add_row))
        row.addWidget(btn('Căn từng từ',self._open_timing_studio))
        row.addWidget(btn('Xóa',self._remove_row,name='danger'))
        el.addLayout(row)
        self.lyrics_table=QTableWidget(0,3)
        self.lyrics_table.setHorizontalHeaderLabels(['Bắt đầu','Kết thúc','Lời bài hát'])
        self.lyrics_table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Fixed)
        self.lyrics_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Fixed)
        self.lyrics_table.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
        self.lyrics_table.setColumnWidth(0,110);self.lyrics_table.setColumnWidth(1,110)
        self.lyrics_table.setAlternatingRowColors(True)
        self.lyrics_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.lyrics_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.lyrics_table.itemChanged.connect(self._table_changed)
        self.lyrics_table.itemSelectionChanged.connect(self._row_selected)
        self.lyrics_table.setMinimumHeight(135)
        el.addWidget(self.lyrics_table,1)
        center.addWidget(edit_card)
        self.lyrics_edit_card=edit_card
        center.setSizes([320,250,35,160])

        # Right inspector is visually modelled on the approved screenshot.
        inspector=QFrame();inspector.setObjectName('surfacePanel')
        inspector.setMinimumWidth(300);inspector.setMaximumWidth(440)
        il=QVBoxLayout(inspector);il.setContentsMargins(14,14,14,14);il.setSpacing(9)
        il.addWidget(label('Lyrics & kiểu chữ','panelTitle'))
        il.addWidget(label('Nguồn, kiểu chữ và hiệu ứng cho bài nhạc.','helper'))
        self.inspector_tabs=QTabWidget();self.inspector_tabs.setObjectName('inspectorTabs')
        il.addWidget(self.inspector_tabs,1)

        source=QWidget();sl=QVBoxLayout(source);sl.setContentsMargins(5,7,5,7);sl.setSpacing(7)
        sl.addWidget(label('01 / NGUỒN AUDIO','overline'))
        self.drop=self._make_audio_drop();self.drop.dropped.connect(self.set_audio)
        self.drop.setMinimumHeight(75);self.drop.setMaximumHeight(105)
        sl.addWidget(self.drop)
        sl.addWidget(btn('＋ Chọn audio',self.pick_audio))
        self.name=label('Chưa chọn audio','muted');sl.addWidget(self.name)
        self.motion_samples_btn=btn('Xem thử mẫu đã duyệt',self.render_preview,primary=True)
        self.motion_samples_btn.setEnabled(False);sl.addWidget(self.motion_samples_btn)
        sl.addWidget(label('Chorus Impact · chữ lớn, camera lướt giữa các câu. Ghép audio gốc trên máy.','helper'))
        sl.addWidget(hline())
        sl.addWidget(label('LYRICS · LRC / SRT','overline'))
        sl.addWidget(btn('＋ Nạp Lyrics',self.pick_lyrics))
        self.ai_create_btn=btn('Tạo lyrics từ audio',self._generate_lyrics,primary=True)
        self.ai_create_btn.setEnabled(False)
        self.asr_language=QComboBox()
        for title,key in [('Tiếng Việt','vi'),('English','en'),('Tự nhận diện',None)]:self.asr_language.addItem(title,key)
        self.asr_language.setCurrentIndex(max(0,self.asr_language.findData(self.settings.value('ASR/language','vi') or None)))
        sl.addWidget(label('NGÔN NGỮ LỜI HÁT','overline'));sl.addWidget(self.asr_language)
        self.asr_model=QComboBox()
        for key in ('small','medium','large-v3'):self.asr_model.addItem(key,key)
        from .vocal_bridge import PILOT_ID, available_engines, available_trials, pilot_ready
        engines = available_engines()
        for key, title in engines.items():
            self.asr_model.addItem(title, key)
        if pilot_ready():
            self.asr_model.addItem('Medium + LoRA (thử nghiệm)', PILOT_ID)
        for key, title in available_trials().items():
            self.asr_model.addItem(title, key)
        saved = self.asr_model.findData(self.settings.value('ASR/model','medium'))
        self.asr_model.setCurrentIndex(saved if saved >= 0 else self.asr_model.findData('medium'))
        def update_engine_language():
            key = self.asr_model.currentData()
            self.asr_language.setEnabled(key not in engines)
            if key in engines:
                lang = key.split(':', 1)[1]
                self.asr_language.setCurrentIndex(self.asr_language.findData(None if lang == 'auto' else lang))
        self.asr_model.currentIndexChanged.connect(update_engine_language)
        update_engine_language()
        sl.addWidget(self.asr_model)
        sl.addWidget(self.ai_create_btn)
        self.asr_filter_promos=QCheckBox('Lọc câu quảng cáo ASR');self.asr_filter_promos.setChecked(True)
        self.asr_filter_promos.toggled.connect(lambda:setattr(self,'_project_dirty',True));sl.addWidget(self.asr_filter_promos)
        self.asr_language.currentIndexChanged.connect(lambda:self.settings.setValue('ASR/language',self.asr_language.currentData() or ''))
        self.asr_model.currentIndexChanged.connect(lambda:self.settings.setValue('ASR/model',self.asr_model.currentData()))
        sl.addWidget(label('LỜI CHUẨN · TÙY CHỌN','overline'))
        from PySide6.QtWidgets import QTextEdit
        self.original_lyrics_box=QTextEdit();self.original_lyrics_box.setAcceptRichText(False)
        self.original_lyrics_box.setPlaceholderText('Dán lời chuẩn để giữ chính tả và dấu; AI cung cấp timing ước lượng.')
        self.original_lyrics_box.setMaximumHeight(100);sl.addWidget(self.original_lyrics_box)
        self.original_lyrics_box.textChanged.connect(lambda:setattr(self,'_project_dirty',True))
        sl.addWidget(btn('Cài / sửa AI Lyrics',lambda:self._install_ai_dependencies('asr')))
        self.align_btn=btn('Căn lời chuẩn · thử nghiệm',self._align_lyrics)
        self.align_btn.setEnabled(False);sl.addWidget(self.align_btn)
        sl.addWidget(btn('Kiểm tra lyrics & timing',self._quality_dialog))
        self.lyrics_name=label('Chưa nạp lyrics','muted');sl.addWidget(self.lyrics_name)
        sl.addWidget(btn('Lưu lyrics đã sửa',self._save_edits))
        sl.addWidget(btn('Xuất LRC / SRT…',self._export_lyrics_as))
        self.lyrics_folder_btn=btn('Mở thư mục lyrics',self._open_lyrics_folder);self.lyrics_folder_btn.setEnabled(False);sl.addWidget(self.lyrics_folder_btn)
        sl.addWidget(hline())
        sl.addWidget(label('ẢNH / VIDEO NỀN · TÙY CHỌN','overline'))
        sl.addWidget(btn('＋ Nhập nhiều ảnh / footage',self._pick_footage))
        self.visual_name=label('Không có footage · dùng nền mặc định','muted');sl.addWidget(self.visual_name)
        sl.addStretch(1)
        source_scroll=QScrollArea();source_scroll.setWidgetResizable(True);source_scroll.setWidget(source)
        self.inspector_tabs.addTab(source_scroll,'Nguồn')

        self.inspector_tabs.addTab(self._build_preset_gallery(),'Mẫu')

        # Text tab: default inspector visible in screenshot. Contains actual font,
        # emphasis, scale AND color roles / presets, instead of inert sample chips.
        tp=QWidget();tl=QVBoxLayout(tp);tl.setContentsMargins(4,8,4,7);tl.setSpacing(7)
        tl.addWidget(label('PHÔNG CHỮ','overline'))
        self.font_choice=QComboBox()
        for name,key in [('Anton · mẫu đã duyệt','anton'),('Serif Display','serif'),('Sans Modern','sans'),('Mono Editorial','mono'),('Display Bold','display'),('Sans Condensed','condensed'),('Serif Italic','italic')]:
            self.font_choice.addItem(name,key)
        self.font_choice.currentIndexChanged.connect(self._font_changed)
        tl.addWidget(self.font_choice)
        tl.addWidget(btn('＋ Nhập font TTF / OTF',self._import_font))
        self.layout_choice=QComboBox()
        for title,key in [('Cinematic Editorial','cinematic'),('Karaoke · tô từ đang hát','karaoke'),('Subtitle · hai dòng','subtitle'),('Bold Outline · chữ viền','outline')]:self.layout_choice.addItem(title,key)
        self.layout_choice.currentIndexChanged.connect(self._layout_changed)
        tl.addWidget(label('BỐ CỤC CHỮ','overline'));tl.addWidget(self.layout_choice)
        self.effect_choice=QComboBox()
        for title,key in [('Trượt lên mềm','rise'),('Mờ dần','fade'),('Pop theo từ','pop'),('Gõ từng ký tự','typewriter')]:self.effect_choice.addItem(title,key)
        self.effect_choice.currentIndexChanged.connect(self._effect_changed)
        tl.addWidget(label('KIỂU XUẤT HIỆN CHỮ','overline'));tl.addWidget(self.effect_choice)
        tl.addWidget(btn('Áp dụng kiểu chữ cho cả bài',self._apply_text_all))
        tl.addWidget(label('TỪ CẦN NHẤN MẠNH','overline'))
        self.emphasis_choice=QComboBox();self.emphasis_choice.addItem('Tự chọn theo nghĩa',-1)
        self.emphasis_choice.currentIndexChanged.connect(self._emphasis_changed)
        tl.addWidget(self.emphasis_choice)
        tl.addWidget(label('KÍCH THƯỚC CHỮ','overline'))
        scale_line=QHBoxLayout()
        self.scale_slider=QSlider(Qt.Horizontal);self.scale_slider.setRange(30,160);self.scale_slider.setValue(100)
        self.scale_slider.valueChanged.connect(self._scale_changed)
        self.scale_caption=label('100%','muted');scale_line.addWidget(self.scale_slider,1);scale_line.addWidget(self.scale_caption)
        tl.addLayout(scale_line)
        tl.addWidget(hline())
        tl.addWidget(label('BẢNG MÀU LYRICS · PRESET','overline'))
        self.palette_preset=QComboBox()
        for name,key in [('Chorus Impact · đã duyệt','impact'),('Cinematic · màu gốc','original'),('Classic · trắng ngọc','pearl'),('Warm · kem & vàng','gold'),('Dramatic · đỏ','red'),('Tùy chỉnh','custom')]:
            self.palette_preset.addItem(name,key)
        self.palette_preset.currentIndexChanged.connect(self._apply_palette_preset)
        tl.addWidget(self.palette_preset)
        tl.addWidget(label('MÀU TÙY CHỈNH','overline'))
        self.palette_fields={};self.palette_buttons={}
        for role,title in [('body','Chữ thường'),('headline','Chữ trên nền đen'),('emphasis','Chữ nền / nhấn'),('accent','Màu nền / nhấn')]:
            r=QHBoxLayout();r.setSpacing(4);r.addWidget(label(title,'fieldLabel'),1)
            sw=btn('■',lambda checked=False,r=role:self._pick_lyric_color(r));sw.setFixedWidth(28)
            r.addWidget(sw)
            fld=QLineEdit(rgb_to_hex(getattr(self.palette,role)));fld.setMaxLength(7);fld.setFixedWidth(81)
            fld.editingFinished.connect(lambda r=role:self._update_lyric_color(r))
            r.addWidget(fld);tl.addLayout(r)
            self.palette_fields[role]=fld;self.palette_buttons[role]=sw
        self._refresh_color_buttons()
        selected=next((key for key,val in LYRIC_COLOR_PRESETS.items() if self.palette==val),'custom')
        idx=self.palette_preset.findData(selected)
        if idx>=0:
            self.palette_preset.blockSignals(True)
            self.palette_preset.setCurrentIndex(idx)
            self.palette_preset.blockSignals(False)
        tl.addWidget(hline())
        tl.addWidget(label('HIỆU ỨNG CHỮ','overline'))
        tl.addWidget(label('Chọn kiểu xuất hiện ở phía trên; nghe thử cùng audio.','helper'))
        tl.addStretch(1)
        text_scroll=QScrollArea();text_scroll.setWidgetResizable(True);text_scroll.setWidget(tp)
        self.inspector_tabs.addTab(text_scroll,'Chữ')

        # Color tab intentionally contains working preset buttons (not fake styles).
        cp=QWidget();cl=QVBoxLayout(cp);cl.setContentsMargins(4,9,4,7);cl.setSpacing(8)
        cl.addWidget(label('CHỌN NHANH BẢNG MÀU','overline'))
        for name,key in [('Chorus Impact · đã duyệt','impact'),('Cinematic · màu gốc','original'),('Classic · trắng ngọc','pearl'),('Warm · kem & vàng','gold'),('Dramatic · đỏ','red')]:
            cl.addWidget(btn(name,lambda checked=False,k=key:self._set_palette(LYRIC_COLOR_PRESETS[k])))
        cl.addWidget(label('Chỉnh chính xác từng mã HEX trong tab Text.','helper'))
        cl.addStretch(1)
        self.inspector_tabs.addTab(cp,'Màu')

        ap=QWidget();al=QVBoxLayout(ap);al.setContentsMargins(4,9,4,7);al.setSpacing(8)
        al.addWidget(label('CHUYỂN ĐỘNG','overline'))
        al.addWidget(label('Chorus Impact: camera lướt giữa các cụm lời có timestamp. Mẫu Cinematic: chọn hiệu ứng trong tab Chữ.','helper'))
        al.addWidget(label('Chọn hiệu ứng trong tab Text. Áp dụng cho câu chọn hoặc cả bài.','helper'))
        al.addStretch(1)
        self.inspector_tabs.addTab(ap,'Motion')

        lp=QWidget();ll=QVBoxLayout(lp);ll.setContentsMargins(4,9,4,7);ll.setSpacing(8)
        ll.addWidget(label('BỐ CỤC & VỊ TRÍ','overline'))
        self.placement=QComboBox();self.placement.addItem('Bên trái','left');self.placement.addItem('Bên phải','right')
        self.placement.currentIndexChanged.connect(self._aspect_changed)
        self.placement.currentIndexChanged.connect(self._schedule_live_preview)
        ll.addWidget(self.placement)
        ll.addWidget(label('Dịch chuyển X / Y','fieldLabel'))
        xy=QHBoxLayout();self.offset_x=QDoubleSpinBox();self.offset_y=QDoubleSpinBox()
        for v,lo,hi in ((self.offset_x,-.30,.30),(self.offset_y,-.22,.22)):
            v.setRange(lo,hi);v.setDecimals(3);v.setSingleStep(.025)
            v.valueChanged.connect(self._offset_changed)
        xy.addWidget(label('X'));xy.addWidget(self.offset_x);xy.addWidget(label('Y'));xy.addWidget(self.offset_y)
        ll.addLayout(xy);ll.addStretch(1)
        self.inspector_tabs.addTab(lp,'Vị trí')
        self._build_unified_tools()
        self.footage_tab_index=self.inspector_tabs.addTab(self._build_footage_panel(),'Footage')
        self.show_lyrics.toggled.connect(self.lyrics_edit_card.setVisible)
        self.overlay_tab_index=self.inspector_tabs.addTab(self._build_overlay_panel(),'Phủ nền')
        self.lyrics_group_tab_index=self.inspector_tabs.addTab(self._build_lyrics_group_panel(),'Cụm lyrics')
        self.layout_choice.setEnabled(False);self.effect_choice.setEnabled(False)
        self.inspector_tabs.setCurrentIndex(0)
        self.inspector_tabs.currentChanged.connect(lambda index:self._mark_stage('source' if index==0 else 'style'))
        self.lyrics_table.itemClicked.connect(lambda *_:self._mark_stage('edit'))

        il.addWidget(label('XEM TRƯỚC & XUẤT','overline'))
        self.progress=QProgressBar();self.progress.setRange(0,100);il.addWidget(self.progress)
        self.status=label('Sẵn sàng','muted');il.addWidget(self.status)
        self.quality_label=label('Nạp audio để bắt đầu.','helper');il.addWidget(self.quality_label)
        output_row=QHBoxLayout()
        output_row.addWidget(btn('Chọn nơi lưu',self._pick_output_folder))
        self.render_folder_btn=btn('Mở thư mục video',self._open_render_folder)
        self.render_folder_btn.setEnabled(bool(getattr(self,'last_render_path',None) and Path(self.last_render_path).is_file()))
        output_row.addWidget(self.render_folder_btn);il.addLayout(output_row)
        self.output_folder_label=label(str(self.folder),'helper');self.output_folder_label.setToolTip(str(self.folder));il.addWidget(self.output_folder_label)
        self.preview_btn=btn('Tạo preview · 15 giây / 720p',self.render_preview,primary=True)
        self.preview_btn.setEnabled(False);il.addWidget(self.preview_btn)
        self.approve_btn=btn('✓ Duyệt preview',self.approve);self.approve_btn.setEnabled(False);il.addWidget(self.approve_btn)
        self.full_btn=btn('Xuất video toàn bài',self.render_full);self.full_btn.setEnabled(False);il.addWidget(self.full_btn)
        body.addWidget(inspector)
        body.setStretchFactor(0,1);body.setStretchFactor(1,0)
        body.setSizes([850,330])

        self._ui_lock=False
        self._preview_timer=QTimer(self);self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(90);self._preview_timer.timeout.connect(self._refresh_live_preview)
        self._player_timer=QTimer(self);self._player_timer.setInterval(120)
        self._player_timer.timeout.connect(self._tick_playback)
        self._playhead=0.0;self._player=None;self._audio_output=None
        try:
            from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
            self._player=QMediaPlayer(self)
            self._audio_output=QAudioOutput(self)
            self._player.setAudioOutput(self._audio_output)
            self._player.positionChanged.connect(self._sync_play_position)
        except ImportError:
            self.play_btn.setEnabled(False)
        self._last_visual_frame=None
        self._update_export_size()

    def _navigate_stage(self,stage):
        if stage=='source':self.inspector_tabs.setCurrentIndex(0)
        elif stage=='edit':self.lyrics_edit_card.show();self.lyrics_table.setFocus()
        elif stage=='style':self.inspector_tabs.setCurrentIndex(2)
        elif stage=='output':self.preview_btn.setFocus()
        self._mark_stage(stage)

    def _mark_stage(self,stage):
        for key,button in [('source',self.step_source),('edit',self.step_edit),('style',self.step_style),('output',self.step_output)]:
            button.setObjectName('stepSelected' if key==stage else 'step')
            button.style().unpolish(button);button.style().polish(button);button.update()

    def _open_legacy_tool(self,key):
        self.open_project_tool(key)

    def _make_audio_drop(self):
        from .auto_video_ui import AudioDrop
        drop=AudioDrop()
        drop.setMinimumHeight(96);drop.setMaximumHeight(125)
        return drop

    def _load_document(self):
        if not self.lyrics_file or not self.audio:
            self.doc=None;self._fill_table();self.lyrics_folder_btn.setEnabled(False);return
        try:
            self.doc=LyricsProject.load(self.lyrics_file,self._duration())
            visual_path=self._visual_target()
            if not visual_path.is_file():
                from .project_store import legacy_lyric_path
                legacy=legacy_lyric_path(self.folder,self.audio,'visual.json')
                visual_path=legacy if legacy.is_file() else visual_path
            self.doc.load_visuals(visual_path)
            if not visual_path.is_file() and self.style_choice.currentData()=='chorus_impact':
                for row in self.doc.rows:row.visual.font='anton'
            self._fill_table()
            self.lyrics_folder_btn.setEnabled(True)
            self.status.setText(f'{len(self.doc.rows)} dòng lyrics · {self.doc.excluded_count} dòng lỗi rõ ràng được bỏ qua')
        except (ValueError,OSError) as exc:
            self.doc=None;self._fill_table();QMessageBox.warning(self,'Edit Lyrics',str(exc))
        self._schedule_live_preview()

    def _visual_target(self):
        if not self.audio:return Path.home()/'.hay-ai-editor-nofile.json'
        from .project_store import owned_lyric_path
        return owned_lyric_path(self.folder,self.audio,'visual.json')

    def _edited_target(self):
        from .project_store import owned_lyric_path
        return owned_lyric_path(self.folder,self.audio,'edited.lrc')

    def _save_edits(self):
        if not self.doc:return
        try:
            self.doc.validate()
            target=self.doc.save(self._edited_target())
            self.doc.save(target.with_suffix('.srt'))
            self.doc.save_visuals(self._visual_target())
            self.lyrics_file=target
            self.lyrics_name.setText(target.name+' · Đã lưu')
            self._dirty=False
            self.status.setText('Đã lưu lyrics chỉnh sửa: '+str(target))
            return target
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,'Không lưu được lyrics',str(exc))
            return None

    def _export_lyrics_as(self):
        if not self.doc:return
        file_path=QFileDialog.getSaveFileName(self,'Xuất lyrics',str(self._edited_target()),
                                            'LRC (*.lrc);;SRT (*.srt)')[0]
        if file_path:
            try:
                self.doc.save(Path(file_path))
                self.status.setText('Đã xuất: '+file_path)
            except (OSError,ValueError) as exc:
                QMessageBox.warning(self,'Không xuất được',str(exc))

    def _fill_table(self):
        table=self.lyrics_table
        table.blockSignals(True)
        table.setRowCount(len(self.doc.rows) if self.doc else 0)
        if self.doc:
            for i,row in enumerate(self.doc.rows):
                for j,val in enumerate([stamp(row.start),stamp(row.end),row.text]):
                    item=QTableWidgetItem(str(val))
                    table.setItem(i,j,item)
        table.blockSignals(False)
        if table.rowCount():table.selectRow(0)
        if hasattr(self,'audio_timeline'):
            self.audio_timeline.set_rows(self.doc.rows if self.doc else [])
        self._refresh_quality()

    def _selected_row(self):
        i=self.lyrics_table.currentRow()
        if self.doc and 0<=i<len(self.doc.rows):return i,self.doc.rows[i]
        return -1,None

    def _table_changed(self,item):
        if self._ui_lock or not self.doc:return
        i=item.row();j=item.column();row=self.doc.rows[i]
        previous=[stamp(row.start),stamp(row.end),row.text][j]
        try:
            value=item.text().strip()
            if j==0:row.change_interval(read_stamp(value),row.end)
            elif j==1:row.change_interval(row.start,read_stamp(value))
            elif j==2:
                retimed=row.replace_text(value)
                if retimed:self.status.setText('Số từ đã thay đổi: thời gian từng từ được phân bố lại trong dòng. Hãy kiểm tra.')
            self.doc.validate()
        except ValueError as exc:
            # Reject edit, restore model and cell. In case validation failed after
            # adjusting row, restore from last-good document snapshot.
            self._restore_snapshot()
            self.lyrics_table.blockSignals(True)
            item.setText(previous)
            self.lyrics_table.blockSignals(False)
            self.status.setText('Không chấp nhận chỉnh sửa: '+str(exc))
            return
        self._accept_edit()
        self._snapshot_document()
        if j in (0,1):
            self.lyrics_table.blockSignals(True)
            self.lyrics_table.item(i,j).setText(stamp(row.start if j==0 else row.end))
            self.lyrics_table.blockSignals(False)
        self._row_selected()

    def _snapshot_document(self):
        import copy
        if self.doc:self._last_good=copy.deepcopy(self.doc)

    def _restore_snapshot(self):
        import copy
        if hasattr(self,'_last_good') and self._last_good:self.doc=copy.deepcopy(self._last_good)
        self._fill_table()

    def _accept_edit(self):
        self._dirty=True;self._project_dirty=True
        self._refresh_quality()
        self._invalidate_preview()
        self._schedule_live_preview()

    def _row_selected(self):
        i,row=self._selected_row()
        self._ui_lock=True
        try:
            self.emphasis_choice.blockSignals(True)
            self.emphasis_choice.clear()
            self.emphasis_choice.addItem('Tự chọn theo nghĩa',-1)
            if row:
                for j,word in enumerate(row.text.split()):self.emphasis_choice.addItem(word,j)
                self.emphasis_choice.setCurrentIndex(max(0,row.visual.emphasis+1))
            self.emphasis_choice.blockSignals(False)
            self.font_choice.blockSignals(True)
            self._select_font_for_row(row)
            self.font_choice.blockSignals(False)
            self.effect_choice.blockSignals(True)
            self.effect_choice.setCurrentIndex(self.effect_choice.findData(row.visual.effect if row else 'rise'))
            self.effect_choice.blockSignals(False)
            self.layout_choice.blockSignals(True)
            self.layout_choice.setCurrentIndex(self.layout_choice.findData(row.visual.layout if row else 'cinematic'))
            self.layout_choice.blockSignals(False)
            for ctrl,val in [(self.scale_slider,row.visual.scale if row else 100),
                             (self.offset_x,row.visual.x if row else 0),
                             (self.offset_y,row.visual.y if row else 0)]:
                ctrl.blockSignals(True);ctrl.setValue(val);ctrl.blockSignals(False)
            self.scale_caption.setText(str(self.scale_slider.value())+'%')
        finally:self._ui_lock=False
        if row:
            self._playhead=min(row.end-.01, row.start+.5)
            self._sync_scrubber()
        self._schedule_live_preview()

    def _font_changed(self):
        if self._ui_lock:return
        _,row=self._selected_row()
        if row:
            data=self.font_choice.currentData() or 'sans'
            row.visual.font_path=data[7:] if data.startswith('custom:') else ''
            row.visual.font='sans' if data.startswith('custom:') else data
            self._accept_edit()

    def _emphasis_changed(self):
        if self._ui_lock:return
        _,row=self._selected_row()
        if row:
            row.visual.emphasis=self.emphasis_choice.currentData()
            self._accept_edit()

    def _scale_changed(self,val):
        self.scale_caption.setText(str(val)+'%')
        if self._ui_lock:return
        _,row=self._selected_row()
        if row:row.visual.scale=int(val);self._accept_edit()

    def _offset_changed(self,*args):
        if self._ui_lock:return
        _,row=self._selected_row()
        if row:
            row.visual.x=self.offset_x.value();row.visual.y=self.offset_y.value()
            self._accept_edit()

    def _add_row(self):
        if not self.doc:return
        i,_=self._selected_row()
        try:self.doc.insert_after(max(-1,i))
        except ValueError as exc:
            QMessageBox.warning(self,'Thêm dòng',str(exc));return
        self.doc.rows.sort(key=lambda r:r.start)
        self._accept_edit();self._fill_table();self._snapshot_document()

    def _remove_row(self):
        i,row=self._selected_row()
        if not row or len(self.doc.rows)<2:return
        self.doc.rows.pop(i);self._accept_edit();self._fill_table();self._snapshot_document()

    def _edit_words(self):
        i,row=self._selected_row()
        if not row:return
        from .lyrics import LyricLine
        dialog=QDialog(self);dialog.setWindowTitle('Chỉnh từng từ · timestamp')
        dialog.resize(600,500)
        v=QVBoxLayout(dialog)
        v.addWidget(label('Sửa chính xác mốc thời gian từng từ. Âm thanh gốc không thay đổi.','muted'))
        entries=row.words[:] or [(row.start+(row.end-row.start)*j/max(1,len(row.text.split())),w)
                                 for j,w in enumerate(row.text.split())]
        table=QTableWidget(len(entries),2)
        table.setHorizontalHeaderLabels(['Thời gian','Từ'])
        table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
        for j,(time,word) in enumerate(entries):
            table.setItem(j,0,QTableWidgetItem(stamp(time)))
            table.setItem(j,1,QTableWidgetItem(word))
        v.addWidget(table)
        buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel)
        v.addWidget(buttons)
        def commit():
            try:
                new=[(read_stamp(table.item(j,0).text()),table.item(j,1).text().strip()) for j in range(table.rowCount())]
                if any(not word or not(row.start-.001 <= t <row.end+.001) for t,word in new):raise ValueError('Từ hoặc mốc thời gian không hợp lệ')
                if [t for t,_ in new]!=sorted(t for t,_ in new):raise ValueError('Mốc thời gian phải tăng dần')
                from copy import deepcopy
                candidate=deepcopy(row)
                candidate.words=new;candidate.text=' '.join(word for _,word in new)
                candidate.validate(self.doc.duration)
                row.words=new;row.text=candidate.text
            except (ValueError,AttributeError) as exc:
                QMessageBox.warning(dialog,'Timestamp',str(exc));return
            dialog.accept();self._accept_edit();self._fill_table();self._snapshot_document()
        buttons.accepted.connect(commit);buttons.rejected.connect(dialog.reject)
        dialog.exec()

    def _schedule_live_preview(self):
        if hasattr(self,'_preview_timer'):
            if self._footage_playing and self._preview_timer.isActive():return
            self._preview_timer.start()

    def _refresh_live_preview(self):
        self._sync_lyrics_group_preview()
        self.footage_timeline.refresh()
        if self.footage.clips and self.style_choice.currentData()=='cinematic':
            self._footage_live_preview();return
        if not self.doc:
            if not self.preview_path:self.preview_image.setText('Chọn audio và lyrics để xem trước')
            return
        if self.style_choice.currentData()=='chorus_impact':
            self._refresh_wall_preview();return
        from .lyrics import LyricLine
        try:
            lines=[LyricLine(r.start,r.end,r.text,r.words[:]) for r in self.doc.rows]
            im=draw_cinematic_frame(self._playhead,lines, visual=self._get_visual_still(),
                placement=self.placement.currentData(),palette=self.palette,
                line_styles=self.doc.visual_mapping(),aspect_ratio=self.aspect_choice.currentData(),background_overlay=self.background_overlay,lyrics_transform=self.lyrics_transform)
            img=QImage(im.tobytes(),im.width,im.height,im.width*3,QImage.Format_RGB888).copy()
            self.preview_image.setPixmap(QPixmap.fromImage(img))
        except (ValueError,OSError) as exc:
            self.preview_image.setText('Preview lỗi: '+str(exc))

    def _get_visual_still(self):
        if not self.visual:return None
        try:
            if self.visual.suffix.lower() in {'.png','.jpg','.jpeg','.webp','.bmp'}:
                with Image.open(self.visual) as img:return img.convert('RGB')
            # Representative still only; actual dynamic footage is visible after render.
            if self._last_visual_frame is not None:return self._last_visual_frame
            from .core import ffmpeg_path
            completed=subprocess.run([ffmpeg_path(),'-v','error','-ss','1','-i',str(self.visual),
                                     '-frames:v','1','-f','image2pipe','-vcodec','png','pipe:1'],
                                     capture_output=True,timeout=7)
            if completed.returncode==0:
                import io
                with Image.open(io.BytesIO(completed.stdout)) as im:self._last_visual_frame=im.convert('RGB')
            return self._last_visual_frame
        except (OSError,subprocess.SubprocessError):return None

    def _sync_scrubber(self):
        if not hasattr(self,'scrubber'):return
        duration=max(self.doc.duration if self.doc else (self._duration() or 0),self.footage.duration)
        self._playhead=max(0.,min(self._playhead,duration))
        self.scrubber.blockSignals(True)
        self.scrubber.setRange(0,max(1,round(duration*1000)))
        self.scrubber.setValue(round(self._playhead*1000))
        self.scrubber.blockSignals(False)
        self.time_label.setText(stamp(self._playhead)+' / '+stamp(duration))
        self.audio_timeline.set_playhead(self._playhead)
        self.footage_timeline.refresh()

    def _scrub_to(self,value):
        duration=max(self.doc.duration if self.doc else (self._duration() or 0),self.footage.duration)
        self._playhead=max(0.,min(value/1000.0,duration));value=round(self._playhead*1000)
        if self._footage_playing:
            import time
            self._clock_base=self._playhead;self._clock_origin=time.monotonic()
            if self._player and self.audio and self._playhead<(self._duration() or 0):self._player.setPosition(value);self._player.play()
        if self._player and self._player.playbackState():self._player.setPosition(value)
        self._schedule_live_preview()
        self._sync_scrubber()

    def _toggle_play(self):
        if self.footage.clips:self._toggle_footage_clock();return
        if not self._player or not self.audio:return
        if self._player.playbackState():
            self._player.pause();self.play_btn.setText('▶')
        else:
            from PySide6.QtCore import QUrl
            if self._player.source().toLocalFile()!=str(self.audio):self._player.setSource(QUrl.fromLocalFile(str(self.audio)))
            self._player.setPosition(round(self._playhead*1000))
            self._player.play();self.play_btn.setText('Ⅱ')

    def _sync_play_position(self,position):
        if self._footage_playing:
            if not self._player or not self._player.playbackState():return
            import time
            self._clock_base=position/1000;self._clock_origin=time.monotonic()
        self._playhead=position/1000
        self._sync_scrubber()
        self._schedule_live_preview()

    def _tick_playback(self):self._footage_tick()
