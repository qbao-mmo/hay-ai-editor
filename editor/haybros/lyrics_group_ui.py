"""Direct manipulation of the complete lyric group, shared by preview/export."""
from dataclasses import replace
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QCheckBox,QDoubleSpinBox,QPushButton,QScrollArea
from .lyrics_transform import LyricsTransform,transform_box
from .cinematic_lyrics import lyrics_group_bounds,lyrics_group_anchor

class LyricsGroupMixin:
    def _build_lyrics_group_panel(self):
        self.lyrics_transform=LyricsTransform();self._group_ui_lock=False;self._group_history=[];self._group_redo=[];self._group_gesture_start=None
        page=QWidget();layout=QVBoxLayout(page)
        title=QLabel('BỐ TRÍ CẢ CỤM LYRICS · TOÀN BÀI');title.setWordWrap(True);layout.addWidget(title)
        self.lyrics_drag=QCheckBox('Kéo và thu phóng trên preview');layout.addWidget(self.lyrics_drag)
        hint=QLabel('Kéo trong khung xanh để di chuyển; kéo góc để thu/phóng. Tắt kéo để hiện lại bảng lời.');hint.setWordWrap(True);hint.setToolTip('Phím mũi tên dịch 1 px. Giữ Shift để dịch 10 px. Cmd-Z / Cmd-Shift-Z để hoàn tác / làm lại.');layout.addWidget(hint)
        self.group_fields={}
        for key,title,lo,hi,value in [('scale','Thu/phóng cụm (%)',10,300,100),('x','Dịch ngang (%)',-150,150,0),('y','Dịch dọc (%)',-150,150,0)]:
            row=QHBoxLayout();row.addWidget(QLabel(title));row.addStretch(1);field=QDoubleSpinBox();field.setRange(lo,hi);field.setDecimals(2);field.setValue(value);field.setSingleStep(1.);field.setMaximumWidth(100);field.valueChanged.connect(self._group_field_changed);row.addWidget(field);layout.addLayout(row);self.group_fields[key]=field
        row=QHBoxLayout()
        for title,region in [('Vùng trái',(.05,.15,.3,.7)),('Vùng phải',(.65,.15,.3,.7)),('Chân hình',(.1,.7,.8,.24))]:
            button=QPushButton(title);button.setStyleSheet('QPushButton {padding:6px;min-width:0px;}');button.setToolTip('Thu gọn và đặt các câu lyrics vào vùng này');button.clicked.connect(lambda checked=False,r=region:self._group_fit_region(r));row.addWidget(button)
        layout.addLayout(row)
        row=QHBoxLayout();self.group_undo=QPushButton('↶ Hoàn tác');self.group_undo.clicked.connect(lambda:self._group_undo(False));row.addWidget(self.group_undo)
        self.group_redo=QPushButton('↷ Làm lại');self.group_redo.clicked.connect(lambda:self._group_undo(True));row.addWidget(self.group_redo);layout.addLayout(row)
        for button in (self.group_undo,self.group_redo):button.setStyleSheet('QPushButton {padding:6px;min-width:0px;}')
        reset=QPushButton('Đặt lại vị trí / thu phóng cụm');reset.clicked.connect(lambda:self._set_lyrics_transform(LyricsTransform()));layout.addWidget(reset)
        self.group_hint=QLabel('Nạp lyrics rồi đặt playhead vào đoạn có lời.');self.group_hint.setWordWrap(True);layout.addWidget(self.group_hint)
        note=QLabel('Thông số này dùng chung cho các câu trong bài. Font, màu và cỡ chữ từng câu vẫn chỉnh ở Font & mẫu chữ. Lyrics là lớp chữ của dự án; chữ đã ghi sẵn vào MP4 cần dùng lại footage gốc để dựng.');note.setWordWrap(True);layout.addWidget(note);layout.addStretch(1)
        self.lyrics_drag.toggled.connect(self._group_drag_toggled);self.group_drag_button.toggled.connect(self.lyrics_drag.setChecked)
        self.show_lyrics.toggled.connect(lambda enabled:None if enabled else self.lyrics_drag.setChecked(False))
        self.preview_image.lyricsChanged.connect(self._group_pointer_changed);self.preview_image.lyricsGestureStarted.connect(self._group_gesture_begin);self.preview_image.lyricsGestureFinished.connect(self._group_gesture_end)
        self.preview_image.lyricsUndo.connect(self._group_undo)
        self._group_update_fields()
        scroll=QScrollArea();scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);scroll.setWidgetResizable(True);scroll.setWidget(page);return scroll

    def _group_update_fields(self):
        self._group_ui_lock=True
        try:
            for key,field in self.group_fields.items():field.setValue(getattr(self.lyrics_transform,key)*100)
        finally:self._group_ui_lock=False
        self.group_undo.setEnabled(bool(self._group_history));self.group_redo.setEnabled(bool(self._group_redo))

    def _set_lyrics_transform(self,value,record=True):
        opts=LyricsTransform.from_dict(value)
        if opts==self.lyrics_transform:return
        if record and self._group_gesture_start is None:self._group_history.append(self.lyrics_transform);self._group_history=self._group_history[-50:];self._group_redo=[]
        self.lyrics_transform=opts;self._group_update_fields();self._sync_lyrics_group_preview();self._aspect_changed()

    def _group_field_changed(self,*args):
        if not self._group_ui_lock:self._set_lyrics_transform(LyricsTransform(**{key:field.value()/100 for key,field in self.group_fields.items()}))

    def _group_pointer_changed(self,x,y,scale):self._set_lyrics_transform(LyricsTransform(scale=max(.1,min(3.,scale)),x=max(-1.5,min(1.5,x)),y=max(-1.5,min(1.5,y))))
    def _group_gesture_begin(self):
        self._group_gesture_start=self.lyrics_transform
        if self._footage_playing:self._toggle_footage_clock()
        if self._player:self._player.pause()
        self.play_btn.setText('▶')
    def _group_gesture_end(self):
        before=self._group_gesture_start;self._group_gesture_start=None
        if before is not None and before!=self.lyrics_transform:self._group_history.append(before);self._group_history=self._group_history[-50:];self._group_redo=[];self._group_update_fields()

    def _group_undo(self,redo=False):
        source=self._group_redo if redo else self._group_history;target=self._group_history if redo else self._group_redo
        if source:target.append(self.lyrics_transform);self._set_lyrics_transform(source.pop(),record=False)

    def _restore_lyrics_transform(self,data):
        self.lyrics_drag.setChecked(False)
        self.lyrics_transform=LyricsTransform.from_dict(data);self._group_history=[];self._group_redo=[];self._group_update_fields();self._sync_lyrics_group_preview()

    def _group_drag_toggled(self,enabled):
        self.group_drag_button.blockSignals(True);self.group_drag_button.setChecked(enabled);self.group_drag_button.blockSignals(False)
        if enabled:
            self._group_previous_table_visible=self.lyrics_edit_card.isVisible();self.lyrics_edit_card.hide()
            if self.style_choice.currentData()=='kinetic':self.style_choice.setCurrentIndex(self.style_choice.findData('cinematic'))
            self.overlay_drag.setChecked(False);self.inspector_tabs.setCurrentIndex(self.lyrics_group_tab_index)
            if self._footage_playing:self._toggle_footage_clock()
            if self._player:self._player.pause()
            self._seek_group_phrase()
        elif getattr(self,'_group_previous_table_visible',False) and self.show_lyrics.isChecked():self.lyrics_edit_card.show()
        self._sync_lyrics_group_preview();self._schedule_live_preview()

    def _seek_group_phrase(self):
        if self.doc and not any(r.start<=self._playhead<r.end for r in self.doc.rows):
            index=self.lyrics_table.currentRow();row=self.doc.rows[index] if 0<=index<len(self.doc.rows) else self.doc.rows[0]
            self._scrub_to(round(min(row.end-.01,row.start+.5)*1000))

    def _group_geometry(self,at=None,transform=None):
        if not self.doc or not self.show_lyrics.isChecked():return None,(.5,.55)
        at=self._playhead if at is None else at;opts=self.lyrics_transform if transform is None else transform
        if self.style_choice.currentData()=='chorus_impact':return transform_box((.08,.12,.84,.76),opts,(.5,.55)),(.5,.55)
        lines=self._render_lines();styles=self.doc.visual_mapping();kwargs=dict(placement=self.placement.currentData(),line_styles=styles,aspect_ratio=self.aspect_choice.currentData())
        return lyrics_group_bounds(at,lines,lyrics_transform=opts,**kwargs),lyrics_group_anchor(at,lines,**kwargs)

    def _sync_lyrics_group_preview(self):
        if not hasattr(self,'lyrics_transform'):return
        surface=self.preview_image
        try:box,anchor=self._group_geometry()
        except (OSError,ValueError):box=None;anchor=(.5,.55)
        surface.lyrics_box=box;surface.lyrics_anchor=anchor;surface.lyrics_state=self.lyrics_transform
        surface.lyrics_drag_enabled=self.lyrics_drag.isChecked() and box is not None and self.style_choice.currentData()!='kinetic'
        from .export_settings import dimensions
        surface.lyrics_canvas_size=dimensions(self.aspect_choice.currentData(),self.resolution_choice.currentData())
        self.group_hint.setText('Chưa có câu lyrics ở playhead. Chọn một câu hoặc seek tới đoạn có lời.' if box is None else ('Một phần cụm đang ngoài khung hình; kéo lại hoặc dùng Vùng trái / phải.' if box[0]<0 or box[1]<0 or box[0]+box[2]>1 or box[1]+box[3]>1 else 'Khung xanh chỉ để thao tác; video xuất giữ riêng chữ và nền.'))
        surface.update()

    def _group_fit_region(self,region):
        if not self.doc:return
        # Fit every phrase, so a short current line does not hide the fact that
        # a later long line would collide with the singer in the chosen region.
        at=[min(r.end-.001,r.start+.1) for r in self.doc.rows]
        def union(scale):
            boxes=[self._group_geometry(t,LyricsTransform(scale=scale))[0] for t in at];boxes=[b for b in boxes if b]
            if not boxes:return None
            x=min(b[0] for b in boxes);y=min(b[1] for b in boxes)
            return x,y,max(b[0]+b[2] for b in boxes)-x,max(b[1]+b[3] for b in boxes)-y
        scale=1.;box=union(scale)
        if box is None:return
        for _ in range(3):
            factor=min(1.,region[2]/max(.001,box[2]),region[3]/max(.001,box[3]));scale=max(.1,scale*factor);box=union(scale)
        opts=LyricsTransform(scale=scale,x=region[0]+region[2]/2-box[0]-box[2]/2,y=region[1]+region[3]/2-box[1]-box[3]/2)
        self._set_lyrics_transform(opts);self.lyrics_drag.setChecked(True);self._sync_lyrics_group_preview()
