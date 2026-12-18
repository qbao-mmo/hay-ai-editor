"""Audio-backed, non-destructive editor for lyric word onsets.

Waveforms come from the selected source audio. Existing timestamps are retained
until the user moves them; evenly spaced estimates require an explicit action.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import math
import subprocess

import numpy as np
from PySide6.QtCore import Qt, QRectF, QThread, Signal, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QFont, QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QListWidget,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QDoubleSpinBox, QCheckBox, QDialogButtonBox, QSplitter, QWidget, QSlider,
)


def word_bounds(row, index: int) -> tuple[float, float]:
    """Legal onset interval; adjacent onsets are never changed as a side effect."""
    if not 0 <= index < len(row.words):
        raise ValueError('Chọn một từ có timestamp trước.')
    lo = float(row.start if index == 0 else row.words[index-1][0])
    hi = float(row.end-.000001 if index+1 == len(row.words) else row.words[index+1][0])
    return max(float(row.start), lo), min(float(row.end)-.000001, hi)


def move_word(row, index: int, seconds: float, *, clamp: bool = False) -> float:
    """Move one onset while preserving line bounds, text and every other onset."""
    value = float(seconds)
    if not math.isfinite(value):
        raise ValueError('Thời gian phải là số hữu hạn.')
    lo, hi = word_bounds(row, index)
    if hi < lo:
        raise ValueError('Các timestamp hiện tại không hợp lệ. Hãy sửa dòng trước.')
    if clamp:
        value = min(hi, max(lo, value))
    elif not lo <= value <= hi:
        raise ValueError(f'Từ này phải nằm trong khoảng {lo:.3f}–{hi:.3f} giây.')
    # Keep sub-ms boundary precision if an imported end is not millisecond aligned.
    value = min(hi, max(lo, round(value, 3)))
    row.words[index] = (value, row.words[index][1])
    if hasattr(row, 'timing_source'):
        row.timing_source = 'manual'
    return value


def initialize_estimates(row) -> None:
    """Explicit local estimate only. Does not claim to align a vocal performance."""
    tokens = row.text.split()
    if not tokens or row.end <= row.start:
        raise ValueError('Câu cần có lời và khoảng thời gian hợp lệ.')
    step = (row.end-row.start)/len(tokens)
    row.words = [(float(row.start+i*step), token) for i, token in enumerate(tokens)]
    if hasattr(row, 'timing_source'):
        row.timing_source = 'estimated'


class _WaveformWorker(QThread):
    ready = Signal(int, object, float, float, str)

    def __init__(self, audio: Path, row_id: int, start: float, end: float, parent=None):
        super().__init__(parent)
        self.audio, self.row_id = Path(audio), row_id
        self.start_seconds, self.end_seconds = start, end
        self.process = None

    def stop(self):
        self.requestInterruption()
        process = self.process
        if process is not None and process.poll() is None:
            try: process.terminate()
            except OSError: pass

    def run(self):
        peaks, message = [], ''
        duration = min(300., max(.05, self.end_seconds-self.start_seconds))
        try:
            from .core import ffmpeg_path, subproc_args
            if self.isInterruptionRequested(): return
            command = [ffmpeg_path(), '-hide_banner', '-loglevel', 'error',
                       '-ss', f'{self.start_seconds:.6f}', '-i', str(self.audio),
                       '-t', f'{duration:.6f}', '-vn', '-ac', '1', '-ar', '1000',
                       '-f', 'f32le', 'pipe:1']
            self.process = subprocess.Popen(command, stdout=subprocess.PIPE,
                                            stderr=subprocess.PIPE, **subproc_args())
            if self.isInterruptionRequested(): self.stop()
            try:
                raw, error = self.process.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill(); self.process.communicate()
                raise ValueError('Phân tích audio quá thời gian; vẫn có thể chỉnh bằng bảng.')
            if self.isInterruptionRequested(): return
            if self.process.returncode:
                raise ValueError(error.decode(errors='replace')[-180:] or 'Không đọc được audio.')
            samples = np.frombuffer(raw, dtype='<f4')
            if not samples.size: raise ValueError('Đoạn audio không có mẫu âm thanh.')
            # A compact real peak envelope. No synthetic filler samples.
            block = max(1, math.ceil(samples.size/1600))
            peaks = [float(np.max(np.abs(samples[i:i+block]))) for i in range(0, samples.size, block)]
            top = max(.00001, float(np.percentile(peaks, 98)))
            peaks = np.clip(np.asarray(peaks)/top, 0, 1).tolist()
            if self.end_seconds-self.start_seconds > 300:
                message = 'Câu dài: waveform hiển thị 300 giây đầu; bảng vẫn chỉnh được tất cả từ.'
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            message = 'Không có waveform: '+str(exc)
        if not self.isInterruptionRequested():
            self.ready.emit(self.row_id, peaks, self.start_seconds,
                            self.start_seconds+duration, message)


class WordWaveform(QWidget):
    selected = Signal(int)
    dragged = Signal(int, float, bool)  # first drag notification takes undo snapshot
    seek = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(165)
        self.setMouseTracking(True)
        self.row = None; self.peaks = []
        self.audio_start = self.view_start = 0.
        self.audio_end = self.view_end = 1.
        self.current = -1; self.playhead = 0.; self.zoom = 1
        self._drag_index = -1; self._first_drag = True

    def set_row(self, row):
        self.row = row; self.peaks = []; self.current = -1
        self.audio_start = max(0., row.start-.3)
        self.audio_end = row.end+.3
        self.view_start, self.view_end = self.audio_start, self.audio_end
        self.update()

    def set_peaks(self, peaks, start, end):
        self.peaks = list(peaks); self.audio_start, self.audio_end = start, end
        self.set_zoom(self.zoom)

    def set_zoom(self, zoom):
        self.zoom = max(1, int(zoom))
        if not self.row: return
        full_start, full_end = max(0., self.row.start-.3), self.row.end+.3
        width = max(.2, (full_end-full_start)/self.zoom)
        focus = self.row.words[self.current][0] if 0 <= self.current < len(self.row.words) else (self.row.start+self.row.end)/2
        self.view_start = max(full_start, min(full_end-width, focus-width/2))
        self.view_end = min(full_end, self.view_start+width)
        self.update()

    def _x(self, seconds):
        return 16+(seconds-self.view_start)/max(.001, self.view_end-self.view_start)*max(1, self.width()-32)

    def _time(self, x):
        return self.view_start+(x-16)/max(1, self.width()-32)*(self.view_end-self.view_start)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or not self.row: return
        near = [(abs(self._x(t)-event.position().x()), i) for i, (t, _) in enumerate(self.row.words)
                if self.view_start <= t <= self.view_end]
        if near and min(near)[0] < 12:
            self._drag_index = min(near)[1]; self._first_drag = True
            self.selected.emit(self._drag_index)
            self.setCursor(Qt.ClosedHandCursor)
        else:
            self.seek.emit(max(self.row.start, min(self.row.end, self._time(event.position().x()))))

    def mouseMoveEvent(self, event):
        if self._drag_index >= 0:
            self.dragged.emit(self._drag_index, self._time(event.position().x()), self._first_drag)
            self._first_drag = False

    def mouseReleaseEvent(self, event):
        self._drag_index = -1; self.setCursor(Qt.ArrowCursor)

    def paintEvent(self, event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor('#F5FAF5'))
        p.setFont(QFont('Arial',9))
        for i in range(6):
            at=self.view_start+(self.view_end-self.view_start)*i/5
            x=self._x(at);p.setPen(QPen(QColor('#E0EAE1'),1))
            p.drawLine(round(x),25,round(x),self.height()-28)
            p.setPen(QColor('#698470'));p.drawText(QRectF(x-30,4,70,20),Qt.AlignCenter,f'{at:.2f}s')
        mid=(self.height()+4)/2; amp=max(12,(self.height()-76)/2)
        p.setPen(QPen(QColor('#85B293'),1.3))
        for i, peak in enumerate(self.peaks):
            at=self.audio_start+(self.audio_end-self.audio_start)*i/max(1,len(self.peaks)-1)
            if self.view_start <= at <= self.view_end:
                x=round(self._x(at));a=peak*amp
                p.drawLine(x,round(mid-a),x,round(mid+a))
        if not self.peaks:
            p.setPen(QColor('#8A9E8D'));p.drawText(self.rect(),Qt.AlignCenter,'Đang đọc waveform / chỉnh timing bằng bảng bên dưới')
        if self.row:
            for i,(at,word) in enumerate(self.row.words):
                if not self.view_start <= at <= self.view_end:continue
                x=self._x(at);active=i==self.current
                p.setPen(QPen(QColor('#1E6146') if active else QColor('#94B49A'),2 if active else 1))
                p.drawLine(round(x),27,round(x),self.height()-28)
                p.setBrush(QColor('#1E6146') if active else QColor('#B7D3BD'))
                p.drawEllipse(QRectF(x-4,25,8,8))
                if active or self._x(at+.3)-x>40:
                    p.setPen(QColor('#28563C'))
                    p.drawText(QRectF(x-32,self.height()-27,100,23),Qt.AlignLeft,p.fontMetrics().elidedText(word,Qt.ElideRight,95))
        if self.view_start <= self.playhead <= self.view_end:
            x=self._x(self.playhead);p.setPen(QPen(QColor('#C77645'),1.5));p.drawLine(round(x),25,round(x),self.height()-28)
        p.end()


class TimingStudioDialog(QDialog):
    """Edit a copy. Caller commits ``project`` only when exec() returns Accepted."""
    def __init__(self, project, audio_path, player=None, parent=None):
        super().__init__(parent)
        self.project=deepcopy(project);self.audio_path=Path(audio_path) if audio_path else None
        self.player=player;self.estimated_rows=set();self._undo=[];self._lock=False
        self._tap_sequence=[];self._tap_row=-1;self._listening=False
        self._wave_worker=None;self._pending_wave=None;self._pending_result=None
        self._initial_position=self.player.position() if self.player else 0
        self.setWindowTitle('Căn từng từ theo audio · Timing Studio')
        self.resize(920,690);self.setMinimumSize(780,590)
        outer=QVBoxLayout(self);outer.setSpacing(10)
        heading=QLabel('Nghe từng câu, kéo mốc từ hoặc bấm SPACE theo thời điểm hát.');heading.setWordWrap(True);outer.addWidget(heading)
        split=QSplitter(Qt.Horizontal);outer.addWidget(split,1)
        self.lines=QListWidget();self.lines.setMinimumWidth(160);self.lines.setMaximumWidth(250)
        for i,row in enumerate(self.project.rows):self.lines.addItem(f'{i+1:02d}  {row.text}')
        split.addWidget(self.lines)
        right=QWidget();body=QVBoxLayout(right);body.setContentsMargins(4,0,0,0);body.setSpacing(8)
        self.caption=QLabel();self.caption.setWordWrap(True);body.addWidget(self.caption)
        self.waveform=WordWaveform();body.addWidget(self.waveform)
        zoomrow=QHBoxLayout();zoomrow.addWidget(QLabel('Phóng to waveform'))
        self.zoom=QSlider(Qt.Horizontal);self.zoom.setRange(1,16);self.zoom.setValue(1);zoomrow.addWidget(self.zoom,1);body.addLayout(zoomrow)
        transport=QHBoxLayout()
        self.listen=QPushButton('Nghe câu');self.listen.clicked.connect(self._listen_line);transport.addWidget(self.listen)
        self.pause=QPushButton('Dừng');self.pause.clicked.connect(self._pause);transport.addWidget(self.pause)
        self.loop=QCheckBox('Lặp câu');transport.addWidget(self.loop)
        self.position=QLabel('00:00.000');transport.addWidget(self.position);transport.addStretch();body.addLayout(transport)
        self.table=QTableWidget(0,2);self.table.setHorizontalHeaderLabels(['Từ / nhóm từ','Bắt đầu (giây)'])
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows);self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers);body.addWidget(self.table,1)
        edit=QHBoxLayout();edit.addWidget(QLabel('Mốc từ được chọn'))
        self.onset=QDoubleSpinBox();self.onset.setDecimals(3);self.onset.setSingleStep(.01);self.onset.setSuffix(' s');edit.addWidget(self.onset)
        self.tap=QPushButton('Ghi từ tại playhead');self.tap.clicked.connect(self._tap);edit.addWidget(self.tap);body.addLayout(edit)
        self.tap_mode=QCheckBox('SPACE căn lần lượt từ đầu câu (bỏ chọn: SPACE phát/dừng)');body.addWidget(self.tap_mode)
        self.tap_mode.toggled.connect(self._reset_taps)
        controls=QHBoxLayout()
        self.estimate=QPushButton('Tạo mốc ước lượng');self.estimate.clicked.connect(self._estimate);controls.addWidget(self.estimate)
        self.undo=QPushButton('Hoàn tác');self.undo.clicked.connect(self._undo_once);self.undo.setEnabled(False);controls.addWidget(self.undo);controls.addStretch();body.addLayout(controls)
        self.status=QLabel();self.status.setWordWrap(True);body.addWidget(self.status)
        split.addWidget(right);split.setSizes([210,650])
        buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText('Áp dụng timing');buttons.button(QDialogButtonBox.Cancel).setText('Hủy')
        buttons.accepted.connect(self._accept);buttons.rejected.connect(self.reject);outer.addWidget(buttons)
        self.lines.currentRowChanged.connect(self._select_line)
        self.table.itemSelectionChanged.connect(self._select_word)
        self.onset.editingFinished.connect(self._set_onset)
        self.zoom.valueChanged.connect(self.waveform.set_zoom)
        self.waveform.selected.connect(self.table.selectRow)
        self.waveform.dragged.connect(self._drag_word);self.waveform.seek.connect(self._seek)
        self.space=QShortcut(QKeySequence('Space'),self);self.space.activated.connect(self._space)
        self.timer=QTimer(self);self.timer.setInterval(40);self.timer.timeout.connect(self._tick)
        if self.player:self.timer.start()
        else:
            for widget in (self.listen,self.pause,self.loop,self.tap,self.tap_mode):widget.setEnabled(False)
        if self.project.rows:self.lines.setCurrentRow(0)
        else:self.status.setText('Dự án chưa có lời hát.')

    def _row(self):
        index=self.lines.currentRow()
        return self.project.rows[index] if 0<=index<len(self.project.rows) else None

    def _push_undo(self):
        self._undo.append((deepcopy(self.project),set(self.estimated_rows)))
        self._undo=self._undo[-50:];self.undo.setEnabled(True)

    def _undo_once(self):
        if not self._undo:return
        self._reset_taps()
        selected=self.lines.currentRow();word=self.table.currentRow()
        self.project,self.estimated_rows=self._undo.pop();self.undo.setEnabled(bool(self._undo))
        self._fill_words();self.waveform.row=self._row();self.table.selectRow(max(0,word));self.waveform.update()
        self._describe();self.status.setText('Đã hoàn tác; các mốc khác giữ nguyên.')

    def _describe(self):
        row=self._row()
        if not row:return
        index=self.lines.currentRow()
        source='ƯỚC LƯỢNG CHIA ĐỀU · cần nghe và sửa từng mốc' if index in self.estimated_rows else 'Timestamp từ file / AI · cần nghe kiểm tra'
        if not row.words:source='Chưa có timestamp từng từ. Tạo mốc ước lượng là thao tác riêng, không phải căn tự động.'
        self.caption.setText(f'{row.start:.3f}–{row.end:.3f}s · {row.text}\n{source}')
        self.estimate.setEnabled(not bool(row.words))

    def _select_line(self,index):
        row=self._row()
        if not row:return
        self._pause();self._reset_taps();self._describe();self._fill_words();self.waveform.set_row(row)
        if row.words:self.table.selectRow(0)
        self.status.setText('Kéo mốc xanh để chỉnh. Mốc cam là vị trí đang nghe.' if self.player else 'Máy hiện tại chưa có backend phát audio; vẫn chỉnh được waveform và mốc số.')
        self._pending_wave=(index,max(0.,row.start-.3),min(self.project.duration,row.end+.3))
        self._start_pending_wave()

    def _fill_words(self):
        self._lock=True
        try:
            row=self._row();self.table.setRowCount(len(row.words) if row else 0)
            if row:
                for i,(at,word) in enumerate(row.words):
                    self.table.setItem(i,0,QTableWidgetItem(word));self.table.setItem(i,1,QTableWidgetItem(f'{at:.3f}'))
        finally:self._lock=False

    def _select_word(self):
        if self._lock:return
        row=self._row();index=self.table.currentRow();self._lock=True
        try:
            valid=bool(row and 0<=index<len(row.words));self.onset.setEnabled(valid and not self.tap_mode.isChecked())
            self.waveform.current=index
            if valid:
                lo,hi=word_bounds(row,index);self.onset.setRange(lo,hi);self.onset.setValue(row.words[index][0])
            self.waveform.set_zoom(self.zoom.value())
        finally:self._lock=False

    def _refresh_word(self,index):
        self._lock=True
        try:
            self.table.item(index,1).setText(f'{self._row().words[index][0]:.3f}')
            self.onset.setValue(self._row().words[index][0]);self.waveform.update()
        finally:self._lock=False

    def _set_onset(self):
        if self._lock or self.tap_mode.isChecked():return
        row=self._row();index=self.table.currentRow()
        if not row or not 0<=index<len(row.words):return
        value=self.onset.value()
        if abs(value-row.words[index][0])<.0005:return
        try:
            self._push_undo();move_word(row,index,value);self._refresh_word(index)
            self.status.setText('Đã sửa đúng một mốc từ; các timestamp khác được giữ nguyên.')
        except ValueError as exc:self.status.setText(str(exc));self._select_word()

    def _drag_word(self,index,seconds,first):
        if self.tap_mode.isChecked():return
        row=self._row()
        if not row:return
        try:
            if first:self._push_undo()
            move_word(row,index,seconds,clamp=True);self._refresh_word(index)
            self.status.setText(f'{row.words[index][1]} → {row.words[index][0]:.3f}s')
        except ValueError as exc:self.status.setText(str(exc))

    def _estimate(self):
        row=self._row()
        if not row or row.words:return
        self._push_undo();initialize_estimates(row);self.estimated_rows.add(self.lines.currentRow())
        self._fill_words();self._describe();self.table.selectRow(0);self.waveform.update()
        self.status.setText('Đây là mốc chia đều, chưa được căn theo giọng hát. Hãy nghe và dùng SPACE / kéo mốc để sửa.')

    def _listen_line(self):
        row=self._row()
        self._reset_taps()
        if self.player and row:
            self._listening=True;self.player.setPosition(round(row.start*1000));self.player.play()

    def _pause(self):
        self._listening=False
        if self.player:self.player.pause()

    def _seek(self,seconds):
        self.waveform.playhead=seconds;self.waveform.update()
        if self.player:self.player.setPosition(round(seconds*1000))

    def _space(self):
        if self.tap_mode.isChecked():self._tap();return
        if not self.player:return
        try:playing=self.player.playbackState().name=='PlayingState'
        except AttributeError:playing=False
        if playing:self._pause()
        else:self._listening=True;self.player.play()

    def _reset_taps(self,*_):
        self._tap_sequence=[];self._tap_row=-1
        if hasattr(self,'table'):
            self._fill_words();self._select_word()

    def _record_sequence(self):
        row=self._row()
        if not self.player or not row or not row.words:
            self.status.setText('Cần các từ có sẵn và audio đang phát.');return
        if self._tap_row!=self.lines.currentRow():self._tap_sequence=[];self._tap_row=self.lines.currentRow()
        at=self.player.position()/1000.
        if not row.start<=at<row.end:
            self.status.setText('Bấm Nghe câu rồi nhấn SPACE khi từng từ bắt đầu hát.');return
        if self._tap_sequence and at<self._tap_sequence[-1]:
            self.status.setText('Lần ghi phải tăng dần; bấm Nghe câu để ghi lại từ đầu.');return
        self._tap_sequence.append(at)
        i=len(self._tap_sequence)-1
        self.table.item(i,1).setText(f'{at:.3f} *')
        if len(self._tap_sequence)==len(row.words):
            self._push_undo();row.words=[(at,word) for at,(_,word) in zip(self._tap_sequence,row.words)]
            if hasattr(row,'timing_source'):row.timing_source='manual'
            self.estimated_rows.discard(self.lines.currentRow())
            self._reset_taps();self._describe();self.table.selectRow(0);self.waveform.update()
            self.status.setText('Đã ghi trọn câu bằng vị trí phát audio. Có thể Hoàn tác để lấy lại mốc cũ.')
        else:
            self.table.selectRow(i+1)
            self.status.setText(f'Đã ghi tạm {i+1}/{len(row.words)} từ; tiếp theo: {row.words[i+1][1]}. Ghi đủ câu mới thay mốc cũ.')

    def _tap(self):
        if self.tap_mode.isChecked():self._record_sequence();return
        row=self._row();index=self.table.currentRow()
        if not self.player or not row or not 0<=index<len(row.words):return
        at=self.player.position()/1000.
        # Recording successive taps may cross an old estimated NEXT marker. Its
        # later words are not silently moved; user can undo or set those first.
        try:
            lo,hi=word_bounds(row,index)
            if not lo<=at<=hi:
                self.status.setText('Playhead ngoài khoảng hợp lệ của từ. Kéo mốc lân cận trước hoặc dùng bảng để mở khoảng.');return
            self._push_undo();move_word(row,index,at);self._refresh_word(index)
            if index+1<len(row.words):self.table.selectRow(index+1)
            self.status.setText(f'Đã ghi {row.words[index][1]} tại {at:.3f}s từ vị trí phát audio.')
        except ValueError as exc:self.status.setText(str(exc))

    def _tick(self):
        if not self.player:return
        at=self.player.position()/1000.;self.waveform.playhead=at;self.waveform.update()
        self.position.setText(f'{int(at//60):02}:{at%60:06.3f}')
        row=self._row()
        if row and self._listening and at>=row.end:
            if self.loop.isChecked():self.player.setPosition(round(row.start*1000));self.player.play()
            else:self._pause()

    def _start_pending_wave(self):
        if self._wave_worker or self._pending_wave is None:return
        if not self.audio_path or not self.audio_path.is_file():
            self._pending_wave=None;self.status.setText('Không tìm thấy audio. Bạn vẫn có thể sửa mốc số.');return
        index,start,end=self._pending_wave;self._pending_wave=None
        self._wave_worker=_WaveformWorker(self.audio_path,index,start,end,self)
        self._wave_worker.ready.connect(self._wave_ready);self._wave_worker.finished.connect(self._wave_finished)
        self._wave_worker.start()

    def _wave_ready(self,index,peaks,start,end,message):
        if index!=self.lines.currentRow():return
        self.waveform.set_peaks(peaks,start,end)
        if message:self.status.setText(message)

    def _wave_finished(self):
        worker=self._wave_worker;self._wave_worker=None
        if worker:worker.deleteLater()
        if self._pending_result is not None:
            result=self._pending_result;self._pending_result=None;super().done(result)
        else:self._start_pending_wave()

    def _accept(self):
        if self._tap_sequence:
            self.status.setText('Chưa ghi đủ từ trong câu. Ghi tiếp hoặc bỏ chọn chế độ SPACE để hủy lần ghi tạm.');return
        try:self.project.validate()
        except ValueError as exc:self.status.setText('Chưa áp dụng: '+str(exc));return
        self.accept()

    def done(self,result):
        self._pause();self.timer.stop()
        if result==QDialog.Rejected and self.player:self.player.setPosition(self._initial_position)
        self._pending_wave=None
        if self._wave_worker and self._wave_worker.isRunning():
            self._pending_result=result;self._wave_worker.stop()
            self.status.setText('Đang dừng đọc waveform…');return
        super().done(result)
