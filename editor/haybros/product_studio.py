"""Production workflow: real templates, custom fonts, word timing and project files."""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path
import shutil,subprocess,sys,uuid
from PySide6.QtCore import Qt,QThread,Signal,QTimer,QSize
from PySide6.QtGui import QPixmap,QImage,QIcon,QFontDatabase
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,
    QToolButton,QScrollArea,QFileDialog,QDialog,QDialogButtonBox,QMessageBox,QTextEdit,QComboBox)

class ProductionTask(QThread):
    status=Signal(str)
    ready=Signal(object)
    failed=Signal(str)
    def __init__(self,job,parent):super().__init__(parent);self.job=job
    def run(self):
        try:self.ready.emit(self.job(self.status.emit))
        except Exception as exc:self.failed.emit(str(exc))

class ProductStudioMixin:
    def _render_lines(self):
        from .lyrics import LyricLine
        return [LyricLine(r.start,r.end,r.text,deepcopy(r.words)) for r in self.doc.rows] if self.doc else None

    def _aspect_changed(self):
        self._update_export_size()
        self._project_dirty=True
        self._invalidate_preview();self._schedule_live_preview()

    def _layout_changed(self):
        if self._ui_lock:return
        _,row=self._selected_row()
        if row:row.visual.layout=self.layout_choice.currentData();self._accept_edit()

    def _select_font_for_row(self,row):
        value=('custom:'+row.visual.font_path) if row and row.visual.font_path else (row.visual.font if row else 'serif')
        index=self.font_choice.findData(value)
        if index<0 and row and row.visual.font_path:
            self.font_choice.addItem(Path(row.visual.font_path).stem,value);index=self.font_choice.count()-1
        self.font_choice.setCurrentIndex(max(0,index))

    def _import_font(self):
        filename=QFileDialog.getOpenFileName(self,'Nhập font chữ','','Font (*.ttf *.otf)')[0]
        if not filename:return
        try:
            from .cinematic_lyrics import validate_font_file
            source=Path(filename);validate_font_file(str(source))
            import hashlib
            folder=self.folder/'fonts';folder.mkdir(parents=True,exist_ok=True)
            target=folder/(hashlib.sha256(source.read_bytes()).hexdigest()[:12]+source.suffix.lower())
            if source.resolve()!=target.resolve():shutil.copy2(source,target)
            QFontDatabase.addApplicationFont(str(target))
            value='custom:'+str(target.resolve());index=self.font_choice.findData(value)
            if index<0:self.font_choice.addItem(source.stem,value);index=self.font_choice.count()-1
            self.font_choice.setCurrentIndex(index)
            self.status.setText('Đã nhập font: '+source.stem+' · dùng cùng tệp font cho preview và xuất.')
        except (ValueError,OSError) as exc:QMessageBox.warning(self,'Không nhập được font',str(exc))

    def _apply_text_all(self):
        if not self.doc:return
        self._remember_automation()
        value=self.font_choice.currentData() or 'sans'
        for row in self.doc.rows:
            row.visual.font='sans' if value.startswith('custom:') else value
            row.visual.font_path=value[7:] if value.startswith('custom:') else ''
            row.visual.layout=self.layout_choice.currentData()
            row.visual.effect=self.effect_choice.currentData()
            row.visual.scale=self.scale_slider.value()
        self._accept_edit();self._snapshot_document()
        self.status.setText(f'Đã áp dụng bố cục, font và hiệu ứng cho {len(self.doc.rows)} câu.')

    def _build_preset_gallery(self):
        from .cinematic_lyrics import draw_cinematic_frame
        from .lyrics import LyricLine
        page=QWidget();layout=QVBoxLayout(page);layout.setContentsMargins(4,12,4,8);layout.setSpacing(10)
        title=QLabel('MẪU VIDEO NHẠC');title.setObjectName('overline');layout.addWidget(title)
        info=QLabel('Chọn mẫu cho câu đang chọn. Mỗi mẫu dùng cùng engine khi xem trước và xuất video.');info.setWordWrap(True);info.setObjectName('helper');layout.addWidget(info)
        approved=QPushButton('★ Chorus Impact · mẫu đã duyệt');approved.clicked.connect(self._apply_approved_template);layout.addWidget(approved)
        layout.addWidget(QLabel('Chữ lớn · tường chữ · camera lướt · đỏ / đen'))
        cinematic=QPushButton('Cinematic Lyrics · bố cục cũ / cả bài');cinematic.clicked.connect(self._apply_cinematic_template);layout.addWidget(cinematic)
        grid=QGridLayout();grid.setSpacing(9)
        words=[(.1,'Một'),(.5,'ngày'),(.9,'bình'),(1.3,'yên')]
        sample=[LyricLine(.1,2.,'Một ngày bình yên',words)]
        for i,(key,title) in enumerate([('cinematic','Cinematic'),('karaoke','Karaoke'),('subtitle','Hai dòng'),('outline','Bold Outline')]):
            image=draw_cinematic_frame(1.05,sample,line_styles={'0.100':{'layout':key,'font':'sans'}},aspect_ratio='16:9')
            qim=QImage(image.tobytes(),image.width,image.height,image.width*3,QImage.Format_RGB888).copy()
            button=QToolButton();button.setText(title);button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setIcon(QIcon(QPixmap.fromImage(qim)));button.setIconSize(QSize(125,72));button.setMinimumHeight(104)
            button.setStyleSheet('QToolButton {background:#F6F9F6;border:1px solid #DAE7DC;border-radius:10px;padding:6px;color:#315F42;} QToolButton:hover {border-color:#55976B;background:#ECF6EC;}')
            button.clicked.connect(lambda checked=False,k=key:self._apply_preset(k));grid.addWidget(button,i//2,i%2)
        layout.addLayout(grid)
        info2=QLabel('Tất cả mẫu dùng chung audio, lyrics và timeline. Chọn mẫu không mở editor khác.');info2.setWordWrap(True);layout.addWidget(info2)
        apply=QPushButton('Áp dụng kiểu đang chọn cho cả bài');apply.clicked.connect(self._apply_text_all);layout.addWidget(apply)
        explanation=QLabel('Ảnh trên là mẫu minh hoạ. Karaoke dùng timing từng từ; nếu chỉ có timing từng câu, cần căn lại ở “Căn từng từ”.');explanation.setWordWrap(True);explanation.setObjectName('helper');layout.addWidget(explanation)
        layout.addStretch(1);scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(page);return scroll

    def _apply_preset(self,key):
        if key=='cinematic':self._apply_cinematic_template();return
        if not self.doc:
            QMessageBox.information(self,'Chọn mẫu','Nạp hoặc tạo lyrics trước khi áp dụng mẫu.');return
        self._remember_automation()
        self.style_choice.setCurrentIndex(self.style_choice.findData('cinematic'))
        index,row=self._selected_row()
        if row is None:self.lyrics_table.selectRow(0);index,row=self._selected_row()
        row.visual.layout=key
        row.visual.font='serif' if key=='cinematic' else 'sans';row.visual.font_path=''
        row.visual.effect='rise' if key=='cinematic' else 'fade'
        self._row_selected();self._accept_edit();self._snapshot_document()
        self.status.setText('Đã áp dụng mẫu cho câu '+str(index+1)+'. Có thể áp dụng tiếp cho cả bài.')

    def _open_timing_studio(self):
        if not self.doc or not self.audio:
            QMessageBox.information(self,'Căn từng từ','Nạp audio và lyrics trước.');return
        from .timing_studio import TimingStudioDialog
        was_playing=False
        if self._player:self._player.pause()
        dialog=TimingStudioDialog(self.doc,self.audio,player=self._player,parent=self)
        if dialog.exec()==QDialog.Accepted:
            self._remember_automation();self.doc=dialog.project
            self._fill_table();self._accept_edit();self._snapshot_document()
            self.status.setText('Đã áp dụng timing từng từ; bản nhập gốc được giữ nguyên.')
        if self._player:self._player.pause()

    def _quality_findings(self):
        if not self.doc:return ['Chưa có lyrics.']
        findings=[]
        for i,row in enumerate(self.doc.rows):
            if not row.words or row.timing_source in ('line_only','estimated'):
                findings.append(f'Câu {i+1}: timing từng từ chưa được đo/kiểm tra ({row.timing_source}).')
            if len(row.text.split())/max(.001,row.end-row.start)>12:
                findings.append(f'Câu {i+1}: mật độ chữ cao; đây là gợi ý kiểm tra, không kết luận sai.')
            if i+1<len(self.doc.rows) and row.end>self.doc.rows[i+1].start+.01:
                findings.append(f'Câu {i+1}: chồng thời gian với câu tiếp theo; kiểm tra nếu không phải bè/duet.')
        return findings

    def _refresh_quality(self):
        if not hasattr(self,'quality_label'):return
        if not self.doc:self.quality_label.setText('Nạp hoặc tạo lyrics để kiểm tra timing.');return
        count=len(self._quality_findings())
        self.quality_label.setText(f'{len(self.doc.rows)} câu · {count} gợi ý cần nghe kiểm tra' if count else f'{len(self.doc.rows)} câu · không thấy lỗi cấu trúc; vẫn cần nghe kiểm tra')

    def _quality_dialog(self):
        findings=self._quality_findings()
        box=QMessageBox(self);box.setWindowTitle('Kiểm tra lyrics & timing')
        box.setText(f'{len(findings)} gợi ý cần kiểm tra.' if findings else 'Không phát hiện vấn đề cấu trúc. Điều này không chứng minh lời hát/timing đã đúng với audio.')
        box.setDetailedText('\n'.join(findings) if findings else 'Kiểm tra không đo độ chính xác nhận diện lời.');box.exec()

    def _save_project_file(self):
        if not self.audio and not self.footage.assets:
            QMessageBox.information(self,'Lưu dự án','Nạp audio hoặc footage trước.');return None
        filename=getattr(self,'_project_path',None)
        if not filename:filename=QFileDialog.getSaveFileName(self,'Lưu toàn bộ dự án',str(self.audio.with_suffix('.hayproject.json') if self.audio else self.folder/'Footage.hayproject.json'),'HAY Project (*.hayproject.json)')[0]
        if not filename:return None
        try:
            from .studio_project import save_studio_project
            path=Path(filename)
            if not path.name.endswith('.hayproject.json'):path=Path(str(path)+'.hayproject.json')
            save_studio_project(path,audio=self.audio,visual=self.visual,lyrics_file=self.lyrics_file,
                doc=self.doc,palette=self.palette,aspect_ratio=self.aspect_choice.currentData(),placement=self.placement.currentData(),fps=self.fps_choice.currentData(),
                render_style=self.style_choice.currentData(),export_options=self._export_options(),
                asr_language=self.asr_language.currentData(),asr_model=self.asr_model.currentData(),
                resolution=self.resolution_choice.currentData(),output_folder=self.folder,footage=self.footage)
            self._project_path=path;self._dirty=False;self._project_dirty=False
            self.status.setText('Đã lưu toàn bộ dự án: '+path.name);return path
        except (ValueError,OSError) as exc:QMessageBox.warning(self,'Không lưu được dự án',str(exc));return None

    def _allow_replace(self):
        if not self.audio and not self.footage.assets:return True
        if not (self._dirty or getattr(self,'_project_dirty',False)) or getattr(self,'_loading_project',False):return True
        answer=QMessageBox.question(self,'Dự án có thay đổi','Lưu thay đổi của dự án trước khi tiếp tục?',QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Save)
        if answer==QMessageBox.Cancel:return False
        return bool(self._save_project_file()) if answer==QMessageBox.Save else True

    def _open_project_file(self):
        if self._footage_busy():return
        if (self.worker and self.worker.isRunning()) or (getattr(self,'lyrics_worker',None) and self.lyrics_worker.isRunning()):return
        filename=QFileDialog.getOpenFileName(self,'Mở toàn bộ dự án','','HAY Project (*.hayproject.json)')[0]
        if not filename:return
        try:
            from .studio_project import load_studio_project
            data=load_studio_project(Path(filename))
            if data['audio'] is not None and not data['audio'].is_file():raise ValueError('Không tìm thấy audio gốc: '+str(data['audio']))
            if data['missing_assets']:
                if QMessageBox.question(self,'Thiếu tài nguyên','Một số tài nguyên không có:\n'+'\n'.join(data['missing_assets'])+'\nMở để kiểm tra? Font bị thiếu cần nhập lại trước khi xuất.',QMessageBox.Yes|QMessageBox.Cancel)!=QMessageBox.Yes:return
            from .auto_video import audio_duration
            if data['doc'] and data['audio'] and abs(audio_duration(data['audio'])-data['doc'].duration)>.1:raise ValueError('Thời lượng audio đã khác dự án. Cần kiểm tra đúng file audio trước.')
            if not self._allow_replace():return
            self._loading_project=True
            try:
                if data['audio']:self.set_audio(str(data['audio']))
                else:self._clear_footage_audio()
            finally:self._loading_project=False
            self.footage=data['footage'];self._footage_history=[];self._footage_redo=[];self._clip_selected=None;self._footage_refresh(dirty=False)
            self.doc=data['doc'];self.lyrics_file=data['lyrics_file'];self.visual=data['visual'] if data['visual'] and data['visual'].is_file() else None
            self.style_choice.setCurrentIndex(self.style_choice.findData(data['render_style']))
            self._restore_export_options(data['export_options'])
            self.resolution_choice.setCurrentIndex(self.resolution_choice.findData(data['resolution']))
            if data['output_folder'] is not None:self._set_output_folder(data['output_folder'])
            self.asr_language.setCurrentIndex(max(0,self.asr_language.findData(data['asr_language'])))
            index = self.asr_model.findData(data['asr_model'])
            if index < 0:
                QMessageBox.warning(self, 'AI Lyrics', 'Máy thiếu mô hình đã lưu trong dự án. Tạm chọn medium.')
                index = self.asr_model.findData('medium')
            self.asr_model.setCurrentIndex(index)
            self._migrate_single_visual()
            self._last_visual_frame=None;self._set_palette(data['palette'])
            self.aspect_choice.setCurrentIndex(self.aspect_choice.findData(data['aspect_ratio']))
            self.placement.setCurrentIndex(self.placement.findData(data['placement']))
            self.fps_choice.setCurrentIndex(self.fps_choice.findData(data.get('fps',30)))
            self._fill_table();self._snapshot_document();self._invalidate_preview();self._schedule_live_preview()
            self._sync_scrubber()
            self._project_path=Path(filename);self._dirty=False;self._project_dirty=False
            self.status.setText('Đã mở dự án đầy đủ: '+Path(filename).name)
            if self.footage.assets:self._import_footage([a.path for a in self.footage.assets if Path(a.path).is_file()],refresh_only=True)
        except (ValueError,OSError) as exc:QMessageBox.warning(self,'Không mở được dự án',str(exc))

    def _run_production_task(self,job,on_ready):
        if getattr(self,'lyrics_worker',None) and self.lyrics_worker.isRunning():return
        self.setEnabled(False)
        self.lyrics_worker=ProductionTask(job,self)
        self.lyrics_worker.status.connect(self.status.setText);self.lyrics_worker.ready.connect(on_ready)
        self.lyrics_worker.failed.connect(lambda text:QMessageBox.warning(self,'Tác vụ không hoàn tất',text[-2500:]))
        self.lyrics_worker.finished.connect(lambda:self.setEnabled(True));self.lyrics_worker.start()

    def _install_ai_dependencies(self,kind='asr'):
        package='faster-whisper>=1.1,<2' if kind=='asr' else 'stable-ts==2.19.1'
        if QMessageBox.question(self,'Cài hỗ trợ AI','Tải và cài '+package+' vào môi trường của app? Có thể cần tải nhiều thư viện/model và mất vài phút.',QMessageBox.Yes|QMessageBox.Cancel)!=QMessageBox.Yes:return
        def install(report):
            report('Đang cài hỗ trợ AI…')
            if kind=='alignment':
                from .forced_alignment import alignment_install_command
                command=alignment_install_command()
            else:command=[sys.executable,'-m','pip','install','--disable-pip-version-check',package]
            result=subprocess.run(command,capture_output=True,text=True)
            if result.returncode:raise RuntimeError(result.stderr[-2500:])
            return True
        self._run_production_task(install,lambda _:self.status.setText('Đã cài hỗ trợ. Hãy đóng/mở lại app trước khi tạo hoặc căn lyrics.'))

    def _align_lyrics(self):
        if not self.audio:return
        if not self._allow_replace():return
        from .forced_alignment import alignment_runtime_status,align_known_lyrics
        ok,message=alignment_runtime_status()
        if not ok:self._install_ai_dependencies('alignment');return
        dialog=QDialog(self);dialog.setWindowTitle('Căn audio theo lời chuẩn · thử nghiệm');dialog.resize(650,560)
        layout=QVBoxLayout(dialog)
        label=QLabel('Dán đúng lời của bản thu đang dùng. Bộ căn timing chạy local, không tự viết lại lời. Đây là tính năng thử nghiệm; giọng hát kéo dài, bè và remix có thể cần sửa bằng waveform.');label.setWordWrap(True);layout.addWidget(label)
        text=QTextEdit();text.setAcceptRichText(False);text.setPlaceholderText('Mỗi dòng là một câu hát…');layout.addWidget(text,1)
        if self.doc:text.setPlainText('\n'.join(r.text for r in self.doc.rows))
        load=QPushButton('Nạp lời từ TXT');layout.addWidget(load)
        def load_text():
            file=QFileDialog.getOpenFileName(dialog,'Nạp lời chuẩn','','Text (*.txt)')[0]
            if file:
                try:text.setPlainText(Path(file).read_text(encoding='utf-8-sig'))
                except OSError as exc:QMessageBox.warning(dialog,'TXT',str(exc))
        load.clicked.connect(load_text)
        model=QComboBox();model.addItems(['tiny','small','medium']);model.setCurrentText('small');layout.addWidget(model)
        language=QComboBox();language.addItem('Tiếng Việt','vi');language.addItem('English','en');layout.addWidget(language)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec()!=QDialog.Accepted:return
        value=text.toPlainText().strip()
        if not value:QMessageBox.information(self,'Lời chuẩn','Cần lời chuẩn để căn timing.');return
        audio=self.audio;base=self.folder/'generated'/('aligned-'+uuid.uuid4().hex)
        def align(report):return align_known_lyrics(audio,value,base,model_size=model.currentText(),language=language.currentData(),progress=report)
        def ready(result):
            paths,count=result;self.lyrics_file=Path(paths[0]);self._load_document()
            metadata=next((Path(x) for x in paths if str(x).endswith('.json')),None)
            if metadata:
                from .forced_alignment import project_from_alignment
                self.doc=project_from_alignment(metadata)
            if self.doc:
                for row in self.doc.rows:row.timing_source='forced'
            self._fill_table();self._accept_edit();self._snapshot_document()
            self.status.setText(f'Đã căn {count} câu theo lời chuẩn. Nghe kiểm tra trong Căn từng từ.')
        self._run_production_task(align,ready)


    def _create_motion_samples(self):
        if not self.audio:
            QMessageBox.information(self,'Mẫu chuyển động','Chọn audio trước. App sẽ tự cắt đoạn ngắn trên máy, không cần gửi audio lên dịch vụ khác.');return
        if not self.doc:
            answer=QMessageBox.question(self,'Thử thiết kế trước khi có lyrics','Chưa có timeline lyrics. Ba mẫu sẽ ghép audio thật với chữ lấy từ tên file để thử bố cục; đây không phải lời hát nhận diện. Tiếp tục?',QMessageBox.Yes|QMessageBox.Cancel,QMessageBox.Cancel)
            if answer!=QMessageBox.Yes:return
        from .motion_presets import generate_samples
        from .core import ffmpeg_path
        from datetime import datetime
        audio=Path(self.audio);rows=deepcopy(self.doc.rows) if self.doc else None
        folder=self.folder/('MotionSamples-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:5])
        fonts=Path(__file__).resolve().parents[1]/'assets_motion/fonts'
        def job(report):return generate_samples(audio,folder,rows=rows,ffmpeg=ffmpeg_path(),progress=report,fonts_dir=fonts)
        def ready(result):
            self.progress.setValue(100)
            elapsed=sum(x['render_seconds'] for x in result['outputs'])
            self.status.setText(f'Đã tạo 3 mẫu có audio · render {elapsed:.1f}s · '+result['text_source'])
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QMessageBox.information(self,'3 mẫu chuyển động đã xuất',f"Audio: {audio.name}\nĐoạn: {result['selection_start']:.2f}s – {result['selection_start']+result['selection_seconds']:.2f}s\n{result['selection_method']}\n{result['text_source']}\n\nBa video nằm trong:\n{folder}")
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        self.progress.setValue(0)
        self._run_production_task(job,ready)
