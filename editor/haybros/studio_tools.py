"""Actions for the unified music and lyrics workspace."""
from copy import deepcopy
from pathlib import Path
import uuid
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QComboBox,QCheckBox,
    QDoubleSpinBox,QSpinBox,QDialogButtonBox,QMessageBox)
from .studio_automation import transform

class LyricsWorker(QThread):
    status=Signal(str)
    ready=Signal(str)
    failed=Signal(str)
    def __init__(self,audio,folder,model,language,parent,original=None,filter_promos=True):
        super().__init__(parent)
        self.audio=audio;self.folder=folder;self.model=model;self.language=language;self.original=original;self.filter_promos=filter_promos
    def run(self):
        try:
            from .asr_process import transcribe_isolated as transcript_to_files
            self.folder.mkdir(parents=True,exist_ok=True)
            # Each run has its own destination: never overwrite imported/edited lyrics.
            from .lyric_exports import new_lyric_base,primary_lyric_output
            base=new_lyric_base(self.folder,self.audio)
            outputs,count,_,_=transcript_to_files(self.audio,base,model_size=self.model,
                language=self.language,original=self.original,filter_promos=self.filter_promos,formats=('lrc','srt'),profile='music',progress=self.status.emit)
            if not count:raise ValueError('Chưa nhận diện được lời hát. Thử model lớn hơn hoặc nạp LRC/SRT.')
            primary=primary_lyric_output(outputs)
            self.ready.emit(str(primary))
        except Exception as exc:self.failed.emit(str(exc))

class StudioToolsMixin:
    def _remember_automation(self):
        self._auto_undo=deepcopy(self.doc)
        self._auto_undo_settings={'style':self.style_choice.currentData(),'palette':self.palette}
        self.undo_auto_btn.setEnabled(True)

    def _undo_automation(self):
        if not getattr(self,'_auto_undo',None):return
        self.doc=self._auto_undo;self._auto_undo=None
        settings=getattr(self,'_auto_undo_settings',None)
        if settings:
            self.style_choice.setCurrentIndex(self.style_choice.findData(settings['style']))
            self._set_palette(settings['palette'])
        self._auto_undo_settings=None
        self.undo_auto_btn.setEnabled(False)
        self._fill_table();self._accept_edit();self._snapshot_document()
        self.status.setText('Đã hoàn tác thao tác tự động gần nhất.')

    def _automation_dialog(self):
        if not self.doc:
            QMessageBox.information(self,'Timing lyrics','Nạp hoặc tạo lyrics từ audio trước.');return
        d=QDialog(self);d.setWindowTitle('Tự động chỉnh timing lyrics');lay=QVBoxLayout(d)
        info=QLabel('Dịch timing toàn bài và ngắt câu theo timestamp đã có.\nKhông tự đoán lại thời điểm hát.');info.setWordWrap(True);lay.addWidget(info)
        lay.addWidget(QLabel('Độ lệch (giây) · âm = sớm hơn, dương = muộn hơn'))
        shift=QDoubleSpinBox();shift.setRange(-30,30);shift.setDecimals(3);shift.setSingleStep(.05);lay.addWidget(shift)
        split=QCheckBox('Ngắt câu dài, giữ timing từng từ');lay.addWidget(split)
        limit=QSpinBox();limit.setRange(2,20);limit.setValue(8);lay.addWidget(limit)
        overlap=QCheckBox('Rút đuôi câu chồng lấn nếu không cắt mất từ');lay.addWidget(overlap)
        report=QLabel('Bấm Xem thay đổi để kiểm tra trước khi áp dụng.');report.setWordWrap(True);lay.addWidget(report)
        buttons=QDialogButtonBox(QDialogButtonBox.Apply|QDialogButtonBox.Cancel);lay.addWidget(buttons)
        apply=buttons.button(QDialogButtonBox.Apply);apply.setText('Xem thay đổi')
        state={}
        def reset(*_):state.clear();apply.setText('Xem thay đổi')
        for control in (shift,limit):control.valueChanged.connect(reset)
        for control in (split,overlap):control.toggled.connect(reset)
        def commit():
            if 'project' in state:
                self._remember_automation();self.doc=state['project']
                self._fill_table();self._accept_edit();self._snapshot_document();d.accept();return
            try:
                project,changes=transform(self.doc,offset=shift.value(),max_words=limit.value() if split.isChecked() else 0,close_overlaps=overlap.isChecked())
                if not changes:report.setText('Không có thay đổi.');return
                state['project']=project
                report.setText(f'{len(self.doc.rows)} → {len(project.rows)} câu\n'+'\n'.join(dict.fromkeys(changes)))
                apply.setText('Áp dụng thay đổi')
            except ValueError as exc:report.setText(str(exc))
        apply.clicked.connect(commit);buttons.rejected.connect(d.reject);d.exec()

    def _effect_changed(self):
        if self._ui_lock:return
        _,row=self._selected_row()
        if row:row.visual.effect=self.effect_choice.currentData();self._accept_edit()

    def _apply_text_all(self):
        if not self.doc:return
        self._remember_automation()
        for row in self.doc.rows:
            row.visual.font=self.font_choice.currentData()
            row.visual.effect=self.effect_choice.currentData()
        self._accept_edit();self._snapshot_document()
        self.status.setText(f'Đã áp dụng font và hiệu ứng cho {len(self.doc.rows)} câu.')

    def _generate_lyrics(self):
        if not self._allow_replace():return
        if not self.audio:
            self.inspector_tabs.setCurrentIndex(0)
            QMessageBox.information(self,'AI Lyrics','Chọn audio trước.');return
        if (self.worker and self.worker.isRunning()) or (getattr(self,'lyrics_worker',None) and self.lyrics_worker.isRunning()):return
        from .lyrics import ai_runtime_status
        from .vocal_bridge import ENGINE_LABELS, is_experiment, pilot_ready
        if is_experiment(self.asr_model.currentData()):
            if self.original_lyrics_box.toPlainText().strip() and self.asr_model.currentData() not in ENGINE_LABELS:
                QMessageBox.information(self, 'AI Lyrics', 'Chọn medium để căn lời chuẩn hoặc xóa lời chuẩn để nhận diện tự động.')
                return
            if not pilot_ready(self.asr_model.currentData()):
                QMessageBox.warning(self, 'AI Lyrics', 'Không tìm thấy checkpoint đã xác minh. Hãy chọn medium.')
                return
            ok = True
        else:
            ok,message=ai_runtime_status()
        if not ok:
            self._install_ai_dependencies('asr');return
        # Freeze this panel while ASR runs to avoid applying results to a different song/edit.
        self.setEnabled(False)
        self.progress.setRange(0,0)
        self.lyrics_worker=LyricsWorker(self.audio,self.folder/'Lyrics',self.asr_model.currentData(),self.asr_language.currentData(),self,
            original=self.original_lyrics_box.toPlainText().strip() or None,filter_promos=self.asr_filter_promos.isChecked())
        self.lyrics_worker.status.connect(self.status.setText)
        def ready(path):
            self.lyrics_file=Path(path);self._load_document()
            info=self._show_lyric_exports(self.lyrics_file)
            if self.doc:
                for row in self.doc.rows:
                    row.timing_source=('estimated' if info.get('original_preserved') else 'asr') if row.words else 'line_only'
            self._refresh_quality();self._snapshot_document()
            self.lyrics_name.setText('Đã xuất LRC + SRT · '+Path(path).stem)
            self._dirty=True;self._invalidate_preview();self._schedule_live_preview()
            self._auto_undo=None;self.undo_auto_btn.setEnabled(False)
            self.progress.setRange(0,100);self.progress.setValue(100)
        self.lyrics_worker.ready.connect(ready)
        self.lyrics_worker.failed.connect(self._lyrics_failed)
        self.lyrics_worker.finished.connect(lambda:self.setEnabled(True))
        self.lyrics_worker.start()
