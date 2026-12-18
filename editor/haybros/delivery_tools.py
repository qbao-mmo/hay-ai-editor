"""Visible output locations, native export settings and the preserved template."""
from pathlib import Path
import json
import tempfile
import uuid


class DeliveryToolsMixin:
    def _update_export_size(self):
        if not hasattr(self,'resolution_choice'):return
        from .export_settings import dimensions
        width,height=dimensions(self.aspect_choice.currentData(),self.resolution_choice.currentData())
        self.export_size_label.setText(f'Xuất: {width} × {height} · Preview: 720p')
        if self.style_choice.currentData()=='kinetic':
            self.export_size_label.setToolTip('Kinetic cổ điển có nguồn dựng 540p và được phóng lên. Cinematic Lyrics và Chorus Impact dựng chữ ở độ phân giải xuất đã chọn.')
        else:self.export_size_label.setToolTip('Chữ được dựng ở đúng kích thước xuất; preview nhẹ hơn để nghe/duyệt nhanh.')

    def _resolution_changed(self):
        self.settings.setValue('Export/resolution',self.resolution_choice.currentData())
        self._aspect_changed()

    def _set_output_folder(self,folder):
        path=Path(folder).expanduser().resolve()
        if path.exists() and not path.is_dir():raise ValueError('Thư mục xuất không hợp lệ.')
        self.folder=path;self._project_dirty=True
        self.settings.setValue('Export/folder',str(path))
        self.output_folder_label.setText(str(path));self.output_folder_label.setToolTip(str(path))

    def _pick_output_folder(self):
        from PySide6.QtWidgets import QFileDialog,QMessageBox
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self,'Đang xuất','Đợi video xuất xong trước khi đổi thư mục.');return
        folder=QFileDialog.getExistingDirectory(self,'Chọn thư mục lưu video và lyrics',str(self.folder))
        if folder:self._set_output_folder(folder)

    def _open_render_folder(self):
        from PySide6.QtWidgets import QMessageBox
        path=getattr(self,'last_render_path',None)
        if not path or not Path(path).parent.is_dir():
            QMessageBox.information(self,'Thư mục video','Chưa có video xuất xong hoặc thư mục đã di chuyển.');return
        self._open(Path(path).parent)

    def _open_lyrics_folder(self):
        from PySide6.QtWidgets import QMessageBox
        if self.lyrics_file and Path(self.lyrics_file).parent.is_dir():self._open(Path(self.lyrics_file).parent)
        else:QMessageBox.information(self,'Thư mục lyrics','Tạo hoặc nạp lyrics trước. Đường dẫn sẽ hiện sau khi ghi file thành công.')

    def _show_lyric_exports(self,path):
        path=Path(path);info={}
        report=path.with_suffix('.lyrics-info.json')
        try:
            if report.is_file():info=json.loads(report.read_text(encoding='utf-8-sig'))
        except (ValueError,OSError):pass
        files=[item for item in (path.with_suffix('.lrc'),path.with_suffix('.srt')) if item.is_file()]
        self.lyrics_folder_btn.setEnabled(bool(files))
        self.lyrics_name.setToolTip('\n'.join(str(item) for item in files))
        warnings=info.get('warnings',[])
        message='Đã ghi: '+' · '.join(str(item) for item in files)
        if warnings:message+='\nCần kiểm tra: '+'\n'.join(warnings)
        self.status.setText(message)
        if warnings:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self,'Lyrics đã xuất · cần kiểm tra',message)
        return info

    def _record_failure(self,kind,message):
        from datetime import datetime,timezone
        data=dict(kind=kind,error=str(message),stage=self.status.text(),audio=str(self.audio or ''),
            language=self.asr_language.currentData(),model=self.asr_model.currentData(),
            output_folder=str(self.folder),utc=datetime.now(timezone.utc).isoformat())
        for folder in (self.folder/'Reports',Path(tempfile.gettempdir())/'HAY AI Editor'/'Reports'):
            try:
                folder.mkdir(parents=True,exist_ok=True)
                path=folder/(kind+'-'+uuid.uuid4().hex[:10]+'.json')
                path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                return path
            except OSError:continue
        return None

    def _lyrics_failed(self,message):
        from PySide6.QtWidgets import QMessageBox
        report=self._record_failure('lyrics-error',message)
        self.progress.setRange(0,100);self.progress.setValue(0)
        self.status.setText('Không xuất được lyrics: '+message[:350])
        detail=message+('\n\nBáo cáo lỗi: '+str(report) if report else '')
        QMessageBox.warning(self,'Auto Lyrics chưa hoàn tất',detail)

    def _activate_video_template(self,index):
        key=self.style_choice.itemData(index)
        if key=='cinematic':self._apply_cinematic_template()
        elif key=='chorus_impact':self._apply_approved_template()

    def _apply_cinematic_template(self):
        from .cinematic_lyrics import LYRIC_COLOR_PRESETS
        if self.doc:self._remember_automation()
        self.style_choice.setCurrentIndex(self.style_choice.findData('cinematic'))
        self._set_palette(LYRIC_COLOR_PRESETS['original'])
        if self.doc:
            for row in self.doc.rows:
                row.visual.font='serif';row.visual.font_path='';row.visual.layout='cinematic'
                row.visual.effect='rise';row.visual.scale=100;row.visual.x=0.;row.visual.y=0.
            self._row_selected();self._accept_edit();self._snapshot_document()
        self.status.setText('Cinematic Lyrics bản cũ · chữ serif, nhấn từ, nền ảnh/video và timeline hiện tại.')
