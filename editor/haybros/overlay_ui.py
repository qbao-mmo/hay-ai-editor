"""Controls for an independent, draggable black background strip."""
from dataclasses import replace
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QCheckBox,QComboBox,QDoubleSpinBox,QPushButton,QScrollArea
from .background_overlay import BackgroundOverlay

class OverlayMixin:
    def _build_overlay_panel(self):
        self.background_overlay=BackgroundOverlay();self._overlay_ui_lock=False
        page=QWidget();layout=QVBoxLayout(page)
        title=QLabel('LỚP PHỦ ĐEN · TÁCH RIÊNG KHỎI CHỮ');title.setWordWrap(True);layout.addWidget(title)
        self.overlay_enabled=QCheckBox('Bật lớp phủ đen');self.overlay_enabled.setChecked(True);layout.addWidget(self.overlay_enabled)
        self.overlay_mode=QComboBox();self.overlay_mode.addItem('Chuyển tối mềm · bố cục cũ','legacy');self.overlay_mode.addItem('Thanh phủ đen · kéo tự do','bar');layout.addWidget(self.overlay_mode)
        self.overlay_drag=QCheckBox('Kéo lớp phủ trực tiếp trên preview');layout.addWidget(self.overlay_drag)
        hint=QLabel('Chọn thanh phủ đen, bật kéo rồi kéo trong khung viền vàng trên preview. Vị trí chữ giữ riêng. Lớp phủ nằm trên footage và dưới lyrics, áp dụng cho Cinematic Lyrics.');hint.setWordWrap(True);layout.addWidget(hint)
        self.overlay_fields={}
        for name,title,lo,hi,value in [('opacity','Độ đậm (%)',0,100,70),('x','Tâm ngang X (%)',-50,150,50),('y','Tâm dọc Y (%)',-50,150,75),('width','Chiều rộng (%)',5,200,86),('height','Chiều cao (%)',5,200,30),('feather','Mềm viền (%)',0,25,3)]:
            layout.addWidget(QLabel(title));field=QDoubleSpinBox();field.setRange(lo,hi);field.setDecimals(1);field.setSingleStep(1);field.setValue(value);field.valueChanged.connect(self._overlay_changed);self.overlay_fields[name]=field;layout.addWidget(field)
        reset=QPushButton('Đặt thanh phủ ở chân khung hình');reset.clicked.connect(self._overlay_reset_bar);layout.addWidget(reset)
        note=QLabel('Dùng footage gốc khi xuất lại. Lớp tối đã ghi vào một file MP4 cũ không thể tách lại bằng nút này.');note.setWordWrap(True);layout.addWidget(note);layout.addStretch(1)
        self.overlay_enabled.toggled.connect(self._overlay_changed);self.overlay_mode.currentIndexChanged.connect(self._overlay_changed);self.overlay_drag.toggled.connect(self._overlay_drag_toggled)
        self.preview_image.overlayDragged.connect(self._overlay_dragged)
        self._overlay_sync_preview()
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(page);return scroll

    def _overlay_changed(self,*args):
        if self._overlay_ui_lock:return
        self.background_overlay=BackgroundOverlay(enabled=self.overlay_enabled.isChecked(),mode=self.overlay_mode.currentData(),**{k:v.value()/100 for k,v in self.overlay_fields.items()}).validate()
        self._overlay_sync_preview();self._aspect_changed()

    def _overlay_sync_preview(self):
        opts=self.background_overlay
        for name,field in self.overlay_fields.items():field.setEnabled(opts.enabled and (name=='opacity' or opts.mode=='bar'))
        self.preview_image.overlay_state=opts
        self.preview_image.overlay_drag_enabled=self.overlay_drag.isChecked() and opts.enabled and opts.mode=='bar' and self.style_choice.currentData()=='cinematic'
        self.preview_image.update()

    def _overlay_drag_toggled(self,enabled):
        if enabled:
            if hasattr(self,'lyrics_drag'):self.lyrics_drag.setChecked(False)
            self.overlay_enabled.setChecked(True);self.overlay_mode.setCurrentIndex(self.overlay_mode.findData('bar'))
            self.style_choice.setCurrentIndex(self.style_choice.findData('cinematic'))
        self._overlay_sync_preview()

    def _overlay_dragged(self,x,y):
        self._overlay_ui_lock=True
        try:self.overlay_fields['x'].setValue(x*100);self.overlay_fields['y'].setValue(y*100)
        finally:self._overlay_ui_lock=False
        self._overlay_changed()

    def _overlay_reset_bar(self):
        self._restore_background_overlay(BackgroundOverlay(mode='bar').to_dict());self._aspect_changed()

    def _restore_background_overlay(self,data):
        opts=BackgroundOverlay.from_dict(data);self._overlay_ui_lock=True
        try:
            self.overlay_enabled.setChecked(opts.enabled);self.overlay_mode.setCurrentIndex(self.overlay_mode.findData(opts.mode))
            for name,field in self.overlay_fields.items():field.setValue(getattr(opts,name)*100)
            self.background_overlay=opts
        finally:self._overlay_ui_lock=False
        self._overlay_sync_preview()
