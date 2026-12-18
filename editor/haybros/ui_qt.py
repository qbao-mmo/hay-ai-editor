from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QUrl
from PySide6.QtGui import QImage, QPixmap, QDesktopServices, QDragEnterEvent, QDropEvent, QFont
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton, QListWidget,
    QListWidgetItem, QFileDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QComboBox,
    QCheckBox, QDoubleSpinBox, QSpinBox, QLineEdit, QProgressBar, QTextEdit,
    QMessageBox, QSlider, QSizePolicy, QScrollArea, QGroupBox, QFontComboBox,
    QDialog, QDialogButtonBox, QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView
)

from .core import (
    AUDIO_EXT, VIDEO_EXT, IMAGE_EXT, VISUAL_EXT, MAX_VISUALS, RenderOptions, batch_render, ffmpeg_info,
    ffmpeg_path, make_overlay, output_dimensions, preview_dimensions,
    system_diagnostic, subproc_args, visual_normalise_graph,
)
from .lyrics import find_lyrics, parse_lyrics, current_line, transcript_to_files, ai_runtime_status
from .typography import PRESET_LABELS, PLACEMENTS, typography_params
from .creative import SCENE_DESIGNS, SYMBOLS, generate_scene_plan, read_scene_plan, save_scene_plan
from .visual_designer import STYLES as VISUAL_STYLES, CONCEPTS as VISUAL_CONCEPTS, VARIATIONS as VISUAL_LAYOUTS, build_plan as visual_build_plan, export_scene_assets, render_reel
from .kinetic_ui import KineticStudioDialog

APP_NAME = "HAYBros Auto Editor"
ACCENT = "#82354B"
BG = "#0D0F14"
PANEL = "#151922"
PANEL2 = "#1C2130"
BORDER = "#2A3142"
TEXT = "#F5F7FB"
MUTED = "#8D96A8"
GREEN = "#35D07F"
RED = "#FF5B6E"

STYLE = f"""
QWidget {{ background:{BG}; color:{TEXT}; font-family: 'Inter','SF Pro Display','Segoe UI',Arial; font-size:13px; }}
QMainWindow {{ background:{BG}; }}
QFrame#card, QGroupBox {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:14px; }}
QLabel#brand {{ font-size:22px; font-weight:800; }}
QLabel#subtle {{ color:{MUTED}; }}
QLabel#section {{ font-size:12px; font-weight:700; color:#AEB6C8; letter-spacing:1px; }}
QPushButton {{ background:{PANEL2}; border:1px solid {BORDER}; border-radius:9px; padding:8px 12px; font-weight:600; }}
QPushButton:hover {{ border-color:#4D5870; background:#22293A; }}
QPushButton#primary {{ background:{ACCENT}; border-color:{ACCENT}; color:white; padding:10px 18px; font-size:14px; }}
QPushButton#danger {{ color:#FF8795; }}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox {{ background:#10141D; border:1px solid {BORDER}; border-radius:8px; padding:7px 9px; }}
QComboBox::drop-down {{ border:0; width:28px; }}
QListWidget {{ background:#10141D; border:1px solid {BORDER}; border-radius:10px; padding:5px; outline:0; }}
QListWidget::item {{ padding:8px; margin:2px 0; border-radius:7px; }}
QListWidget::item:selected {{ background:#553141; color:white; }}
QCheckBox {{ spacing:8px; }}
QProgressBar {{ background:#10141D; border:1px solid {BORDER}; border-radius:6px; height:10px; text-align:center; }}
QProgressBar::chunk {{ background:{ACCENT}; border-radius:5px; }}
QTextEdit {{ background:#090B10; border:1px solid {BORDER}; border-radius:10px; color:#B9C3D6; font-family:'SF Mono','Consolas'; font-size:11px; }}
QSlider::groove:horizontal {{ height:5px; background:#262D3C; border-radius:2px; }}
QSlider::handle:horizontal {{ width:14px; margin:-5px 0; border-radius:7px; background:{ACCENT}; }}
QScrollArea {{ border:0; background:transparent; }}
"""


def card() -> QFrame:
    f = QFrame(); f.setObjectName("card")
    return f


class DropList(QListWidget):
    filesDropped = Signal(list)
    def __init__(self, exts: set[str], max_items: int | None = None):
        super().__init__(); self.exts=exts; self.max_items=max_items
        self.setAcceptDrops(True); self.setDragDropMode(QListWidget.DropOnly)
    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls(): e.acceptProposedAction()
        else: super().dragEnterEvent(e)
    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls(): e.acceptProposedAction()
        else: super().dragMoveEvent(e)
    def dropEvent(self, e: QDropEvent):
        paths=[]
        for u in e.mimeData().urls():
            p=Path(u.toLocalFile())
            if p.is_dir():
                paths.extend(sorted(x for x in p.iterdir() if x.suffix.lower() in self.exts))
            elif p.suffix.lower() in self.exts:
                paths.append(p)
        if self.max_items is not None:
            paths=paths[:max(0,self.max_items-self.count())]
        if paths: self.filesDropped.emit(paths)
        e.acceptProposedAction()


class RenderWorker(QThread):
    progress = Signal(str, float, str)
    done = Signal(object)
    failed = Signal(str)
    def __init__(self, tracks, opt):
        super().__init__(); self.tracks=tracks; self.opt=opt; self.cancel_event=threading.Event()
    def run(self):
        try:
            result=batch_render(self.tracks,self.opt,lambda a,b,c:self.progress.emit(a,b,c),self.cancel_event)
            self.done.emit(result)
        except Exception as e:
            self.failed.emit(str(e))
    def cancel(self): self.cancel_event.set()


class PreviewWorker(QThread):
    ready=Signal(str)
    failed=Signal(str)
    def __init__(self, visual:Path, at:float, track:Path|None, opt:RenderOptions):
        super().__init__(); self.visual=visual; self.at=at; self.track=track; self.opt=opt
    def run(self):
        try:
            with tempfile.TemporaryDirectory(prefix='haybros_preview_') as td:
                raw=Path(td)/'frame.png'
                pw,ph=preview_dimensions(self.opt)
                graph=';'.join(visual_normalise_graph(self.opt,pw,ph,30,'[0:v]','out'))
                cmd=[ffmpeg_path(),'-y',*(['-loop','1'] if self.visual.suffix.lower() in IMAGE_EXT else ['-ss',f'{max(0,self.at):.3f}']),'-i',str(self.visual),
                     '-frames:v','1','-filter_complex',graph,'-map','[out]',str(raw)]
                r=subprocess.run(cmd,capture_output=True,text=True,errors='replace',**subproc_args())
                if r.returncode or not raw.exists(): raise RuntimeError((r.stderr or 'Không đọc được preview')[-1200:])
                im=Image.open(raw).convert('RGBA')
                if self.track:
                    mini=RenderOptions(**{**self.opt.__dict__})
                    overlay=make_overlay(self.track,mini.logo,mini.display_title,mini,(pw,ph))
                    im=Image.alpha_composite(im,overlay)
                    if mini.lyrics_enabled:
                        lp=find_lyrics(self.track,mini.lyrics_dir)
                        if lp:
                            lines=parse_lyrics(lp)
                            text=current_line(lines,self.at)
                            if text:
                                draw=ImageDraw.Draw(im)
                                # Preview only; production uses ASS/portable lyric renderer.
                                from .core import selected_font
                                scale=pw/(1920 if mini.aspect_ratio=='16:9' else 1080)
                                typ=typography_params(mini,canvas=(pw,ph))
                                font=selected_font(max(18,round(typ['size']*scale)), typ['font'])
                                box=draw.multiline_textbbox((0,0),text,font=font,stroke_width=2,align='center')
                                tw=box[2]-box[0]; th=box[3]-box[1]
                                x=int(typ['x']-tw/2); y=int(typ['y']-th/2)
                                style=mini.lyrics_style or ('Royal Gold' if mini.lyrics_gold else 'Classic White')
                                fill=(255,215,0,255) if style=='Royal Gold' else ((0,245,255,255) if style=='Neon Cyan' else (255,255,255,255))
                                sw=5 if style=='Bold Outline' else (1 if style=='Minimal' else 3)
                                if mini.typography_preset!='original':
                                    from .typography import transform_text
                                    look=typ['look']; text=transform_text(text,look)
                                    fill=tuple(bytes.fromhex(typ['primary']))+(255,)
                                    sw=max(1,round(look.border*scale)); font=selected_font(max(18,round(typ['size']*scale)),typ['font'])
                                    box=draw.multiline_textbbox((0,0),text,font=font,stroke_width=sw,align='center')
                                    tw=box[2]-box[0];th=box[3]-box[1]
                                    x=int(typ['x']-tw/2);y=int(typ['y']-th/2)
                                draw.multiline_text((x,y),text,font=font,fill=fill,stroke_width=sw,stroke_fill=(0,0,0,230),align='center')
                out=Path(tempfile.gettempdir())/'haybros_preview_current.png'
                im.convert('RGB').save(out,quality=92)
                self.ready.emit(str(out))
        except Exception as e: self.failed.emit(str(e))



class LyricsEditorDialog(QDialog):
    """Built-in editor for the selected track's LRC/SRT sidecars."""
    def __init__(self, track: Path, lyrics_dir: Path | None, parent=None):
        super().__init__(parent)
        self.track=Path(track); self.lyrics_dir=Path(lyrics_dir) if lyrics_dir else self.track.parent
        self.setWindowTitle(f'Sửa Lyrics · {self.track.stem}')
        self.resize(820,620)
        layout=QVBoxLayout(self)
        info=QLabel('Chỉnh trực tiếp file timeline. Xóa câu AI nhận sai rồi bấm Lưu. Video render sẽ đọc file này.')
        info.setWordWrap(True); info.setObjectName('subtle'); layout.addWidget(info)
        self.tabs=QTabWidget(); self.editors={}
        for ext,label in [('.lrc','LRC · karaoke/timeline'),('.srt','SRT · subtitle')]:
            preferred=self.lyrics_dir/(self.track.stem+ext)
            fallback=self.track.parent/(self.track.stem+ext)
            path=preferred if preferred.exists() or not fallback.exists() else fallback
            page=QWidget(); pl=QVBoxLayout(page); pl.setContentsMargins(8,8,8,8)
            path_label=QLabel(str(path)); path_label.setObjectName('subtle'); path_label.setTextInteractionFlags(Qt.TextSelectableByMouse); pl.addWidget(path_label)
            edit=QTextEdit(); edit.setAcceptRichText(False)
            if path.exists():
                try: edit.setPlainText(path.read_text(encoding='utf-8-sig'))
                except Exception as exc: edit.setPlainText(f'# Không đọc được file: {exc}')
            else:
                edit.setPlaceholderText(f'Chưa có {ext.upper()} cho bài này. AI Lyrics có thể tạo file trước, hoặc dán nội dung có timeline vào đây.')
            pl.addWidget(edit,1); self.tabs.addTab(page,label); self.editors[ext]=(path,edit)
        layout.addWidget(self.tabs,1)
        row=QHBoxLayout(); open_btn=QPushButton('Mở thư mục Lyrics'); open_btn.clicked.connect(self.open_folder); row.addWidget(open_btn); row.addStretch()
        buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Close); buttons.button(QDialogButtonBox.Save).setText('Lưu thay đổi'); buttons.button(QDialogButtonBox.Close).setText('Đóng'); buttons.button(QDialogButtonBox.Save).clicked.connect(self.save_all); buttons.rejected.connect(self.reject); row.addWidget(buttons); layout.addLayout(row)

    def open_folder(self):
        self.lyrics_dir.mkdir(parents=True,exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.lyrics_dir)))

    def save_all(self):
        saved=[]
        for ext,(path,edit) in self.editors.items():
            content=edit.toPlainText().strip()
            if not content:
                continue
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(content+'\n',encoding='utf-8')
            saved.append(path.name)
        if not saved:
            QMessageBox.information(self,'Lyrics','Không có nội dung để lưu.')
            return
        QMessageBox.information(self,'Lyrics','Đã lưu: '+', '.join(saved))


class AiInstallWorker(QThread):
    progress=Signal(str)
    done=Signal(str)
    failed=Signal(str)
    def run(self):
        try:
            req=Path(__file__).resolve().parent.parent/'requirements-ai.txt'
            cmd=[sys.executable,'-m','pip','install','--disable-pip-version-check','--upgrade','-r',str(req)]
            self.progress.emit('Đang cài / sửa faster-whisper…')
            r=subprocess.run(cmd,capture_output=True,text=True,errors='replace',**subproc_args())
            if r.returncode:
                raise RuntimeError((r.stderr or r.stdout or 'pip install failed')[-2500:])
            ok,msg=ai_runtime_status()
            if not ok: raise RuntimeError(msg)
            self.done.emit(msg)
        except Exception as e:
            self.failed.emit(str(e))


class AiLyricsWorker(QThread):
    progress=Signal(str)
    fileDone=Signal(str,str)
    done=Signal(object)
    failed=Signal(str)
    def __init__(self,tracks,outdir,model,language,task,formats,profile='music',original_path=None,use_sidecar=True,filter_promos=True):
        super().__init__(); self.tracks=list(tracks); self.outdir=Path(outdir) if outdir else None
        self.model=model; self.language=language; self.task=task; self.formats=tuple(formats)
        self.profile=profile; self.original_path=Path(original_path) if original_path else None; self.use_sidecar=use_sidecar; self.filter_promos=filter_promos
    def _original_for(self,track):
        candidates=[]
        if self.use_sidecar:
            if self.outdir: candidates.append(self.outdir/(track.stem+'.txt'))
            candidates.append(track.parent/(track.stem+'.txt'))
        if self.original_path and len(self.tracks)==1: candidates.insert(0,self.original_path)
        for c in candidates:
            if c and c.is_file():
                return c.read_text(encoding='utf-8-sig'), c
        return None, None
    def run(self):
        try:
            results=[]
            for n,track in enumerate(self.tracks,1):
                base=(self.outdir or track.parent)/track.stem
                original,source=self._original_for(track)
                self.progress.emit(f'AI Lyrics {n}/{len(self.tracks)} · {track.name}')
                if source:
                    self.progress.emit(f'{track.name} · dùng lời gốc: {source.name} · AI chỉ căn timeline')
                outputs,count,confidence,detected=transcript_to_files(
                    track,base,model_size=self.model,language=self.language,task=self.task,
                    formats=self.formats,original=original,profile=self.profile,filter_promos=self.filter_promos,
                    progress=lambda m:self.progress.emit(f'{track.name} · {m}'))
                results.append((str(track),[str(x) for x in outputs],count,detected,confidence,str(source) if source else None))
                self.fileDone.emit(track.name,' · '.join(str(x) for x in outputs))
            self.done.emit(results)
        except Exception as e:
            self.failed.emit(str(e))


class CreativeStoryboardDialog(QDialog):
    """Explicit per-line, offline storyboard approval; never edits the source LRC/SRT."""
    def __init__(self, track: Path, lyrics_file: Path, lines: list, variation: bool, parent=None):
        super().__init__(parent)
        self.lines=lines
        self.plan_path=lyrics_file.with_name(track.stem + '.hay-scenes.json')
        self.plan=(read_scene_plan(self.plan_path,lines,require_approval=False) if self.plan_path.exists()
                   else generate_scene_plan(lines,variation=variation))
        self.setWindowTitle('HAY Creative Storyboard · ' + track.stem)
        self.resize(1040,630)
        root=QVBoxLayout(self)
        hint=QLabel('Mỗi dòng lyrics = 1 cảnh. Chỉnh kiểu cảnh / biểu tượng, đánh dấu Duyệt, rồi Lưu. '
                    'Storyboard đã lưu yêu cầu duyệt đủ các cảnh mới render. '
                    'Nếu chưa lưu storyboard, Creative chạy tự chọn bố cục local.')
        hint.setWordWrap(True); hint.setObjectName('subtle'); root.addWidget(hint)
        self.grid=QTableWidget(len(lines),5)
        self.grid.setHorizontalHeaderLabels(['Thời gian','Lời hát','Bố cục scene','Vector biểu tượng','Duyệt'])
        self.grid.verticalHeader().setVisible(False)
        header=self.grid.horizontalHeader()
        header.setSectionResizeMode(0,QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1,QHeaderView.Stretch)
        header.setSectionResizeMode(2,QHeaderView.Stretch)
        header.setSectionResizeMode(3,QHeaderView.Stretch)
        header.setSectionResizeMode(4,QHeaderView.ResizeToContents)
        for i,(line,scene) in enumerate(zip(lines,self.plan['scenes'])):
            at=QTableWidgetItem(f'{line.start:.2f}–{line.end:.2f}s');at.setFlags(at.flags() & ~Qt.ItemIsEditable)
            self.grid.setItem(i,0,at)
            txt=QTableWidgetItem(line.text.replace('\\N',' '));txt.setFlags(txt.flags() & ~Qt.ItemIsEditable)
            self.grid.setItem(i,1,txt)
            design=QComboBox()
            for key,label in SCENE_DESIGNS.items():design.addItem(label,key)
            design.setCurrentIndex(max(0,design.findData(scene['design'])))
            self.grid.setCellWidget(i,2,design)
            symbol=QComboBox()
            for key,label in SYMBOLS.items():symbol.addItem(label,key)
            symbol.setCurrentIndex(max(0,symbol.findData(scene['symbol'])))
            self.grid.setCellWidget(i,3,symbol)
            done=QTableWidgetItem('Đã duyệt' if scene['approved'] else 'Cần duyệt')
            done.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            done.setCheckState(Qt.Checked if scene['approved'] else Qt.Unchecked)
            self.grid.setItem(i,4,done)
            self.grid.setRowHeight(i,40)
        root.addWidget(self.grid,1)
        row=QHBoxLayout()
        approve=QPushButton('✓ Duyệt tất cả');approve.clicked.connect(self.approve_all);row.addWidget(approve)
        regen=QPushButton('Lập lại bố cục tự động');regen.clicked.connect(self.regenerate);row.addWidget(regen)
        row.addStretch()
        cancel=QPushButton('Đóng');cancel.clicked.connect(self.reject);row.addWidget(cancel)
        save=QPushButton('Lưu storyboard');save.setObjectName('primary');save.clicked.connect(self.save);row.addWidget(save)
        root.addLayout(row)
        self.note=QLabel('Lưu tại: '+str(self.plan_path));self.note.setObjectName('subtle');self.note.setWordWrap(True);root.addWidget(self.note)

    def approve_all(self):
        for i in range(self.grid.rowCount()):
            self.grid.item(i,4).setCheckState(Qt.Checked)

    def regenerate(self):
        fresh=generate_scene_plan(self.lines,variation=True)
        for i,scene in enumerate(fresh['scenes']):
            self.grid.cellWidget(i,2).setCurrentIndex(self.grid.cellWidget(i,2).findData(scene['design']))
            self.grid.cellWidget(i,3).setCurrentIndex(self.grid.cellWidget(i,3).findData(scene['symbol']))
            self.grid.item(i,4).setCheckState(Qt.Unchecked)

    def save(self):
        for i,scene in enumerate(self.plan['scenes']):
            scene['design']=self.grid.cellWidget(i,2).currentData()
            scene['symbol']=self.grid.cellWidget(i,3).currentData()
            scene['approved']=self.grid.item(i,4).checkState()==Qt.Checked
        try:
            save_scene_plan(self.plan_path,self.plan,self.lines)
        except Exception as exc:
            QMessageBox.warning(self,'Storyboard lỗi',str(exc));return
        QMessageBox.information(self,'HAY Creative Storyboard',
          f'Đã lưu {len(self.lines)} cảnh.\n\nNếu còn cảnh chưa duyệt, render sẽ yêu cầu duyệt tiếp.\n\n{self.plan_path}')
        self.accept()




class VisualDesignerWorker(QThread):
    """Offline image preparation and animated background creation, never runs in UI thread."""
    progress = Signal(str)
    done = Signal(str, str)
    failed = Signal(str)

    def __init__(self, plan, work_folder, model_dir=None, gguf_model=None):
        super().__init__()
        self.plan=plan;self.work_folder=Path(work_folder)
        self.model_dir=Path(model_dir) if model_dir else None
        self.gguf_model=Path(gguf_model) if gguf_model else None

    def run(self):
        try:
            if not self.plan['scenes']: raise ValueError('Không có scene nào.')
            if self.gguf_model:
                self.progress.emit('Local GGUF đang đề xuất hình ảnh từ lyrics...')
                from .visual_designer import _ai_concepts_gguf
                concepts=_ai_concepts_gguf([x['lyrics'] for x in self.plan['scenes']],self.gguf_model)
                for scene,concept in zip(self.plan['scenes'],concepts):
                    scene['concept']=concept
                    scene['source']='local-gguf'
                self.plan['concept_engine']='local-gguf'
            self.progress.emit('Đang tạo các layer hình ảnh trên máy...')
            manifest=export_scene_assets(self.plan,self.work_folder,diffusers_model=self.model_dir,
                                         progress=lambda m:self.progress.emit(m))
            target=self.work_folder/'HAY_VisualDesigner_Reel.mp4'
            self.progress.emit('Đang dựng chuyển động các layer và ghép cảnh...')
            render_reel(manifest,self.work_folder,target,fps=24,progress=lambda m:self.progress.emit(m))
            self.done.emit(str(target),str(self.work_folder/'visual_manifest.json'))
        except Exception as exc:
            self.failed.emit(str(exc))


class VisualDesignerDialog(QDialog):
    """Image design desk inside HAY Auto Editor, not a separate app or cloud API."""
    def __init__(self,track,lyric_file,lines,duration,aspect,output_folder,parent=None):
        super().__init__(parent)
        self.track=Path(track);self.lines=lines;self.duration=duration
        self.aspect=aspect;self.output_folder=Path(output_folder)
        self.result_reel=None;self.worker=None
        self.setWindowTitle('HAY AI Visual Designer · Local · '+self.track.stem)
        self.resize(1100,750)
        layout=QVBoxLayout(self)
        title=QLabel('VISUAL DESIGNER · LYRICS → ARTWORK → MOTION-READY LAYERS')
        title.setObjectName('section');layout.addWidget(title)
        desc=QLabel('Thiết kế ảnh dựa trên lời hát. Vector procedural chạy ngay khi offline; AI sinh ảnh thực sự chỉ chạy khi mày chỉ định thư mục model Diffusers có sẵn. Không gọi API cloud. Lyrics luôn do engine cũ vẽ trên video, không nhúng vào ảnh.')
        desc.setWordWrap(True);desc.setObjectName('subtle');layout.addWidget(desc)
        line=QHBoxLayout();line.addWidget(QLabel('Art Bible'))
        self.style=QComboBox()
        for key,label in VISUAL_STYLES.items():self.style.addItem(label,key)
        self.style.currentIndexChanged.connect(self.update_plan)
        line.addWidget(self.style,1)
        line.addWidget(QLabel('Dòng lyrics / cảnh'))
        self.group_size=QSpinBox();self.group_size.setRange(1,6);self.group_size.setValue(2)
        self.group_size.valueChanged.connect(self.update_plan);line.addWidget(self.group_size)
        line.addWidget(QLabel('Tỷ lệ '+aspect));layout.addLayout(line)
        grid=QHBoxLayout()
        left=QVBoxLayout();grid.addLayout(left,3)
        self.table=QTableWidget();self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(['Thời gian','Lyrics','Ý tưởng hình ảnh','Bố cục','Duyệt'])
        self.table.verticalHeader().setVisible(False)
        h=self.table.horizontalHeader()
        h.setSectionResizeMode(0,QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1,QHeaderView.Stretch)
        h.setSectionResizeMode(2,QHeaderView.Stretch)
        h.setSectionResizeMode(3,QHeaderView.ResizeToContents)
        h.setSectionResizeMode(4,QHeaderView.ResizeToContents)
        self.table.itemSelectionChanged.connect(self.preview_scene)
        left.addWidget(self.table)
        note=QLabel('Mỗi cảnh lưu background.png, object.png, accent.png và manifest.json. Có thể thay từng layer trong thư mục dự án. Các lựa chọn concept ở đây là bộ quy tắc; muốn AI tạo hình ảnh thật, cần model đã cài offline.')
        note.setObjectName('subtle');note.setWordWrap(True);left.addWidget(note)
        side=QVBoxLayout();grid.addLayout(side,2)
        self.preview=QLabel('Chọn một cảnh để xem hình sau khi thiết kế')
        self.preview.setAlignment(Qt.AlignCenter);self.preview.setMinimumSize(300,240)
        self.preview.setStyleSheet('background:#080A0D;border:1px solid #303645;border-radius:12px;')
        self.preview.setWordWrap(True);side.addWidget(self.preview)
        side.addWidget(QLabel('Local AI · tùy chọn, không cần tài khoản'))
        self.gguf_edit=QLineEdit();self.gguf_edit.setPlaceholderText('GGUF local · AI suy luận ý tưởng (tùy chọn)')
        side.addWidget(self.gguf_edit)
        b=QPushButton('Chọn model GGUF đã tải');b.clicked.connect(self.pick_gguf);side.addWidget(b)
        self.diff_edit=QLineEdit();self.diff_edit.setPlaceholderText('Thư mục model Diffusers local (tùy chọn)')
        side.addWidget(self.diff_edit)
        b=QPushButton('Chọn model tạo ảnh đã tải');b.clicked.connect(self.pick_diff);side.addWidget(b)
        self.instruction=QLabel('Không có model: tạo hình vector có thể tách lớp.\nCó GGUF: model đề xuất concept dựa trên lyrics.\nCó Diffusers: model sinh nền hình ảnh từ prompt, từng scene.')
        self.instruction.setObjectName('subtle');self.instruction.setWordWrap(True);side.addWidget(self.instruction)
        side.addStretch();layout.addLayout(grid,1)
        self.progress=QLabel('Sẵn sàng. Hãy duyệt ý tưởng và bấm Tạo artwork.');self.progress.setWordWrap(True)
        layout.addWidget(self.progress)
        actions=QHBoxLayout()
        self.generate_button=QPushButton('Thiết kế artwork + dựng visual reel (offline)')
        self.generate_button.setObjectName('primary');self.generate_button.clicked.connect(self.start_generate)
        actions.addWidget(self.generate_button,1)
        self.open_button=QPushButton('Mở folder asset');self.open_button.clicked.connect(self.open_folder)
        actions.addWidget(self.open_button)
        self.use_button=QPushButton('Dùng visual trong Editor');self.use_button.setEnabled(False)
        self.use_button.clicked.connect(self.use_video);actions.addWidget(self.use_button)
        close=QPushButton('Đóng');close.clicked.connect(self.reject);actions.addWidget(close)
        layout.addLayout(actions)
        self.update_plan()

    def update_plan(self,*_):
        self.active_folder=None
        self.plan=visual_build_plan(self.lines,self.duration,aspect=self.aspect,
                                    style=self.style.currentData(),group_size=self.group_size.value())
        self.table.setRowCount(len(self.plan['scenes']))
        for i,scene in enumerate(self.plan['scenes']):
            time=QTableWidgetItem(f"{scene['start']:.2f}–{scene['end']:.2f}s")
            time.setFlags(time.flags() & ~Qt.ItemIsEditable);self.table.setItem(i,0,time)
            text=QTableWidgetItem(scene['lyrics']);text.setFlags(text.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(i,1,text)
            concept=QComboBox()
            for key,label in VISUAL_CONCEPTS.items():concept.addItem(label,key)
            concept.setCurrentIndex(max(0,concept.findData(scene['concept'])))
            self.table.setCellWidget(i,2,concept)
            comp=QComboBox()
            for key in VISUAL_LAYOUTS:comp.addItem(key.title(),key)
            comp.setCurrentIndex(max(0,comp.findData(scene['composition'])))
            self.table.setCellWidget(i,3,comp)
            approved=QTableWidgetItem('Duyệt' if scene['approved'] else 'Chưa duyệt')
            approved.setFlags(Qt.ItemIsUserCheckable|Qt.ItemIsEnabled|Qt.ItemIsSelectable)
            approved.setCheckState(Qt.Unchecked);self.table.setItem(i,4,approved)
            self.table.setRowHeight(i,39)
        if self.plan['scenes']:self.table.selectRow(0)
        self.result_reel=None;self.use_button.setEnabled(False)
        self.preview.clear()
        self.preview.setText('Thiết kế artwork để xem trước từng cảnh')

    def pick_gguf(self):
        f=QFileDialog.getOpenFileName(self,'GGUF offline','','GGUF (*.gguf)')[0]
        if f:self.gguf_edit.setText(f)

    def pick_diff(self):
        f=QFileDialog.getExistingDirectory(self,'Model Diffusers offline')
        if f:self.diff_edit.setText(f)

    def collect_plan(self):
        import copy
        plan=copy.deepcopy(self.plan)
        for i,scene in enumerate(plan['scenes']):
            scene['concept']=self.table.cellWidget(i,2).currentData()
            scene['composition']=self.table.cellWidget(i,3).currentData()
            scene['approved']=self.table.item(i,4).checkState()==Qt.Checked
        return plan

    def start_generate(self):
        if self.worker and self.worker.isRunning():return
        gguf=self.gguf_edit.text().strip(); diff=self.diff_edit.text().strip()
        plan=self.collect_plan()
        folder=self.output_folder/self.track.stem/(f"{self.aspect.replace(':','x')}_{plan['style']}")
        self.active_folder=folder
        self.worker=VisualDesignerWorker(plan,folder,model_dir=diff or None,gguf_model=gguf or None)
        self.worker.progress.connect(self.progress.setText)
        self.worker.done.connect(self.on_done)
        self.worker.failed.connect(self.on_failed)
        self.generate_button.setEnabled(False);self.use_button.setEnabled(False)
        self.progress.setText('Đang thiết kế hình ảnh...')
        self.worker.start()

    def on_done(self,reel,manifest):
        self.result_reel=Path(reel);self.generate_button.setEnabled(True)
        self.use_button.setEnabled(True)
        self.progress.setText('Đã xuất visual reel. Có thể kiểm tra từng scene rồi đưa vào HAY Editor. '+reel)
        self.preview_scene()

    def on_failed(self,message):
        self.generate_button.setEnabled(True)
        self.progress.setText('Tạo ảnh/video lỗi: '+message)
        QMessageBox.warning(self,'Visual Designer',message)

    def preview_scene(self):
        if not getattr(self,'active_folder',None):return
        row=self.table.currentRow()
        if row<0:return
        path=self.active_folder/f'scene-{row+1:03d}'/'composite.jpg'
        if path.is_file():
            pix=QPixmap(str(path))
            self.preview.setPixmap(pix.scaled(self.preview.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))

    def open_folder(self):
        folder=getattr(self,'active_folder',None)
        if folder and folder.exists():QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def use_video(self):
        if self.result_reel and self.result_reel.exists():self.accept()

    def reject(self):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self,'Đang dựng cảnh',
                'Hệ thống đang dựng hình trên máy. Cần hoàn thành bước hiện tại trước khi đóng cửa sổ.')
            return
        super().reject()

    def closeEvent(self,e):
        if self.worker and self.worker.isRunning():
            e.ignore()
            QMessageBox.information(self,'Đang dựng cảnh','Không thể đóng khi đang render asset. Hãy để bước hiện tại hoàn thành.')
            return
        super().closeEvent(e)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle(f"{APP_NAME} · Complete Editor"); self.resize(1450,900); self.setMinimumSize(0,0)
        self.tracks=[]; self.visuals=[]; self.title_overrides={}; self.preview_worker=None; self.render_worker=None
        self.ai_worker=None; self.ai_install_worker=None; self.pending_render_after_ai=False; self.pending_designer_after_ai=False; self.pending_kinetic_after_ai=False
        self._build()
        QTimer.singleShot(350,self.system_check)

    def _build(self):
        root=QWidget(); self.setCentralWidget(root)
        outer=QVBoxLayout(root); outer.setContentsMargins(18,14,18,16); outer.setSpacing(12)
        top=QHBoxLayout()
        brand=QLabel('HAY Editor  /  Full Studio'); brand.setObjectName('brand'); top.addWidget(brand)
        badge=QLabel('ĐẦY ĐỦ TÍNH NĂNG  ·  LOCAL'); badge.setStyleSheet('background:#F1E4E1;color:#7B3C4F;border:1px solid #E2CBC8;border-radius:10px;padding:5px 9px;font-weight:700;'); top.addWidget(badge)
        top.addStretch(); self.sys_badge=QLabel('Đang kiểm tra hệ thống…'); self.sys_badge.setObjectName('subtle'); top.addWidget(self.sys_badge)
        btn=QPushButton('Kiểm tra hệ thống'); btn.clicked.connect(self.system_check); top.addWidget(btn)
        outer.addLayout(top)

        body=QHBoxLayout(); body.setSpacing(12); outer.addLayout(body,1)
        left=self._media_panel(); left.setFixedWidth(308); body.addWidget(left)
        center=self._preview_panel(); body.addWidget(center,1)
        right=self._settings_panel(); right.setFixedWidth(322); body.addWidget(right)
        outer.addWidget(self._render_bar())

    def _media_panel(self):
        c=card(); l=QVBoxLayout(c); l.setContentsMargins(14,14,14,14); l.setSpacing(8)
        h=QLabel('MEDIA'); h.setObjectName('section'); l.addWidget(h)
        l.addWidget(self._small('AUDIO / MUSIC'))
        self.audio_list=DropList(AUDIO_EXT); self.audio_list.setMinimumHeight(120); self.audio_list.filesDropped.connect(self.add_tracks); self.audio_list.itemSelectionChanged.connect(self.on_track_changed); l.addWidget(self.audio_list)
        row=QHBoxLayout(); b=QPushButton('+ Audio'); b.clicked.connect(self.pick_tracks); row.addWidget(b); b=QPushButton('+ Folder'); b.clicked.connect(self.pick_audio_folder); row.addWidget(b); b=QPushButton('Xóa'); b.clicked.connect(self.remove_tracks); row.addWidget(b); l.addLayout(row)
        self.audio_count=self._muted('Kéo thả MP3 / WAV / FLAC vào đây'); l.addWidget(self.audio_count)

        l.addSpacing(8); l.addWidget(self._small('VISUALS · TỐI ĐA 6'))
        self.visual_list=DropList(VISUAL_EXT,MAX_VISUALS); self.visual_list.setMinimumHeight(150); self.visual_list.filesDropped.connect(self.add_visuals); self.visual_list.itemSelectionChanged.connect(self.schedule_preview); l.addWidget(self.visual_list)
        row=QHBoxLayout(); b=QPushButton('+ Ảnh / Video'); b.clicked.connect(self.pick_visuals); row.addWidget(b); b=QPushButton('+ Folder'); b.clicked.connect(self.pick_visual_folder); row.addWidget(b); b=QPushButton('Xóa'); b.clicked.connect(self.remove_visuals); row.addWidget(b); l.addLayout(row)
        row=QHBoxLayout(); up=QPushButton('↑'); up.clicked.connect(lambda:self.move_visual(-1)); row.addWidget(up); dn=QPushButton('↓'); dn.clicked.connect(lambda:self.move_visual(1)); row.addWidget(dn); self.visual_count=self._muted('0 / 6 visual'); row.addWidget(self.visual_count,1,Qt.AlignRight); l.addLayout(row)

        l.addSpacing(8); l.addWidget(self._small('BRANDING & LYRICS'))
        self.title_edit=QLineEdit(); self.title_edit.setPlaceholderText('Tiêu đề tùy chọn · không lấy tên audio'); self.title_edit.textEdited.connect(self.save_current_title)
        row=QHBoxLayout(); row.addWidget(self.title_edit,1); b=QPushButton('Xóa tiêu đề'); b.clicked.connect(self.reset_title_from_file); row.addWidget(b); l.addLayout(row)
        self.logo_edit=QLineEdit(); self.logo_edit.setPlaceholderText('Logo PNG (optional)'); l.addWidget(self._browse_row(self.logo_edit,'Logo PNG',self.pick_logo))
        self.lyric_edit=QLineEdit(str(Path.home()/'Videos'/'HAYBros'/'Lyrics')); self.lyric_edit.setPlaceholderText('Thư mục lưu / đọc .lrc / .srt'); self.lyric_edit.editingFinished.connect(self.on_track_changed); l.addWidget(self._browse_row(self.lyric_edit,'Lyrics Folder',self.pick_lyrics_folder))
        row=QHBoxLayout(); self.original_lyrics_edit=QLineEdit(); self.original_lyrics_edit.setPlaceholderText('Lời gốc .txt (optional · 1 bài)'); row.addWidget(self.original_lyrics_edit,1); b=QPushButton('TXT'); b.clicked.connect(self.pick_original_lyrics); row.addWidget(b); l.addLayout(row)
        row=QHBoxLayout(); b=QPushButton('Mở thư mục Lyrics'); b.clicked.connect(self.open_lyrics_folder); row.addWidget(b); b=QPushButton('Sửa LRC / SRT'); b.clicked.connect(self.edit_current_lyrics); row.addWidget(b); l.addLayout(row)
        self.current_lyrics_label=self._muted('Lyrics bài đang chọn: chưa có file'); self.current_lyrics_label.setWordWrap(True); l.addWidget(self.current_lyrics_label)
        self.out_edit=QLineEdit(str(Path.home()/'Videos'/'HAYBros')); l.addWidget(self._browse_row(self.out_edit,'Output',self.pick_output))
        l.addStretch(); return c

    def _preview_panel(self):
        c=card(); l=QVBoxLayout(c); l.setContentsMargins(14,14,14,14); l.setSpacing(10)
        row=QHBoxLayout(); title=QLabel('PREVIEW'); title.setObjectName('section'); row.addWidget(title); row.addStretch(); self.preview_info=self._muted('9:16 · 1080×1920 · static preview'); row.addWidget(self.preview_info); l.addLayout(row)
        self.preview=QLabel('Thả ảnh / video visual để xem trước'); self.preview.setAlignment(Qt.AlignCenter); self.preview.setMinimumSize(300,420); self.preview.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding); self.preview.setStyleSheet('background:#161419;border:1px solid #453C3E;border-radius:12px;color:#B6A7A4;font-size:15px;'); l.addWidget(self.preview,1)
        row=QHBoxLayout(); self.seek=QSlider(Qt.Horizontal); self.seek.setRange(0,1000); self.seek.valueChanged.connect(self.schedule_preview); row.addWidget(self.seek,1); self.time_label=QLabel('0.0s'); self.time_label.setObjectName('subtle'); row.addWidget(self.time_label); l.addLayout(row)
        row=QHBoxLayout(); b=QPushButton('↻ Refresh frame'); b.clicked.connect(self.schedule_preview); row.addWidget(b); row.addStretch(); self.track_hint=self._muted('Preview lyrics theo bài đang chọn · không có tên audio'); row.addWidget(self.track_hint); l.addLayout(row)
        return c

    def _settings_panel(self):
        c=card(); main=QVBoxLayout(c); main.setContentsMargins(0,0,0,0)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); main.addWidget(scroll)
        w=QWidget(); l=QVBoxLayout(w); l.setContentsMargins(14,14,14,14); l.setSpacing(10); scroll.setWidget(w)
        h=QLabel('EXPORT & EFFECTS'); h.setObjectName('section'); l.addWidget(h)
        grid=QGridLayout(); grid.setHorizontalSpacing(8); grid.setVerticalSpacing(8)
        grid.addWidget(QLabel('Format'),0,0); self.aspect=QComboBox(); self.aspect.addItems(['9:16','16:9']); self.aspect.setCurrentText('9:16'); grid.addWidget(self.aspect,0,1)
        grid.addWidget(QLabel('Resolution'),1,0); self.resolution=QComboBox(); self.resolution.addItems(['1080p','2K','4K']); grid.addWidget(self.resolution,1,1)
        grid.addWidget(QLabel('FPS'),2,0); self.fps=QComboBox(); self.fps.addItems(['60','30']); grid.addWidget(self.fps,2,1)
        grid.addWidget(QLabel('Quality'),3,0); self.quality=QComboBox(); self.quality.addItems(['balanced','high','fast']); grid.addWidget(self.quality,3,1)
        l.addLayout(grid)
        row=QHBoxLayout(); row.addWidget(QLabel('Visual framing')); self.visual_fit=QComboBox()
        self.visual_fit.addItem('Fill frame · crop center','fill')
        self.visual_fit.addItem('Fit full · blurred background','fit_blur')
        row.addWidget(self.visual_fit,1); l.addLayout(row)
        self.format_hint=self._muted('Shorts / TikTok / Reels · 1080×1920'); self.format_hint.setWordWrap(True); l.addWidget(self.format_hint)
        self.crossfade=QCheckBox('Crossfade giữa visual + cuối → đầu'); self.crossfade.setChecked(True); l.addWidget(self.crossfade)
        row=QHBoxLayout(); row.addWidget(QLabel('Crossfade')); self.crossfade_sec=QDoubleSpinBox(); self.crossfade_sec.setRange(.1,3); self.crossfade_sec.setSingleStep(.1); self.crossfade_sec.setValue(.8); self.crossfade_sec.setSuffix(' s'); row.addWidget(self.crossfade_sec); l.addLayout(row)
        self.seam=QCheckBox('Sửa điểm nối loop từng visual'); self.seam.setChecked(True); l.addWidget(self.seam)
        self.title_on=QCheckBox('Hiện tiêu đề tự nhập (mặc định ẩn, không lấy tên file audio)'); self.title_on.setChecked(False); l.addWidget(self.title_on)

        l.addSpacing(8); l.addWidget(self._small('AUDIO VISUALIZER'))
        self.spectrum=QCheckBox('Bật sóng nhạc'); self.spectrum.setChecked(True); l.addWidget(self.spectrum)
        row=QHBoxLayout(); row.addWidget(QLabel('Kiểu')); self.spectrum_style=QComboBox()
        self.spectrum_style.addItem('Spectrum Bars','bars'); self.spectrum_style.addItem('Spectrum Line','freq_line'); self.spectrum_style.addItem('Wave Line','wave_line'); self.spectrum_style.addItem('Wave Center','wave_fill'); row.addWidget(self.spectrum_style,1); l.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel('Màu')); self.spectrum_color=QComboBox()
        for label,data in [('White','white'),('Gold','gold'),('Cyan','cyan'),('Purple','purple'),('Green','green')]: self.spectrum_color.addItem(label,data)
        row.addWidget(self.spectrum_color,1); self.spectrum_width=QSpinBox(); self.spectrum_width.setRange(15,85); self.spectrum_width.setValue(47); self.spectrum_width.setSuffix(' %'); row.addWidget(self.spectrum_width); l.addLayout(row)
        note=self._muted('Visualizer là layer riêng: có thể tắt hoàn toàn hoặc đổi Bars / Line / Wave.'); note.setWordWrap(True); l.addWidget(note)

        l.addSpacing(8); l.addWidget(self._small('LYRICS · FONT & STYLE'))
        self.lyrics_on=QCheckBox('Bật lyrics đồng bộ'); l.addWidget(self.lyrics_on)
        row=QHBoxLayout(); row.addWidget(QLabel('Style')); self.lyric_style=QComboBox(); self.lyric_style.addItems(['Classic White','Minimal','Bold Outline','Royal Gold','Neon Cyan','Subtitle Box']); row.addWidget(self.lyric_style,1); l.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel('Font')); self.lyric_font=QFontComboBox(); self.lyric_font.setCurrentFont(self.lyric_font.currentFont()); row.addWidget(self.lyric_font,1); l.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel('Size')); self.lyric_size=QSpinBox(); self.lyric_size.setRange(24,120); self.lyric_size.setValue(56); row.addWidget(self.lyric_size); l.addLayout(row)
        l.addSpacing(6); l.addWidget(self._small('TYPOGRAPHY LIBRARY · MẪU CHỮ LOCAL'))
        row=QHBoxLayout(); row.addWidget(QLabel('Text preset')); self.typography_preset=QComboBox()
        for label,key in PRESET_LABELS: self.typography_preset.addItem(label,key)
        self.typography_preset.setCurrentIndex(0); row.addWidget(self.typography_preset,1); l.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel('Vị trí chữ')); self.typography_placement=QComboBox()
        for label,key in PLACEMENTS: self.typography_placement.addItem(label,key)
        row.addWidget(self.typography_placement,1); l.addLayout(row)
        self.typography_custom_font=QCheckBox('Dùng font tự chọn phía trên (thay vì font preset)'); l.addWidget(self.typography_custom_font)
        row=QHBoxLayout(); row.addWidget(QLabel('Màu chữ')); self.typography_color=QLineEdit(); self.typography_color.setPlaceholderText('#FFFFFF · bỏ trống dùng mẫu'); row.addWidget(self.typography_color,1); l.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel('Màu nhấn')); self.typography_accent=QLineEdit(); self.typography_accent.setPlaceholderText('#FFE75A · bỏ trống dùng mẫu'); row.addWidget(self.typography_accent,1); l.addLayout(row)
        note=self._muted('14 mẫu chữ + Original: chữ đậm, highlight từng từ, serif, neon, marker, VHS, pill, typewriter... Font dùng font đã cài trên máy, không lấy từ mạng.')
        note.setWordWrap(True); l.addWidget(note)
        self.typography_sample=QLabel('EM VẪN Ở ĐÂY')
        self.typography_sample.setAlignment(Qt.AlignCenter)
        self.typography_sample.setFixedHeight(88)
        self.typography_sample.setWordWrap(True)
        self.typography_sample.setToolTip('Xem nhanh màu và font. Chuyển động thực tế xem bằng video render.')
        l.addWidget(self.typography_sample)
        self.typography_sample_note=self._muted('Xem mẫu tĩnh · motion thể hiện khi render')
        l.addWidget(self.typography_sample_note)
        l.addSpacing(7); l.addWidget(self._small('HAY LYRICS MOTION · CREATIVE + 4 PHONG CÁCH'))
        row=QHBoxLayout(); row.addWidget(QLabel('Motion Style'))
        self.motion_style=QComboBox()
        for name,key in [('Classic · 3.4 (giữ nguyên)','classic'),('Kinetic Typography','kinetic'),('Cinematic Lyrics','cinematic'),('Motion Graphics Lyrics','motion'),('TikTok / Reels','tiktok'),('Creative Kinetic · Scene Director','creative')]: self.motion_style.addItem(name,key)
        row.addWidget(self.motion_style,1); l.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel('Intensity'))
        self.motion_intensity=QSpinBox(); self.motion_intensity.setRange(0,100); self.motion_intensity.setValue(65); self.motion_intensity.setSuffix('%')
        row.addWidget(self.motion_intensity); l.addLayout(row)
        self.motion_variation=QCheckBox('Tự biến đổi preset · deterministic'); self.motion_variation.setChecked(True); l.addWidget(self.motion_variation)
        note=self._muted('Kinetic / Motion / TikTok đồng bộ từng từ theo Enhanced LRC. SRT/LRC thường chỉ ước lượng thời điểm từ. Render motion cần FFmpeg libass.')
        note.setWordWrap(True); l.addWidget(note)
        self.motion_style.currentIndexChanged.connect(self._motion_style_changed)
        row=QHBoxLayout()
        self.storyboard_btn=QPushButton('Creative Storyboard · duyệt từng cảnh')
        self.storyboard_btn.clicked.connect(self.open_creative_storyboard)
        row.addWidget(self.storyboard_btn,1); l.addLayout(row)
        label=self._muted('Creative: 6 bố cục vector / text path / split / mask, chọn tự động offline. '
                          'Nút Storyboard cho phép khóa từng cảnh. Chưa phải AI tạo hình ảnh tự do.')
        label.setWordWrap(True);l.addWidget(label)
        l.addSpacing(10);l.addWidget(self._small('CREATIVE KINETIC STUDIO · SCENE GRAPH'))
        self.kinetic_studio_btn=QPushButton('★ Creative Kinetic Studio · Scene Graph')
        self.kinetic_studio_btn.setObjectName('primary')
        self.kinetic_studio_btn.clicked.connect(self.open_kinetic_studio)
        l.addWidget(self.kinetic_studio_btn)
        note=self._muted('Chỉ cần audio + lyrics tự tạo bằng model local: chữ và vector dựng chung cảnh, preview trùng render, xuất 16:9/9:16. Không cần visual nền.')
        note.setWordWrap(True);l.addWidget(note)
        l.addSpacing(10);l.addWidget(self._small('AI VISUAL DESIGNER · LOCAL · LEGACY 3.8'))
        self.visual_designer_btn=QPushButton('🎨 AI Visual Designer · Lyrics → Artwork')
        self.visual_designer_btn.setObjectName('primary')
        self.visual_designer_btn.clicked.connect(self.open_visual_designer)
        l.addWidget(self.visual_designer_btn)
        note=self._muted('Tạo hình minh họa theo từng cảnh từ lyrics, xuất các layer PNG và video nền chuyển động để đưa vào Editor. Không cần ảnh/video đầu vào; tạo hình AI diffusion chỉ bật khi có model local.')
        note.setWordWrap(True);l.addWidget(note)

        l.addSpacing(8); l.addWidget(self._small('VISUAL PLAYLIST'))
        self.visual_mode=QComboBox(); self.visual_mode.addItem('Playlist · tất cả visual chạy vòng','playlist'); self.visual_mode.addItem('Per track · mỗi bài một visual','per_track'); l.addWidget(self.visual_mode)
        note=self._muted('Ví dụ 4 visual: 1 → 2 → 3 → 4 → 1. Crossfade được áp dụng cả đoạn 4 → 1.'); note.setWordWrap(True); l.addWidget(note)

        l.addSpacing(8); l.addWidget(self._small('AI LYRICS · LRC / SRT'))
        row=QHBoxLayout(); row.addWidget(QLabel('Model')); self.ai_model=QComboBox(); self.ai_model.addItems(['small','medium','large-v3']); self.ai_model.setCurrentText('medium'); row.addWidget(self.ai_model,1); l.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel('Language')); self.ai_language=QComboBox();
        for label,data in [('Auto detect',''),('Vietnamese','vi'),('English','en'),('Spanish','es'),('French','fr'),('German','de'),('Portuguese','pt'),('Chinese','zh'),('Japanese','ja'),('Korean','ko')]: self.ai_language.addItem(label,data)
        row.addWidget(self.ai_language,1); l.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel('Output')); self.ai_format=QComboBox(); self.ai_format.addItem('LRC + SRT','both'); self.ai_format.addItem('LRC only','lrc'); self.ai_format.addItem('SRT only','srt'); row.addWidget(self.ai_format,1); l.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel('Audio')); self.ai_profile=QComboBox(); self.ai_profile.addItem('Music / Remix · Vocal Focus','music'); self.ai_profile.addItem('Speech / Podcast','speech'); row.addWidget(self.ai_profile,1); l.addLayout(row)
        self.ai_sidecar=QCheckBox('Ưu tiên file .txt cùng tên nếu có · AI chỉ căn timeline'); self.ai_sidecar.setChecked(True); l.addWidget(self.ai_sidecar)
        hint=self._muted('Muốn chữ gần như chính xác tuyệt đối: đặt “Tên bài.txt” cạnh audio hoặc chọn TXT ở panel trái.'); hint.setWordWrap(True); l.addWidget(hint)
        self.ai_translate=QCheckBox('Whisper dịch lyrics sang English'); l.addWidget(self.ai_translate)
        self.ai_filter_promos=QCheckBox('Lọc câu quảng cáo / hallucination của AI (subscribe, thanks for watching…)'); self.ai_filter_promos.setChecked(True); l.addWidget(self.ai_filter_promos)
        self.auto_lyrics_missing=QCheckBox('Tự tạo lyrics còn thiếu trước khi render'); l.addWidget(self.auto_lyrics_missing)
        row=QHBoxLayout(); self.ai_install_btn=QPushButton('Cài / sửa AI Lyrics'); self.ai_install_btn.clicked.connect(self.install_ai); row.addWidget(self.ai_install_btn); b=QPushButton('Tạo bài đang chọn'); b.clicked.connect(lambda:self.ai_lyrics(False)); row.addWidget(b); l.addLayout(row)
        b=QPushButton('Tạo lyrics cho toàn bộ audio'); b.clicked.connect(lambda:self.ai_lyrics(True)); l.addWidget(b)
        self.ai_status=self._muted('Engine: faster-whisper · Vocal Focus · word timestamps → LRC + SRT'); self.ai_status.setWordWrap(True); l.addWidget(self.ai_status)
        l.addStretch();
        for ctrl in [self.aspect,self.resolution,self.visual_fit,self.fps,self.quality,self.crossfade,self.crossfade_sec,self.seam,self.spectrum,self.spectrum_style,self.spectrum_color,self.spectrum_width,self.title_on,self.lyrics_on,self.lyric_style,self.lyric_font,self.lyric_size,self.motion_style,self.motion_intensity,self.motion_variation,self.visual_mode,self.typography_preset,self.typography_placement,self.typography_custom_font]:
            if hasattr(ctrl,'currentIndexChanged'): ctrl.currentIndexChanged.connect(self.schedule_preview)
            if hasattr(ctrl,'toggled'): ctrl.toggled.connect(self.schedule_preview)
            if hasattr(ctrl,'valueChanged'): ctrl.valueChanged.connect(self.schedule_preview)
        self.typography_preset.currentIndexChanged.connect(self._typography_changed)
        self.typography_custom_font.toggled.connect(self._update_typography_sample)
        self.lyric_font.currentFontChanged.connect(self._update_typography_sample)
        self.typography_color.textChanged.connect(self._update_typography_sample)
        self.typography_accent.textChanged.connect(self._update_typography_sample)
        self._update_typography_sample()
        self.aspect.currentIndexChanged.connect(self.update_format_hint)
        self.resolution.currentIndexChanged.connect(self.update_format_hint)
        self.update_format_hint()
        return c

    def _render_bar(self):
        c=card(); l=QVBoxLayout(c); l.setContentsMargins(14,12,14,12); l.setSpacing(7)
        row=QHBoxLayout(); self.render_btn=QPushButton('▶  RENDER VIDEO'); self.render_btn.setObjectName('primary'); self.render_btn.clicked.connect(self.start_render); row.addWidget(self.render_btn)
        self.stop_btn=QPushButton('Dừng'); self.stop_btn.setObjectName('danger'); self.stop_btn.setEnabled(False); self.stop_btn.clicked.connect(self.stop_render); row.addWidget(self.stop_btn)
        b=QPushButton('Mở output'); b.clicked.connect(self.open_output); row.addWidget(b); row.addStretch(); self.status=self._muted('Sẵn sàng'); row.addWidget(self.status); l.addLayout(row)
        self.progress=QProgressBar(); self.progress.setRange(0,100); self.progress.setTextVisible(False); l.addWidget(self.progress)
        self.console=QTextEdit(); self.console.setReadOnly(True); self.console.setFixedHeight(84); l.addWidget(self.console)
        self.log('HAYBros render engine 3.8 · Optional Custom Title · No Audio Filename · Editable LRC/SRT · ASR Promo Filter · Visualizer · 16:9 + 9:16')
        return c

    def _small(self,t): q=QLabel(t); q.setObjectName('section'); return q
    def _muted(self,t): q=QLabel(t); q.setObjectName('subtle'); return q
    def _browse_row(self,edit,label,fn):
        w=QWidget(); r=QHBoxLayout(w); r.setContentsMargins(0,0,0,0); r.addWidget(edit,1); b=QPushButton(label); b.clicked.connect(fn); r.addWidget(b); return w
    def log(self,t): self.console.append(t)

    def add_tracks(self,paths):
        for p in paths:
            p=Path(p)
            if p.suffix.lower() in AUDIO_EXT and p not in self.tracks: self.tracks.append(p)
        self.refresh_lists()
    def add_visuals(self,paths):
        for p in paths:
            p=Path(p)
            if p.suffix.lower() in VISUAL_EXT and p not in self.visuals and len(self.visuals)<MAX_VISUALS: self.visuals.append(p)
        self.refresh_lists()
    def refresh_lists(self):
        self.audio_list.clear(); [self.audio_list.addItem(QListWidgetItem(p.name)) for p in self.tracks]
        self.visual_list.clear(); [self.visual_list.addItem(QListWidgetItem(p.name)) for p in self.visuals]
        self.audio_count.setText(f'{len(self.tracks)} audio · kéo thả được nhiều file')
        self.visual_count.setText(f'{len(self.visuals)} / {MAX_VISUALS} visual')
        if self.tracks and self.audio_list.currentRow()<0: self.audio_list.setCurrentRow(0)
        if self.visuals and self.visual_list.currentRow()<0: self.visual_list.setCurrentRow(0)
        self.on_track_changed()
    def pick_tracks(self): self.add_tracks([Path(x) for x in QFileDialog.getOpenFileNames(self,'Chọn audio','','Audio (*.mp3 *.wav *.m4a *.aac *.flac *.ogg)')[0]])
    def pick_visuals(self): self.add_visuals([Path(x) for x in QFileDialog.getOpenFileNames(self,'Chọn visual','','Ảnh / Video (*.mp4 *.mov *.mkv *.webm *.jpg *.jpeg *.png *.webp)')[0]])
    def pick_audio_folder(self):
        d=QFileDialog.getExistingDirectory(self,'Chọn thư mục audio');
        if d: self.add_tracks(sorted(x for x in Path(d).iterdir() if x.suffix.lower() in AUDIO_EXT))
    def pick_visual_folder(self):
        d=QFileDialog.getExistingDirectory(self,'Chọn thư mục visual');
        if d: self.add_visuals(sorted(x for x in Path(d).iterdir() if x.suffix.lower() in VISUAL_EXT))
    def remove_tracks(self):
        rows=sorted({i.row() for i in self.audio_list.selectedIndexes()},reverse=True)
        for i in rows:
            track=self.tracks.pop(i); self.title_overrides.pop(self._track_key(track),None)
        self.refresh_lists()
    def remove_visuals(self):
        rows=sorted({i.row() for i in self.visual_list.selectedIndexes()},reverse=True)
        for i in rows: self.visuals.pop(i)
        self.refresh_lists()
    def move_visual(self,d):
        i=self.visual_list.currentRow(); j=i+d
        if 0<=i<len(self.visuals) and 0<=j<len(self.visuals): self.visuals[i],self.visuals[j]=self.visuals[j],self.visuals[i]; self.refresh_lists(); self.visual_list.setCurrentRow(j)
    def _track_key(self,track):
        try: return str(Path(track).expanduser().resolve())
        except Exception: return str(Path(track))

    def on_track_changed(self,*_):
        track=self.selected_track()
        if hasattr(self,'title_edit'):
            self.title_edit.blockSignals(True)
            self.title_edit.setText((self.title_overrides.get(self._track_key(track)) if track else '') or '')
            self.title_edit.blockSignals(False)
        if hasattr(self,'current_lyrics_label'):
            if track:
                folder=Path(self.lyric_edit.text()).expanduser() if self.lyric_edit.text().strip() else None
                files=[]
                for root in [folder,track.parent]:
                    if root is None: continue
                    for ext in ('.lrc','.srt'):
                        p=root/(track.stem+ext)
                        if p.is_file() and p not in files: files.append(p)
                self.current_lyrics_label.setText('Lyrics bài đang chọn: '+(' · '.join(p.name for p in files) if files else 'chưa có file'))
            else:
                self.current_lyrics_label.setText('Lyrics bài đang chọn: chưa có file')
        self.schedule_preview()

    def save_current_title(self,text):
        track=self.selected_track()
        if not track: return
        key=self._track_key(track); value=(text or '').strip()
        if value: self.title_overrides[key]=value
        else: self.title_overrides.pop(key,None)
        self.schedule_preview()

    def reset_title_from_file(self):
        track=self.selected_track()
        if not track: return
        self.title_overrides.pop(self._track_key(track),None)
        self.title_edit.setText(''); self.schedule_preview()

    def edit_current_lyrics(self):
        track=self.selected_track()
        if not track:
            QMessageBox.information(self,'Lyrics','Chọn audio trước.'); return
        folder=Path(self.lyric_edit.text()).expanduser() if self.lyric_edit.text().strip() else track.parent
        dlg=LyricsEditorDialog(track,folder,self); dlg.exec(); self.on_track_changed()

    def pick_logo(self):
        f=QFileDialog.getOpenFileName(self,'Logo PNG','','PNG (*.png)')[0]
        if f: self.logo_edit.setText(f); self.schedule_preview()
    def pick_lyrics_folder(self):
        d=QFileDialog.getExistingDirectory(self,'Thư mục lyrics')
        if d: self.lyric_edit.setText(d); self.on_track_changed()
    def pick_output(self):
        d=QFileDialog.getExistingDirectory(self,'Thư mục output')
        if d: self.out_edit.setText(d)

    def selected_track(self):
        i=self.audio_list.currentRow(); return self.tracks[i] if 0<=i<len(self.tracks) else (self.tracks[0] if self.tracks else None)
    def selected_visual(self):
        i=self.visual_list.currentRow(); return self.visuals[i] if 0<=i<len(self.visuals) else (self.visuals[0] if self.visuals else None)
    def options(self):
        logo=Path(self.logo_edit.text()) if self.logo_edit.text().strip() else None
        lyr=Path(self.lyric_edit.text()) if self.lyric_edit.text().strip() else None
        out=Path(self.out_edit.text()).expanduser()
        lyric_style=self.lyric_style.currentText()
        return RenderOptions(visual=self.visuals[0] if self.visuals else Path(''), visuals=list(self.visuals), output=out,
            visual_mode=self.visual_mode.currentData(), crossfade=self.crossfade.isChecked(), crossfade_seconds=self.crossfade_sec.value(),
            resolution=self.resolution.currentText(), aspect_ratio=self.aspect.currentText(), visual_fit=self.visual_fit.currentData(),
            logo=logo, display_title=self.title_on.isChecked(), title_overrides=dict(self.title_overrides), spectrum=self.spectrum.isChecked(),
            spectrum_style=self.spectrum_style.currentData(), spectrum_color=self.spectrum_color.currentData(), spectrum_width=self.spectrum_width.value()/100.0,
            repair_seam=self.seam.isChecked(), seam_seconds=.8, quality=self.quality.currentText(), fps=int(self.fps.currentText()),
            lyrics_enabled=self.lyrics_on.isChecked(), lyrics_dir=lyr, lyrics_size=self.lyric_size.value(),
            lyrics_gold=(lyric_style=='Royal Gold'), lyrics_font=self.lyric_font.currentFont().family(), lyrics_style=lyric_style,
            motion_style=self.motion_style.currentData(), motion_intensity=self.motion_intensity.value(), motion_variation=self.motion_variation.isChecked(),
            typography_preset=self.typography_preset.currentData(), typography_placement=self.typography_placement.currentData(),
            typography_color=self.typography_color.text(), typography_accent=self.typography_accent.text(), typography_custom_font=self.typography_custom_font.isChecked())

    def _update_typography_sample(self,*_):
        from .typography import typography_params
        look=typography_params(self.options(),canvas=(540,960))
        font=QFont(look['font'])
        font.setPixelSize(max(15,min(31,round(look['size']*.46))))
        font.setBold(look['look'].bold)
        font.setItalic(look['look'].italic)
        self.typography_sample.setFont(font)
        bg='rgba(20,20,24,230)'
        self.typography_sample.setStyleSheet('background:'+bg+';color:#'+look['primary']+';'+
            'border:2px solid #'+look['outline']+';border-radius:12px;padding:8px;')
        self.typography_sample.setText('em vẫn ở đây' if look['look'].casing=='lower' else 'EM VẪN Ở ĐÂY')
        self.schedule_preview()

    def _typography_changed(self,*_):
        # Typography is a second independent selection dimension, motion choice is untouched.
        if self.typography_preset.currentData()!='original':
            self.lyrics_on.setChecked(True)
            if self.lyric_size.value()==56:
                self.lyric_size.setValue(88)  # readable default for modern text presets, without changing legacy
        self._update_typography_sample()

    def open_creative_storyboard(self):
        track=self.selected_track()
        if not track:
            QMessageBox.information(self,'Creative Storyboard','Chọn một bài hát trước.');return
        folder=Path(self.lyric_edit.text()).expanduser() if self.lyric_edit.text().strip() else None
        lyric_file=find_lyrics(track,folder)
        if lyric_file is None:
            QMessageBox.warning(self,'Creative Storyboard','Bài hát chưa có LRC/SRT. Hãy tạo hoặc nhập lyrics trước.');return
        try:
            length,_=ffmpeg_info(track)
            lines=parse_lyrics(lyric_file,length)
            dlg=CreativeStoryboardDialog(track,lyric_file,lines,self.motion_variation.isChecked(),self)
            if dlg.exec():
                self.log('CREATIVE SCENES · '+str(dlg.plan_path))
        except Exception as exc:
            QMessageBox.warning(self,'Creative Storyboard lỗi',str(exc))

    def open_visual_designer(self):
        track=self.selected_track()
        if not track:
            QMessageBox.information(self,'Visual Designer','Chọn một file audio trước.');return
        folder=Path(self.lyric_edit.text()).expanduser() if self.lyric_edit.text().strip() else None
        lyric_file=find_lyrics(track,folder)
        if lyric_file is None:
            answer=QMessageBox.question(self,'Visual Designer',
                'Bài này chưa có LRC/SRT. Tự chạy AI Lyrics trước rồi mở Visual Designer?\nModel ASR phải được cài trên máy, không sử dụng API cloud.',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)
            if answer==QMessageBox.Yes:
                self.pending_designer_after_ai=True
                self._run_ai_tracks([track])
            return
        try:
            duration,_=ffmpeg_info(track)
            lines=parse_lyrics(lyric_file,duration)
            if duration<=0 or not lines:raise ValueError('Không đọc được audio/lyrics.')
            output=Path(self.out_edit.text()).expanduser()/'VisualDesigner'
            dlg=VisualDesignerDialog(track,lyric_file,lines,duration,self.aspect.currentText(),output,self)
            if dlg.exec() and dlg.result_reel:
                # Explicit user action swaps only the visual source; old modules remain untouched.
                self.visuals=[dlg.result_reel]
                self.visual_mode.setCurrentIndex(self.visual_mode.findData('per_track'))
                self.seam.setChecked(False)
                self.crossfade.setChecked(False)
                self.spectrum.setChecked(False)
                self.lyrics_on.setChecked(True)
                self.motion_style.setCurrentIndex(self.motion_style.findData('creative'))
                self.refresh_lists()
                self.log('VISUAL DESIGNER · imported local scene reel: '+str(dlg.result_reel))
                QMessageBox.information(self,'Visual Designer',
                    'Đã đưa video nền Creative vào HAY AI Editor. Các layer PNG và manifest vẫn lưu trong thư mục dự án. Audio gốc và lyrics không bị chỉnh sửa. Bấm RENDER VIDEO để ghép lời hát và xuất thành phẩm.')
        except Exception as exc:
            QMessageBox.warning(self,'Visual Designer lỗi',str(exc))

    def open_kinetic_studio(self):
        """New audio-only entry point, leaving legacy render pipeline intact."""
        track=self.selected_track()
        if not track:
            QMessageBox.information(self,'Creative Kinetic','Thả / chọn một file audio trước.');return
        folder=Path(self.lyric_edit.text()).expanduser() if self.lyric_edit.text().strip() else None
        lyric_file=find_lyrics(track,folder)
        if lyric_file is None:
            result=QMessageBox.question(self,'Creative Kinetic · Chưa có lyrics',
                'Chưa có LRC/SRT cho audio này. Chạy AI Lyrics trên máy trước rồi tự mở Creative Kinetic Studio?\n'
                'Phải cài model local một lần; không sử dụng API dịch vụ.',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)
            if result==QMessageBox.Yes:
                ok,msg=ai_runtime_status()
                if not ok:
                    QMessageBox.warning(self,'Thiếu model Lyrics local',
                        'Chưa có engine faster-whisper trên máy. Cài từ mục AI Lyrics trước.\n\n'+msg)
                    return
                self.pending_kinetic_after_ai=True
                self._run_ai_tracks([track])
            return
        try:
            duration,_=ffmpeg_info(track)
            lines=parse_lyrics(lyric_file,duration)
            if not lines:raise ValueError('Lyrics đang trống')
            out=Path(self.out_edit.text()).expanduser()/'CreativeKinetic'
            dlg=KineticStudioDialog(track,lyric_file,lines,duration,out,self.aspect.currentText(),self)
            dlg.exec()
            self.log('KINETIC STUDIO · '+str(dlg.plan_path))
        except Exception as exc:
            QMessageBox.warning(self,'Creative Kinetic Studio',str(exc))

    def _motion_style_changed(self,*_):
        # Selecting an animated mode implies lyrics should be displayed.
        if self.motion_style.currentData() != 'classic':
            self.lyrics_on.setChecked(True)
        self.schedule_preview()

    def update_format_hint(self,*_):
        try:
            opt=self.options()
            w,h=output_dimensions(opt)
            purpose='Shorts / TikTok / Reels' if opt.aspect_ratio=='9:16' else 'YouTube landscape'
            fit='crop fill' if opt.visual_fit=='fill' else 'fit + blurred background'
            self.format_hint.setText(f'{purpose} · {w}×{h} · {fit} · chữ tự căn an toàn')
            self.preview_info.setText(f'{opt.aspect_ratio} · {w}×{h} · static preview')
        except Exception:
            pass

    def schedule_preview(self,*_):
        QTimer.singleShot(120,self.update_preview)
    def update_preview(self):
        v=self.selected_visual(); t=self.selected_track()
        if not v: self.preview.setText('Thả ảnh / video visual để xem trước'); return
        try: dur=8 if v.suffix.lower() in IMAGE_EXT else ffmpeg_info(v)[0]
        except Exception: dur=10
        at=(self.seek.value()/1000)*max(.01,dur); self.time_label.setText(f'{at:.1f}s')
        if self.preview_worker and self.preview_worker.isRunning(): return
        self.preview_worker=PreviewWorker(v,at,t,self.options()); self.preview_worker.ready.connect(self.show_preview); self.preview_worker.failed.connect(lambda e:self.preview.setText('Preview lỗi\n'+e[:180])); self.preview_worker.start()
    def show_preview(self,path):
        pix=QPixmap(path)
        self.preview.setPixmap(pix.scaled(self.preview.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
    def resizeEvent(self,e): super().resizeEvent(e); self.schedule_preview()

    def system_check(self):
        try:
            d=system_diagnostic(); ok=d.get('libx264') and d.get('aac') and d.get('overlay')
            self.sys_badge.setText(('● READY' if ok else '● FFmpeg thiếu thành phần') + f" · Python {d['python']}")
            self.sys_badge.setStyleSheet(f"color:{GREEN if ok else RED};font-weight:700;")
            self.log('SYSTEM · '+ ' · '.join(f'{k}={v}' for k,v in d.items()))
            ai_ok,ai_msg=ai_runtime_status(); self.ai_status.setText(('● READY · ' if ai_ok else '○ NOT INSTALLED · ')+ai_msg)
        except Exception as e:
            self.sys_badge.setText('● SYSTEM ERROR'); self.sys_badge.setStyleSheet(f'color:{RED};font-weight:700;'); self.log('SYSTEM ERROR · '+str(e))

    def start_render(self):
        if self.render_worker and self.render_worker.isRunning(): return
        if self.ai_worker and self.ai_worker.isRunning(): return
        try:
            if not self.tracks: raise ValueError('Chưa có audio.')
            if not self.visuals: raise ValueError('Chưa có visual.')
            opt=self.options(); opt.output.mkdir(parents=True,exist_ok=True)
        except Exception as e: QMessageBox.warning(self,'HAYBros',str(e)); return
        if self.lyrics_on.isChecked() and self.auto_lyrics_missing.isChecked():
            lyr=Path(self.lyric_edit.text()) if self.lyric_edit.text().strip() else None
            missing=[t for t in self.tracks if find_lyrics(t,lyr) is None]
            if missing:
                self.pending_render_after_ai=True
                self.log(f'AUTO LYRICS · còn thiếu {len(missing)} bài, tạo trước khi render')
                self._run_ai_tracks(missing)
                return
        self._start_render_now(opt)

    def _start_render_now(self,opt=None):
        if opt is None:
            opt=self.options(); opt.output.mkdir(parents=True,exist_ok=True)
        self.render_btn.setEnabled(False); self.stop_btn.setEnabled(True); self.progress.setValue(0); self.status.setText('Đang render…')
        self.render_worker=RenderWorker(list(self.tracks),opt); self.render_worker.progress.connect(self.on_progress); self.render_worker.done.connect(self.on_done); self.render_worker.failed.connect(self.on_failed); self.render_worker.start()
    def on_progress(self,label,p,detail):
        self.progress.setValue(round(p*100)); self.status.setText(label); self.log(f'{label} · {round(p*100)}% · {detail}')
    def on_done(self,result):
        self.render_btn.setEnabled(True); self.stop_btn.setEnabled(False); self.progress.setValue(100)
        errors=[x for x in result if str(x[1]).startswith('LỖI')]
        if errors:
            self.status.setText(f'Hoàn tất với {len(errors)} lỗi'); self.log('\n'.join(f'ERROR · {a} · {b}' for a,b in errors)); QMessageBox.warning(self,'Render hoàn tất',f'{len(result)-len(errors)} video OK · {len(errors)} video lỗi.\nXem log phía dưới để gửi lại nếu cần.')
        else:
            self.status.setText(f'Hoàn tất {len(result)} video'); self.log('DONE · '+str(len(result))+' video đã xuất.'); QMessageBox.information(self,'HAYBros','Render hoàn tất thành công.')
    def on_failed(self,e):
        self.render_btn.setEnabled(True); self.stop_btn.setEnabled(False); self.status.setText('Render thất bại'); self.log('FATAL · '+e); QMessageBox.critical(self,'Render lỗi',e[-1800:])
    def stop_render(self):
        if self.render_worker: self.render_worker.cancel(); self.status.setText('Đang dừng…')
    def open_output(self):
        p=Path(self.out_edit.text()).expanduser(); p.mkdir(parents=True,exist_ok=True); QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def open_lyrics_folder(self):
        p=Path(self.lyric_edit.text()).expanduser() if self.lyric_edit.text().strip() else Path.home()/'Videos'/'HAYBros'/'Lyrics'
        p.mkdir(parents=True,exist_ok=True); self.lyric_edit.setText(str(p)); QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def pick_original_lyrics(self):
        f=QFileDialog.getOpenFileName(self,'Chọn lời gốc','','Text (*.txt);;All files (*)')[0]
        if f: self.original_lyrics_edit.setText(f)

    def install_ai(self):
        if self.ai_install_worker and self.ai_install_worker.isRunning(): return
        self.ai_install_btn.setEnabled(False); self.status.setText('Đang cài AI Lyrics…')
        self.ai_install_worker=AiInstallWorker()
        self.ai_install_worker.progress.connect(lambda m:(self.log(m),self.ai_status.setText(m)))
        self.ai_install_worker.done.connect(self._ai_install_done); self.ai_install_worker.failed.connect(self._ai_install_failed); self.ai_install_worker.start()

    def _ai_install_done(self,msg):
        self.ai_install_btn.setEnabled(True); self.ai_status.setText('● READY · '+msg); self.status.setText('AI Lyrics sẵn sàng'); self.log('AI READY · '+msg)
        QMessageBox.information(self,'AI Lyrics','Đã cài / sửa faster-whisper thành công. Lần tạo đầu tiên sẽ tải model đã chọn.')

    def _ai_install_failed(self,err):
        self.ai_install_btn.setEnabled(True); self.ai_status.setText('● ERROR · '+err[:220]); self.status.setText('Cài AI Lyrics thất bại'); self.log('AI INSTALL ERROR · '+err)
        QMessageBox.warning(self,'AI Lyrics',err[-2200:])

    def _ai_formats(self):
        mode=self.ai_format.currentData()
        return ('lrc','srt') if mode=='both' else (mode,)

    def ai_lyrics(self,all_tracks=False):
        tracks=list(self.tracks) if all_tracks else ([self.selected_track()] if self.selected_track() else [])
        if not tracks:
            QMessageBox.information(self,'AI Lyrics','Chọn audio trước.'); return
        ok,msg=ai_runtime_status()
        if not ok:
            ans=QMessageBox.question(self,'Cần cài AI Lyrics','faster-whisper chưa sẵn sàng. Cài ngay bây giờ?\n\n'+msg)
            if ans==QMessageBox.Yes: self.install_ai()
            return
        self._run_ai_tracks(tracks)

    def _run_ai_tracks(self,tracks):
        if self.ai_worker and self.ai_worker.isRunning(): return
        outdir=Path(self.lyric_edit.text()).expanduser() if self.lyric_edit.text().strip() else Path.home()/'Videos'/'HAYBros'/'Lyrics'
        outdir.mkdir(parents=True,exist_ok=True); self.lyric_edit.setText(str(outdir))
        model=self.ai_model.currentText(); lang=self.ai_language.currentData() or None
        task='translate' if self.ai_translate.isChecked() else 'transcribe'
        profile=self.ai_profile.currentData() or 'music'
        original=self.original_lyrics_edit.text().strip() or None
        self.render_btn.setEnabled(False); self.status.setText('AI đang tạo lyrics…'); self.progress.setValue(0)
        self.ai_worker=AiLyricsWorker(tracks,outdir,model,lang,task,self._ai_formats(),profile=profile,original_path=original,use_sidecar=self.ai_sidecar.isChecked(),filter_promos=self.ai_filter_promos.isChecked())
        self.ai_worker.progress.connect(self._ai_progress)
        self.ai_worker.fileDone.connect(lambda a,b:self.log(f'AI FILE · {a} → {b}'))
        self.ai_worker.done.connect(self._ai_done); self.ai_worker.failed.connect(self._ai_failed); self.ai_worker.start()

    def _ai_progress(self,msg):
        self.status.setText(msg); self.ai_status.setText(msg); self.log('AI · '+msg)

    def _ai_done(self,results):
        self.render_btn.setEnabled(True); self.lyrics_on.setChecked(True); self.status.setText(f'AI Lyrics hoàn tất · {len(results)} bài')
        self.ai_status.setText(f'● READY · đã tạo timeline cho {len(results)} audio')
        parents={str(Path(paths[0]).parent) for _,paths,*_ in results if paths}
        if len(parents)==1: self.lyric_edit.setText(next(iter(parents)))
        self.on_track_changed(); self.log('AI DONE · '+str(results))
        if self.pending_render_after_ai:
            self.pending_render_after_ai=False; self._start_render_now()
        elif self.pending_kinetic_after_ai:
            self.pending_kinetic_after_ai=False
            QTimer.singleShot(120,self.open_kinetic_studio)
        elif self.pending_designer_after_ai:
            self.pending_designer_after_ai=False
            QTimer.singleShot(120,self.open_visual_designer)
        else:
            folder=next(iter(parents)) if len(parents)==1 else self.lyric_edit.text()
            detail=[]
            for item in results[:3]:
                track,paths,count,detected,confidence,source=item
                label=Path(track).name+' → '+', '.join(Path(x).name for x in paths)
                if source: label+=' · exact TXT timing'
                detail.append(label)
            QMessageBox.information(self,'AI Lyrics',f'Đã tạo lyrics cho {len(results)} audio.\n\nLưu tại:\n{folder}\n\n'+'\n'.join(detail)+'\n\nCó thể bấm “Sửa LRC / SRT” để kiểm tra và sửa câu AI nhận sai trước khi render.')

    def _ai_failed(self,err):
        self.render_btn.setEnabled(True); self.pending_render_after_ai=False; self.pending_designer_after_ai=False; self.pending_kinetic_after_ai=False; self.status.setText('AI Lyrics lỗi'); self.ai_status.setText('● ERROR · '+err[:220]); self.log('AI ERROR · '+err)
        QMessageBox.warning(self,'AI Lyrics',err[-2400:])


def main():
    app=QApplication(sys.argv); app.setApplicationName(APP_NAME); app.setStyle('Fusion'); 
    from .auto_video_ui import MODERN_STYLE
    app.setStyleSheet(MODERN_STYLE)
    win=MainWindow(); win.show(); sys.exit(app.exec())
