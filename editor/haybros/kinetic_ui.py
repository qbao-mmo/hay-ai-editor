"""Kinetic Studio dialog for the EXISTING HAYBros Auto Editor.

Separate from the classic video renderer: deleting this module does not change
legacy timeline, lyrics, visualizer or image/video workflows.
"""
from __future__ import annotations
import copy
import threading
from pathlib import Path
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog, QWidget, QLabel, QPushButton, QComboBox, QSpinBox, QSlider,
    QHBoxLayout, QVBoxLayout, QGridLayout, QTableWidget, QTableWidgetItem,
    QHeaderView, QCheckBox, QMessageBox, QFileDialog, QProgressBar
)
from .kinetic_studio import (
    SCENE_TYPES, SCENE_LABELS, PALETTES, plan_from_lyrics, validate_plan,
    save_plan, load_plan, render_video, draw_frame,
)

class KineticRenderWorker(QThread):
    progress=Signal(int, int)
    completed=Signal(str)
    failed=Signal(str)
    def __init__(self,plan:dict,audio:Path,dest:Path,res:str,fps:int,intensity:int):
        super().__init__()
        self.plan=copy.deepcopy(plan);self.audio=Path(audio);self.dest=Path(dest)
        self.res=res;self.fps=fps;self.intensity=intensity
        self.stop_requested=threading.Event()
    def cancel(self):self.stop_requested.set()
    def run(self):
        try:
            result=render_video(self.plan,self.audio,self.dest,resolution=self.res,fps=self.fps,
                intensity=self.intensity,progress=lambda n,total:self.progress.emit(n,total),
                stop_check=self.stop_requested.is_set)
            self.completed.emit(str(result))
        except Exception as exc:self.failed.emit(str(exc))

class KineticStudioDialog(QDialog):
    def __init__(self,audio:Path,lyric_file:Path,lines:list,duration:float,
                 output_dir:Path,aspect:str='16:9',parent=None):
        super().__init__(parent)
        self.audio=Path(audio);self.lyric_file=Path(lyric_file);self.lines=lines
        self.duration=float(duration);self.output_dir=Path(output_dir)
        self.worker=None; self._populating=False
        self.setWindowTitle('HAY Creative Kinetic Studio · Scene Graph')
        self.resize(1260,800);self.setMinimumSize(1000,640)
        self.plan_path=self.output_dir/(self.audio.stem+'.hay-kinetic.json')
        if self.plan_path.exists():
            try: self.plan=load_plan(self.plan_path)
            except Exception:self.plan=plan_from_lyrics(lines,duration)
        else:self.plan=plan_from_lyrics(lines,duration)
        self.plan['aspect']=aspect if aspect in ('16:9','9:16') else '16:9'
        self._build()
        self._load_controls()
        self._fill_table()
        self.scene_table.selectRow(0)
        self.refresh_preview()

    def _build(self):
        main=QVBoxLayout(self);main.setContentsMargins(16,14,16,14);main.setSpacing(9)
        title=QLabel('CREATIVE KINETIC · SCENE GRAPH');title.setStyleSheet('font-size:18px;font-weight:800;color:#F3DDE1;')
        main.addWidget(title)
        about=QLabel('Chữ và vector là đối tượng động trong cùng cảnh; KHÔNG dùng video nền + phụ đề. '
                     'Bộ lập cảnh hiện là procedural (quy tắc local), chưa phải AI hiểu toàn bộ ý nghĩa lời hát.')
        about.setWordWrap(True);about.setStyleSheet('color:#B7B9C2;');main.addWidget(about)
        setup=QGridLayout();setup.setHorizontalSpacing(10);setup.setVerticalSpacing(8)
        self.aspect=QComboBox();self.aspect.addItems(['16:9','9:16'])
        self.palette=QComboBox();self.palette.addItem('Editorial Ink · Black / Cream','ink');self.palette.addItem('Warm Paper · Beige / Burgundy','paper');self.palette.addItem('Scarlet · Red / Black','scarlet')
        self.intensity=QSpinBox();self.intensity.setRange(0,100);self.intensity.setValue(65);self.intensity.setSuffix(' %')
        self.resolution=QComboBox();self.resolution.addItem('Preview · nhanh (540p)','preview');self.resolution.addItem('Full HD · 1080p','1080p')
        self.fps=QComboBox();self.fps.addItems(['24','30','60']);self.fps.setCurrentText('30')
        for i,(label,ctrl) in enumerate([('Khổ hình',self.aspect),('Art palette',self.palette),('Motion intensity',self.intensity),('Xuất hình',self.resolution),('FPS',self.fps)]):
            setup.addWidget(QLabel(label),0,i);setup.addWidget(ctrl,1,i)
        main.addLayout(setup)
        body=QHBoxLayout();body.setSpacing(12);main.addLayout(body,1)
        left=QVBoxLayout();body.addLayout(left,3)
        row=QHBoxLayout();left.addLayout(row)
        btn=QPushButton('↻ Tự đề xuất cảnh');btn.clicked.connect(self.replan);row.addWidget(btn)
        btn=QPushButton('Lưu storyboard');btn.clicked.connect(self.save);row.addWidget(btn)
        btn=QPushButton('Mở storyboard');btn.clicked.connect(self.import_plan);row.addWidget(btn)
        self.scene_table=QTableWidget(0,5);self.scene_table.setHorizontalHeaderLabels(['Time','Lyrics','Design','Duyệt','ID']);
        self.scene_table.verticalHeader().setVisible(False)
        self.scene_table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeToContents)
        self.scene_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
        self.scene_table.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
        self.scene_table.horizontalHeader().setSectionResizeMode(3,QHeaderView.ResizeToContents)
        self.scene_table.horizontalHeader().setSectionResizeMode(4,QHeaderView.ResizeToContents)
        self.scene_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.scene_table.itemSelectionChanged.connect(self._selected_scene_changed)
        self.scene_table.itemChanged.connect(self._scene_changed)
        left.addWidget(self.scene_table,1)
        self.hint=QLabel('Chọn dòng để đổi thiết kế cảnh. Mọi thay đổi được lưu trong file .hay-kinetic.json. '
                         'Lyrics và audio gốc không bị chỉnh sửa.');self.hint.setWordWrap(True);self.hint.setStyleSheet('color:#ABB0BA;');left.addWidget(self.hint)
        right=QVBoxLayout();body.addLayout(right,2)
        self.preview=QLabel('PREVIEW');self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet('background:#08090C;border:1px solid #42343E;border-radius:11px;');self.preview.setMinimumSize(400,330)
        right.addWidget(self.preview,1)
        self.scene_time=QSlider(Qt.Horizontal);self.scene_time.setRange(0,1000);self.scene_time.setValue(530);self.scene_time.valueChanged.connect(self.refresh_preview)
        right.addWidget(self.scene_time)
        self.label=QLabel('');self.label.setStyleSheet('color:#9DA3AD;');right.addWidget(self.label)
        controls=QHBoxLayout();right.addLayout(controls)
        b=QPushButton('◀ Cảnh trước');b.clicked.connect(lambda:self.select_offset(-1));controls.addWidget(b)
        b=QPushButton('Cảnh sau ▶');b.clicked.connect(lambda:self.select_offset(1));controls.addWidget(b)
        self.progress=QProgressBar();self.progress.setRange(0,100);main.addWidget(self.progress)
        self.status=QLabel('Sẵn sàng');self.status.setWordWrap(True);main.addWidget(self.status)
        row=QHBoxLayout();main.addLayout(row)
        self.export_btn=QPushButton('▶ RENDER CREATIVE KINETIC');self.export_btn.setObjectName('primary');self.export_btn.clicked.connect(self.export);row.addWidget(self.export_btn)
        self.cancel_btn=QPushButton('Dừng render');self.cancel_btn.setEnabled(False);self.cancel_btn.clicked.connect(self.stop);row.addWidget(self.cancel_btn)
        close=QPushButton('Đóng');close.clicked.connect(self.close);row.addWidget(close)
        self.aspect.currentTextChanged.connect(self._settings_changed)
        self.palette.currentIndexChanged.connect(self._settings_changed)
        self.intensity.valueChanged.connect(self.refresh_preview)

    def _load_controls(self):
        self.aspect.blockSignals(True);self.aspect.setCurrentText(self.plan.get('aspect','16:9'));self.aspect.blockSignals(False)
        idx=self.palette.findData(self.plan.get('palette','ink'));self.palette.setCurrentIndex(max(0,idx))

    def _fill_table(self):
        self._populating=True;self.scene_table.setRowCount(0)
        for row,scene in enumerate(self.plan['scenes']):
            self.scene_table.insertRow(row)
            time=QTableWidgetItem(f"{scene['start']:.2f}–{scene['end']:.2f}s");time.setFlags(time.flags() & ~Qt.ItemIsEditable)
            self.scene_table.setItem(row,0,time)
            lyric=QTableWidgetItem(scene['text']);lyric.setToolTip('Chỉ sửa dòng hiển thị của storyboard; không sửa LRC/SRT')
            self.scene_table.setItem(row,1,lyric)
            combo=QComboBox()
            for key in SCENE_TYPES:combo.addItem(SCENE_LABELS[key],key)
            combo.setCurrentIndex(combo.findData(scene['design']))
            combo.currentIndexChanged.connect(lambda _=None,r=row,c=combo:self._design_changed(r,c.currentData()))
            self.scene_table.setCellWidget(row,2,combo)
            approved=QTableWidgetItem('✓' if scene.get('approved') else '○');approved.setFlags((approved.flags() & ~Qt.ItemIsEditable) | Qt.ItemIsUserCheckable)
            approved.setCheckState(Qt.Checked if scene.get('approved') else Qt.Unchecked)
            self.scene_table.setItem(row,3,approved)
            id_item=QTableWidgetItem(scene['id']);id_item.setFlags(id_item.flags() & ~Qt.ItemIsEditable)
            self.scene_table.setItem(row,4,id_item)
        self._populating=False

    def _scene_changed(self,item):
        if self._populating:return
        row=item.row();scenes=self.plan.get('scenes',[])
        if not (0<=row<len(scenes)):return
        if item.column()==1:scenes[row]['text']=item.text().strip() or scenes[row]['text']
        elif item.column()==3:scenes[row]['approved']=(item.checkState()==Qt.Checked)
        self.refresh_preview()

    def _design_changed(self,row,design):
        if self._populating:return
        if design in SCENE_TYPES:
            self.plan['scenes'][row]['design']=design
            self.refresh_preview()

    def _selected_scene_changed(self):
        self.refresh_preview()

    def _settings_changed(self,*_):
        self.plan['aspect']=self.aspect.currentText();self.plan['palette']=self.palette.currentData()
        for s in self.plan['scenes']:s['palette']=self.plan['palette']
        self.refresh_preview()

    def select_offset(self,step):
        self.scene_table.selectRow(max(0,min(len(self.plan['scenes'])-1,self.scene_table.currentRow()+step)))

    def refresh_preview(self,*_):
        try:
            row=max(0,self.scene_table.currentRow())
            scene=self.plan['scenes'][min(row,len(self.plan['scenes'])-1)]
            t=float(scene['start'])+(float(scene['end'])-float(scene['start']))*self.scene_time.value()/1000
            vertical=self.plan['aspect']=='9:16'
            size=(360,640) if vertical else (640,360)
            im=draw_frame(self.plan,t,size=size,intensity=self.intensity.value())
            qim=QImage(im.tobytes(),im.width,im.height,im.width*3,QImage.Format_RGB888).copy()
            pix=QPixmap.fromImage(qim);self.preview.setPixmap(pix.scaled(self.preview.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
            self.label.setText(f"{scene['id']} · {scene['design']} · {t:.2f}s · preview = renderer xuất")
        except Exception as ex:self.label.setText('Lỗi preview: '+str(ex)[:190])

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'preview'):self.refresh_preview()

    def replan(self):
        if any(s.get('approved') for s in self.plan['scenes']):
            ok=QMessageBox.question(self,'Đã duyệt cảnh','Tự đề xuất lại sẽ thay thế những cảnh đã duyệt. Tiếp tục?',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
            if ok!=QMessageBox.Yes:return
        self.plan=plan_from_lyrics(self.lines,self.duration,palette=self.palette.currentData())
        self.plan['aspect']=self.aspect.currentText()
        self._fill_table();self.scene_table.selectRow(0);self.refresh_preview()

    def import_plan(self):
        p=QFileDialog.getOpenFileName(self,'Mở Kinetic storyboard',str(self.plan_path.parent),'Kinetic storyboard (*.json)')[0]
        if not p:return
        try:
            self.plan=load_plan(Path(p));self._load_controls();self._fill_table();self.scene_table.selectRow(0);self.refresh_preview()
        except Exception as ex:QMessageBox.warning(self,'Storyboard không hợp lệ',str(ex))

    def save(self):
        try:
            path=save_plan(self.plan,self.plan_path)
            self.status.setText('Đã lưu storyboard: '+str(path))
        except Exception as ex:QMessageBox.warning(self,'Lưu thất bại',str(ex))

    def export(self):
        if self.worker and self.worker.isRunning():return
        try:
            validate_plan(self.plan)
            self.output_dir.mkdir(parents=True,exist_ok=True)
            save_plan(self.plan,self.plan_path)
            dest=self.output_dir/(self.audio.stem+'_CreativeKinetic_'+self.plan['aspect'].replace(':','x')+'.mp4')
            self.worker=KineticRenderWorker(self.plan,self.audio,dest,self.resolution.currentData(),int(self.fps.currentText()),self.intensity.value())
            self.worker.progress.connect(lambda n,total:self.progress.setValue(round(n/total*100)))
            self.worker.completed.connect(self._done)
            self.worker.failed.connect(self._failed)
            self.export_btn.setEnabled(False);self.cancel_btn.setEnabled(True)
            self.status.setText('Đang render local · Video không có title audio / visualizer')
            self.worker.start()
        except Exception as exc:QMessageBox.warning(self,'Không thể render',str(exc))

    def _done(self,path):
        self.export_btn.setEnabled(True);self.cancel_btn.setEnabled(False);self.progress.setValue(100)
        self.status.setText('Xuất thành công: '+path)
        QMessageBox.information(self,'Creative Kinetic','Đã xuất video:\n'+path)

    def _failed(self,err):
        self.export_btn.setEnabled(True);self.cancel_btn.setEnabled(False)
        self.status.setText('Render thất bại: '+err[:200])
        QMessageBox.warning(self,'Render Creative Kinetic',err[-1600:])

    def stop(self):
        if self.worker and self.worker.isRunning():self.worker.cancel();self.status.setText('Đang dừng render…')

    def closeEvent(self,event):
        if self.worker and self.worker.isRunning():
            event.ignore();QMessageBox.information(self,'Đang render','Hãy nhấn Dừng render trước khi đóng cửa sổ.');return
        super().closeEvent(event)
