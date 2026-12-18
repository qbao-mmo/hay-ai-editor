"""Integrated media bin, two video lanes, clip inspector and shared scrubbing."""
from pathlib import Path
from copy import deepcopy
import json,math,tempfile,subprocess,uuid
from PySide6.QtCore import Qt,Signal,QThread,QMimeData,QRectF,QSize,QProcess,QTimer
from PySide6.QtGui import QPainter,QColor,QPen,QBrush,QFont,QDrag,QPixmap,QImage,QIcon
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QListWidget,QListWidgetItem,
    QAbstractItemView,QComboBox,QDoubleSpinBox,QCheckBox,QSlider,QScrollBar,QFileDialog,QMessageBox,QScrollArea)
from .footage import MediaAsset,FootageSequence,EXTENSIONS,decoder_command

MIME='application/x-hay-footage-assets'

class MediaImport(QThread):
    ready=Signal(object,object);status=Signal(str)
    def __init__(self,paths,cache):super().__init__();self.paths=paths;self.cache=Path(cache);self.thumbs={}
    def run(self):
        assets=[];errors=[]
        for i,path in enumerate(self.paths):
            self.status.emit(f'Đang nhập footage {i+1}/{len(self.paths)} · {Path(path).name}')
            try:
                asset=MediaAsset.probe(path);assets.append(asset)
                from .core import ffmpeg_path,subproc_args
                thumb=self.cache/(asset.id+'.png')
                command=[ffmpeg_path(),'-v','error','-y']
                if asset.kind=='video':command+=['-ss',str(min(.5,asset.duration/3))]
                command+=['-i',asset.path,'-vf','scale=160:90:force_original_aspect_ratio=decrease,pad=160:90:(ow-iw)/2:(oh-ih)/2','-frames:v','1',str(thumb)]
                result=subprocess.run(command,capture_output=True,timeout=15,**subproc_args())
                if result.returncode==0:self.thumbs[asset.path]=str(thumb)
            except Exception as exc:errors.append(str(exc))
        self.ready.emit(assets,errors)

class MediaBin(QListWidget):
    pathsDropped=Signal(object)
    def __init__(self):
        super().__init__();self.setAcceptDrops(True);self.setDragEnabled(True);self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setIconSize(QSize(80,45));self.setMinimumHeight(110);self.setMaximumHeight(200)
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls():event.acceptProposedAction()
    def dragMoveEvent(self,event):event.acceptProposedAction()
    def dropEvent(self,event):
        self.pathsDropped.emit([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]);event.acceptProposedAction()
    def startDrag(self,actions):
        ids=[item.data(Qt.UserRole) for item in self.selectedItems()]
        if not ids:return
        mime=QMimeData();mime.setData(MIME,json.dumps(ids).encode());drag=QDrag(self);drag.setMimeData(mime);drag.exec(Qt.CopyAction)

class FootageCanvas(QWidget):
    def __init__(self,owner,panel):
        super().__init__();self.owner=owner;self.panel=panel;self.scale=40.;self.offset=0;self.selected=None;self.drag=None
        self.setAcceptDrops(True);self.setFocusPolicy(Qt.StrongFocus);self.setMinimumHeight(205);self.setMouseTracking(True)
    def time_at(self,x):return max(0.,(x-52+self.offset)/self.scale)
    def x_at(self,t):return 52+t*self.scale-self.offset
    def track_at(self,y):return 1 if y<75 else 0
    def clip_rect(self,clip):return QRectF(self.x_at(clip.start),31+(1-clip.track)*48,max(3,clip.duration*self.scale),39)
    def hit(self,pos):
        return next((c for c in reversed(self.owner.footage.clips) if self.clip_rect(c).contains(pos)),None)
    def dragEnterEvent(self,event):
        if event.mimeData().hasFormat(MIME) or event.mimeData().hasUrls():event.acceptProposedAction()
    def dragMoveEvent(self,event):event.acceptProposedAction()
    def dropEvent(self,event):
        time=self.time_at(event.position().x());track=self.track_at(event.position().y())
        if event.mimeData().hasFormat(MIME):
            ids=json.loads(bytes(event.mimeData().data(MIME)));self.owner._footage_add(ids,time,track)
        else:self.owner._import_footage([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()],drop=(time,track))
        event.acceptProposedAction()
    def mousePressEvent(self,event):
        self.setFocus();clip=self.hit(event.position())
        if clip:
            self.selected=clip.id;self.owner._footage_select(clip.id,True)
            rect=self.clip_rect(clip);mode='left' if abs(event.position().x()-rect.left())<8 else 'right' if abs(event.position().x()-rect.right())<8 else 'move'
            self.drag=(deepcopy(self.owner.footage),deepcopy(clip),mode,event.position().x(),False)
        else:self.owner._scrub_to(round(self.time_at(event.position().x())*1000))
        self.update()
    def mouseMoveEvent(self,event):
        if not self.drag:
            clip=self.hit(event.position());self.setCursor(Qt.SizeHorCursor if clip and min(abs(event.position().x()-self.clip_rect(clip).left()),abs(event.position().x()-self.clip_rect(clip).right()))<8 else Qt.OpenHandCursor if clip else Qt.PointingHandCursor);return
        original,clip,mode,x,moved=self.drag;delta=(event.position().x()-x)/self.scale
        if not moved and abs(event.position().x()-x)<3:return
        sequence=deepcopy(original)
        try:
            values={};snap=self.panel.snap.isChecked()
            if mode=='move':
                start=max(0.,clip.start+delta)
                if snap:
                    candidates=[0.,self.owner._playhead]+[t for c in sequence.clips if c.id!=clip.id for t in (c.start,c.end,c.start-clip.duration,c.end-clip.duration)]
                    near=min(candidates,key=lambda t:abs(t-start))
                    if abs(near-start)*self.scale<8:start=max(0.,near)
                values=dict(start=start,track=self.track_at(event.position().y()))
            elif mode=='left':
                start=max(0.,clip.start+delta);diff=start-clip.start
                if sequence.asset(clip.asset_id).kind=='video':diff=max(-clip.inpoint/clip.speed,diff);start=clip.start+diff
                values=dict(start=start,duration=clip.duration-diff,inpoint=max(0.,clip.inpoint+diff*clip.speed))
            else:values=dict(duration=max(.04,clip.duration+delta))
            duration=values.get('duration',clip.duration)
            values.update(fade_in=min(clip.fade_in,duration/2),fade_out=min(clip.fade_out,duration/2))
            sequence.update(clip.id,**values);self.owner.footage=sequence;self.drag=(original,clip,mode,x,True)
            self.owner._footage_refresh(dirty=False)
        except ValueError:pass
    def mouseReleaseEvent(self,event):
        if self.drag:
            original,clip,mode,x,moved=self.drag
            time=self.time_at(event.position().x());track=self.track_at(event.position().y())
            occupied=next((c for c in original.clips if c.id!=clip.id and c.track==track and c.start<=time<c.end),None)
            if mode=='move' and abs(event.position().x()-x)>3 and self.panel.snap.isChecked() and occupied and track==clip.track:
                self.owner.footage=deepcopy(original)
                def reorder():
                    clips=sorted((c for c in self.owner.footage.clips if c.track==track),key=lambda c:c.start);item=next(c for c in clips if c.id==clip.id);clips.remove(item)
                    index=next(i for i,c in enumerate(clips) if c.id==occupied.id)+(1 if time>occupied.start+occupied.duration/2 else 0);clips.insert(index,item)
                    position=min(c.start for c in original.clips if c.track==track)
                    for c in clips:c.start=position;position=c.end
                self.owner._footage_edit(reorder);self.drag=None;return
            if moved and original.to_dict()!=self.owner.footage.to_dict():self.owner._footage_history.append(original);self.owner._footage_redo=[];self.owner._footage_refresh()
        self.drag=None;self.update()
    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_Delete,Qt.Key_Backspace):self.owner._footage_delete();return
        if event.key()==Qt.Key_B:self.owner._footage_split();return
        if event.modifiers() & (Qt.ControlModifier|Qt.MetaModifier) and event.key()==Qt.Key_Z:
            self.owner._footage_undo(bool(event.modifiers()&Qt.ShiftModifier));return
        super().keyPressEvent(event)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);p.fillRect(self.contentsRect(),QColor('#121a23'));p.setFont(QFont('Arial',9))
        tick=1 if self.scale>=35 else 5 if self.scale>=8 else 15
        first=max(0,int(self.time_at(52)//tick)*tick)
        for time in range(first,int(self.time_at(self.width())+tick),tick):
            x=self.x_at(time);p.setPen(QColor('#687a8a'));p.drawText(QRectF(x+2,1,65,20),Qt.AlignVCenter,f'{time//60}:{time%60:02}');p.setPen(QColor('#25313f'));p.drawLine(round(x),25,round(x),self.height())
        for y,title in [(31,'V2'),(79,'V1'),(130,'Lời'),(160,'Nhạc')]:
            p.fillRect(QRectF(0,y,50,36),QColor('#1d2a36'));p.setPen(QColor('#aec4d5'));p.drawText(QRectF(5,y,45,32),Qt.AlignVCenter,title)
        for clip in self.owner.footage.clips:
            rect=self.clip_rect(clip)
            if rect.right()<52 or rect.left()>self.width():continue
            p.save();p.setClipRect(QRectF(52,25,self.width()-52,105));p.setBrush(QColor('#9a72d3' if clip.track else '#42879d'));p.setPen(QPen(QColor('#f6e9b0' if clip.id==self.selected else '#64aec0'),2 if clip.id==self.selected else 1));p.drawRoundedRect(rect,4,4)
            asset=self.owner.footage.asset(clip.asset_id)
            thumbnail=self.owner._footage_thumbs.get(asset.path)
            if thumbnail and rect.width()>55:
                pix=QPixmap(thumbnail);p.setOpacity(.5);p.drawPixmap(rect.adjusted(2,2,-max(0,rect.width()-65),-2).toRect(),pix);p.setOpacity(1.)
            p.setPen(QColor('#ffffff'));p.drawText(rect.adjusted(7,0,-7,0),Qt.AlignVCenter,p.fontMetrics().elidedText(Path(asset.path).name,Qt.ElideRight,max(1,int(rect.width()-14))))
            if rect.width()>20:
                p.setPen(QPen(QColor('#e2f3f7'),2));p.drawLine(round(rect.left()+4),round(rect.top()+8),round(rect.left()+4),round(rect.bottom()-8));p.drawLine(round(rect.right()-4),round(rect.top()+8),round(rect.right()-4),round(rect.bottom()-8))
            p.restore()
        for row in getattr(self.owner.audio_timeline,'rows',[]):
            x=self.x_at(row.start);width=(row.end-row.start)*self.scale
            if x+width<52 or x>self.width():continue
            p.fillRect(QRectF(max(52,x),133,min(width,self.width()-max(52,x)),21),QColor('#376952'))
        peaks=getattr(self.owner.audio_timeline,'peaks',[]);duration=getattr(self.owner.audio_timeline,'duration',0)
        p.setPen(QColor('#75b596'))
        for i,value in enumerate(peaks):
            x=self.x_at(duration*i/max(1,len(peaks)-1))
            if 52<=x<=self.width():p.drawLine(round(x),round(183-value*16),round(x),round(183+value*16))
        x=self.x_at(self.owner._playhead)
        if 52<=x<=self.width():p.setPen(QPen(QColor('#f0cc72'),2));p.drawLine(round(x),20,round(x),self.height())
        p.end()

class FootageTimeline(QWidget):
    def __init__(self,owner):
        super().__init__();self.owner=owner;layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(2)
        row=QHBoxLayout();row.setSpacing(3)
        for title,tip,callback in [('＋ Footage','Nhập nhiều ảnh / video',owner._pick_footage),('Tách · B','Tách clip tại playhead (B)',owner._footage_split),('Xoá','Xoá clip đang chọn (Delete)',owner._footage_delete),('↶','Hoàn tác footage (⌘Z / Ctrl+Z)',lambda:owner._footage_undo(False)),('↷','Làm lại footage (⌘⇧Z / Ctrl+Shift+Z)',lambda:owner._footage_undo(True)),('←','Đổi chỗ clip với clip trước',lambda:owner._footage_reorder(-1)),('→','Đổi chỗ clip với clip sau',lambda:owner._footage_reorder(1)),('Nối V1','Đóng khoảng trống giữa các clip V1',lambda:owner._footage_pack(0))]:
            button=QPushButton(title);button.setToolTip(tip);button.setStyleSheet('QPushButton { padding: 6px; min-width: 0px; }');button.clicked.connect(callback);row.addWidget(button)
        self.snap=QCheckBox('Hít mép');self.snap.setChecked(True);row.addWidget(self.snap)
        row.addStretch(1);fit=QPushButton('Vừa');fit.setToolTip('Thu / phóng để thấy toàn bộ timeline');fit.setStyleSheet('QPushButton { padding: 6px; min-width: 0px; }');fit.clicked.connect(self.fit);row.addWidget(fit)
        self.zoom=QSlider(Qt.Horizontal);self.zoom.setRange(2,300);self.zoom.setValue(40);self.zoom.setMinimumWidth(40);self.zoom.setMaximumWidth(90);self.zoom.setToolTip('Thu / phóng timeline');row.addWidget(self.zoom)
        layout.addLayout(row);self.canvas=FootageCanvas(owner,self);layout.addWidget(self.canvas)
        self.scroll=QScrollBar(Qt.Horizontal);self.scroll.valueChanged.connect(self.scrolled);layout.addWidget(self.scroll)
        self.zoom.valueChanged.connect(self.zoomed);self.setMinimumHeight(250);self.setMaximumHeight(270)
    def zoomed(self,value):self.canvas.scale=value;self.refresh()
    def scrolled(self,value):self.canvas.offset=value;self.canvas.update()
    def refresh(self):
        duration=max(10.,self.owner.footage.duration,self.owner._duration() or 0.)
        self.scroll.setRange(0,max(0,round(duration*self.canvas.scale-(self.canvas.width()-52))))
        self.canvas.update()
    def fit(self):
        duration=max(10.,self.owner.footage.duration,self.owner._duration() or 0.)
        self.zoom.setValue(max(2,min(300,int((self.canvas.width()-60)/duration))))

class FootageMixin:
    def _init_footage(self):
        self.footage=FootageSequence();self._footage_playing=False;self._footage_preview_start=None;self._footage_thumbs={};self._footage_history=[];self._footage_redo=[];self._clip_selected=None;self._footage_importer=None;self._footage_pending=[];self._footage_preview=None;self._footage_temp=tempfile.TemporaryDirectory(prefix='hay-media-')
    def _footage_busy(self):return bool(self._footage_pending) or (self._footage_importer is not None and self._footage_importer.isRunning())
    def _build_footage_panel(self):
        page=QWidget();layout=QVBoxLayout(page);layout.setContentsMargins(6,8,6,8)
        title=QLabel('THƯ VIỆN ẢNH / VIDEO');layout.addWidget(title)
        add=QPushButton('＋ Nhập nhiều ảnh / video');add.clicked.connect(self._pick_footage);layout.addWidget(add)
        self.media_bin=MediaBin();self.media_bin.pathsDropped.connect(self._import_footage);self.media_bin.itemDoubleClicked.connect(lambda item:self._footage_add([item.data(Qt.UserRole)]));layout.addWidget(self.media_bin)
        row=QHBoxLayout()
        for title,callback in [('Tìm lại tệp',self._footage_relink),('Bỏ khỏi thư viện',self._footage_remove_asset)]:
            button=QPushButton(title);button.clicked.connect(callback);row.addWidget(button)
        layout.addLayout(row)
        add=QPushButton('Thêm mục chọn vào timeline');add.clicked.connect(lambda:self._footage_add([i.data(Qt.UserRole) for i in self.media_bin.selectedItems()]));layout.addWidget(add)
        help=QLabel('Thả file vào thư viện hoặc timeline. Kéo mép để trim; kéo thân để di chuyển; V2 phủ trên V1. Âm gốc footage tắt, dùng nhạc bạn nạp.');help.setWordWrap(True);layout.addWidget(help)
        self.clip_loop=QCheckBox('Lặp nguồn video khi kéo dài');layout.addWidget(self.clip_loop)
        self.show_lyrics=QCheckBox('Hiện lyrics trên footage');self.show_lyrics.setChecked(True);self.show_lyrics.toggled.connect(self._aspect_changed);layout.addWidget(self.show_lyrics)
        preview=QPushButton('Preview từ playhead');preview.clicked.connect(self._preview_footage_region);layout.addWidget(preview)
        self.clip_name=QLabel('Chọn clip trên timeline để chỉnh');self.clip_name.setWordWrap(True);layout.addWidget(self.clip_name)
        self.clip_fields={}
        for key,title,lo,hi,step in [('start','Vị trí trên timeline (s)',0,604800,.1),('inpoint','Điểm vào video nguồn (s)',0,604800,.1),('duration','Độ dài trên timeline (s)',.04,604800,.1),('speed','Tốc độ video',.25,4,.25),('scale','Tỷ lệ / zoom',.1,4,.05),('x','Tâm X (0–1 là trong khung)',-2,3,.02),('y','Tâm Y',-2,3,.02),('opacity','Độ hiện (0–1)',0,1,.05),('fade_in','Fade vào (s)',0,30,.1),('fade_out','Fade ra (s)',0,30,.1)]:
            label=QLabel(title);layout.addWidget(label);control=QDoubleSpinBox();control.setRange(lo,hi);control.setDecimals(3);control.setSingleStep(step);self.clip_fields[key]=control;layout.addWidget(control)
        self.clip_track=QComboBox();self.clip_track.addItem('V1 · lớp nền',0);self.clip_track.addItem('V2 · lớp phủ',1);layout.addWidget(self.clip_track)
        self.clip_fit=QComboBox();self.clip_fit.addItem('Lấp đầy · crop','fill');self.clip_fit.addItem('Vừa ảnh · giữ toàn hình','fit');layout.addWidget(self.clip_fit)
        apply=QPushButton('Áp dụng chỉnh clip');apply.clicked.connect(self._footage_apply);layout.addWidget(apply)
        self.clip_ripple=QCheckBox('Xoá và đóng khoảng trống cùng track');layout.addWidget(self.clip_ripple)
        self.footage_info=QLabel('Chưa có footage');self.footage_info.setWordWrap(True);layout.addWidget(self.footage_info);layout.addStretch(1)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(page);return scroll
    def _pick_footage(self):
        paths=QFileDialog.getOpenFileNames(self,'Nhập ảnh và footage','','Ảnh / Video (*.png *.jpg *.jpeg *.webp *.bmp *.mp4 *.mov *.m4v *.mkv *.webm *.avi *.mts)')[0]
        if paths:self._import_footage(paths)
    def _import_footage(self,paths,drop=None,refresh_only=False):
        if isinstance(paths,bool):return
        paths=[str(Path(p).resolve()) for p in paths if p and Path(p).suffix.lower() in EXTENSIONS]
        if not paths:return
        if self._footage_importer is not None and self._footage_importer.isRunning():
            self._footage_pending.append((paths,drop,refresh_only));return
        importer=MediaImport(paths,self._footage_temp.name);self._footage_importer=importer;importer.status.connect(self.status.setText)
        def ready(assets,errors):
            if refresh_only:
                self._footage_thumbs.update(importer.thumbs);self._footage_icons();self.footage_timeline.refresh();return
            before=deepcopy(self.footage);ids=[]
            for asset in assets:
                existing=next((a for a in self.footage.assets if a.path==asset.path),None)
                if existing:ids.append(existing.id)
                elif len(self.footage.assets)<500:self.footage.assets.append(asset);ids.append(asset.id)
                else:errors.append('Thư viện đã đủ 500 media.')
            self._footage_thumbs.update(importer.thumbs)
            if assets:
                self._footage_history.append(before);self._footage_redo=[];self._footage_refresh()
                if drop is not None:self._footage_add(ids,*drop)
                self.status.setText(f'Đã nhập {len(assets)} media. Kéo hoặc bấm đúp để đặt vào timeline.')
            self._footage_icons()
            if errors:QMessageBox.warning(self,'Một số footage chưa nhập được','\n'.join(errors[:12]))
        def finished():
            self._footage_importer=None
            if self._footage_pending:
                paths,drop,refresh=self._footage_pending.pop(0);self._import_footage(paths,drop,refresh)
        importer.ready.connect(ready);importer.finished.connect(finished);importer.start()
    def _footage_edit(self,action):
        before=deepcopy(self.footage)
        try:action();self.footage.validate()
        except (ValueError,StopIteration) as exc:
            self.footage=before;QMessageBox.warning(self,'Chỉnh footage',str(exc));return False
        self._footage_history.append(before);self._footage_history=self._footage_history[-50:];self._footage_redo=[];self._footage_refresh();return True
    def _migrate_single_visual(self):
        if not self.visual or self.footage.assets:return
        path=Path(self.visual)
        try:asset=MediaAsset.probe(path)
        except Exception:
            from .footage import uid,IMAGES
            asset=MediaAsset(uid(),str(path),'image' if path.suffix.lower() in IMAGES else 'video',max(self._duration() or 4.,.1))
        self.footage.assets.append(asset)
        duration=self._duration() or (asset.duration if asset.kind=='video' else 4.)
        clip=self.footage.append(asset.id);clip.duration=duration;clip.loop=asset.kind=='video' and duration>asset.duration
        self.visual=None;self.footage.validate();self._footage_refresh(dirty=False)
    def _footage_relink(self):
        items=self.media_bin.selectedItems()
        if not items:return
        old=self.footage.asset(items[0].data(Qt.UserRole));path=QFileDialog.getOpenFileName(self,'Tìm lại hoặc thay media','', 'Ảnh/video (*.'+' *.'.join(sorted(x[1:] for x in EXTENSIONS))+')')[0]
        if not path:return
        try:new=MediaAsset.probe(path);new.id=old.id
        except Exception as exc:QMessageBox.warning(self,'Media',str(exc));return
        def action():self.footage.assets[self.footage.assets.index(old)]=new
        if self._footage_edit(action):self.media_bin.clear();self._footage_refresh(dirty=False)
    def _footage_remove_asset(self):
        ids={item.data(Qt.UserRole) for item in self.media_bin.selectedItems()}
        def action():
            self.footage.clips=[c for c in self.footage.clips if c.asset_id not in ids]
            self.footage.assets=[a for a in self.footage.assets if a.id not in ids]
        if ids:self._footage_edit(action)
    def _footage_reorder(self,direction):
        if not self._clip_selected:return
        clip=self.footage.clip(self._clip_selected);ordered=sorted((c for c in self.footage.clips if c.track==clip.track),key=lambda c:c.start)
        index=ordered.index(clip);target=index+direction
        if not 0<=target<len(ordered):return
        def action():
            ordered[index],ordered[target]=ordered[target],ordered[index];position=min(c.start for c in ordered)
            for item in ordered:item.start=position;position=item.end
        self._footage_edit(action)
    def _footage_add(self,ids,start=None,track=0):
        if not ids:return
        def action():
            nonlocal start
            for id in ids:
                clip=self.footage.append(id,start=start,track=track);self._clip_selected=clip.id
                if start is not None:start=clip.end
        if self._footage_edit(action):
            if self.style_choice.currentData()!='cinematic':self.style_choice.setCurrentIndex(self.style_choice.findData('cinematic'))
            if not self.audio and not self.doc:self.show_lyrics.setChecked(False)
            self.inspector_tabs.setCurrentIndex(self.footage_tab_index);self._footage_select(self._clip_selected)
            self.play_btn.setEnabled(True)
            self.preview_btn.setEnabled(bool(self.audio or self.footage.clips));self._sync_scrubber()
    def _footage_select(self,id,reveal=False):
        if reveal:self.inspector_tabs.setCurrentIndex(self.footage_tab_index)
        self._clip_selected=id;self.footage_timeline.canvas.selected=id
        try:
            clip=self.footage.clip(id);asset=self.footage.asset(clip.asset_id)
            self.clip_name.setText(Path(asset.path).name+' · '+f'V{clip.track+1}')
            for name,control in self.clip_fields.items():control.setValue(getattr(clip,name))
            self.clip_fields['inpoint'].setEnabled(asset.kind=='video');self.clip_fields['speed'].setEnabled(asset.kind=='video')
            self.clip_loop.setChecked(clip.loop);self.clip_loop.setEnabled(asset.kind=='video')
            self.clip_track.setCurrentIndex(self.clip_track.findData(clip.track));self.clip_fit.setCurrentIndex(self.clip_fit.findData(clip.fit))
        except StopIteration:self.clip_name.setText('Chọn clip trên timeline để chỉnh')
        self.footage_timeline.canvas.update()
    def _footage_apply(self):
        if not self._clip_selected:return
        values={name:control.value() for name,control in self.clip_fields.items()};values.update(track=self.clip_track.currentData(),fit=self.clip_fit.currentData(),loop=self.clip_loop.isChecked())
        old=deepcopy(self.footage.clip(self._clip_selected))
        if values['speed']!=old.speed and values['duration']==old.duration:values['duration']=old.duration*old.speed/values['speed']
        values['fade_in']=min(values['fade_in'],values['duration']/2);values['fade_out']=min(values['fade_out'],values['duration']/2)
        def action():
            if values['speed']!=old.speed:
                delta=values['duration']-old.duration
                for clip in self.footage.clips:
                    if clip.track==old.track and clip.id!=old.id and clip.start>=old.end-.001:clip.start+=delta
            self.footage.update(self._clip_selected,**values)
        self._footage_edit(action)
    def _footage_split(self):
        if not self._clip_selected:return
        def action():self._clip_selected=self.footage.split(self._clip_selected,self._playhead).id
        self._footage_edit(action)
    def _footage_delete(self):
        if self._clip_selected and any(c.id==self._clip_selected for c in self.footage.clips):self._footage_edit(lambda:self.footage.delete(self._clip_selected,self.clip_ripple.isChecked()))
    def _footage_pack(self,track):self._footage_edit(lambda:self.footage.pack(track))
    def _footage_undo(self,redo=False):
        source=self._footage_redo if redo else self._footage_history;target=self._footage_history if redo else self._footage_redo
        if source:target.append(deepcopy(self.footage));self.footage=source.pop();self._footage_refresh()
    def _footage_refresh(self,dirty=True):
        existing={self.media_bin.item(i).data(Qt.UserRole) for i in range(self.media_bin.count())}
        desired={asset.id for asset in self.footage.assets}
        if existing!=desired:
            self.media_bin.clear()
            for asset in self.footage.assets:
                item=QListWidgetItem(Path(asset.path).name+(' · Ảnh' if asset.kind=='image' else f' · {asset.duration:.1f}s'))
                item.setData(Qt.UserRole,asset.id);item.setToolTip(asset.path);self.media_bin.addItem(item)
        self.footage_info.setText(f'{len(self.footage.assets)} media · {len(self.footage.clips)} clip · hình {self.footage.duration:.2f}s')
        self._footage_icons()
        if not any(c.id==self._clip_selected for c in self.footage.clips):self._clip_selected=None
        self.footage_timeline.refresh();self._footage_select(self._clip_selected)
        self.visual_name.setText(f'{len(self.footage.assets)} media / {len(self.footage.clips)} clip · chỉnh ở tab Footage')
        self.preview_btn.setEnabled(bool(self.audio or self.footage.clips))
        self.play_btn.setEnabled(bool(self.footage.clips or (self._player and self.audio)))
        if dirty:self._project_dirty=True;self._invalidate_preview()
        self._schedule_live_preview()
    def _footage_icons(self):
        for i in range(self.media_bin.count()):
            item=self.media_bin.item(i)
            try:asset=self.footage.asset(item.data(Qt.UserRole))
            except StopIteration:continue
            item.setText(Path(asset.path).name+(' · Ảnh' if asset.kind=='image' else f' · {asset.duration:.1f}s'));item.setToolTip(asset.path)
            thumbnail=self._footage_thumbs.get(asset.path)
            if thumbnail and Path(thumbnail).is_file():item.setIcon(QIcon(thumbnail))
            item.setForeground(QColor('#39574a' if Path(asset.path).is_file() else '#bb4444'))
    def _preview_footage_region(self):
        self._footage_preview_start=self._playhead;self.render_preview()
    def _toggle_footage_clock(self):
        import time
        if self._footage_playing:
            self._footage_playing=False;self._player_timer.stop();self.play_btn.setText('▶')
            if self._player:self._player.pause()
            return
        if self._playhead>=max(self._duration() or 0,self.footage.duration):self._playhead=0.
        self._footage_playing=True;self._clock_base=self._playhead;self._clock_origin=time.monotonic()
        if self._player and self.audio and self._playhead<(self._duration() or 0):
            from PySide6.QtCore import QUrl
            if self._player.source().toLocalFile()!=str(self.audio):self._player.setSource(QUrl.fromLocalFile(str(self.audio)))
            self._player.setPosition(round(self._playhead*1000));self._player.play()
        self.play_btn.setEnabled(True);self.play_btn.setText('Ⅱ');self._player_timer.setInterval(40);self._player_timer.start()
    def _footage_tick(self):
        if not self._footage_playing:return
        import time
        self._playhead=min(max(self._duration() or 0,self.footage.duration),self._clock_base+time.monotonic()-self._clock_origin)
        self._sync_scrubber();self._schedule_live_preview()
        if self._playhead>=max(self._duration() or 0,self.footage.duration):self._toggle_footage_clock()
    def _clear_footage_audio(self):
        if self._footage_playing:self._toggle_footage_clock()
        self.audio=None;self._audio_duration_cache=None;self.lyrics_file=None;self.doc=None
        self.audio_timeline.duration=0.;self.audio_timeline.peaks=[];self.audio_timeline.set_rows([])
        self.name.setText('Chưa có nhạc · footage xuất với âm thanh im lặng')
        if self._player:
            from PySide6.QtCore import QUrl
            self._player.stop();self._player.setSource(QUrl())
    def _footage_live_preview(self):
        from .cinematic_lyrics import draw_cinematic_frame
        from .export_settings import dimensions
        if self._footage_preview and self._footage_preview.state()!=QProcess.NotRunning:return
        width,height=dimensions(self.aspect_choice.currentData(),'720p');width//=2;height//=2
        at=self._playhead;revision=self._review_revision
        try:command=decoder_command(self.footage,width,height,30,at,1/30,png=True)
        except (ValueError,FileNotFoundError) as exc:self.preview_image.setText(str(exc));return
        process=QProcess(self);self._footage_preview=process
        lines=deepcopy(self._render_lines() or []);styles=deepcopy(self.doc.visual_mapping()) if self.doc else {};palette=self.palette;aspect=self.aspect_choice.currentData();placement=self.placement.currentData();lyrics=self.show_lyrics.isChecked();overlay=self.background_overlay;group=self.lyrics_transform
        def done(code,status):
            payload=bytes(process.readAllStandardOutput());error=bytes(process.readAllStandardError()).decode('utf-8','replace');self._footage_preview=None;process.deleteLater()
            if revision==self._review_revision and self.style_choice.currentData()=='cinematic' and payload:
                from PIL import Image
                import io
                with Image.open(io.BytesIO(payload)) as image:bg=image.convert('RGB')
                from .background_overlay import compose_overlay
                im=draw_cinematic_frame(at,lines,visual=bg,placement=placement,palette=palette,line_styles=styles,aspect_ratio=aspect,background_overlay=overlay,lyrics_transform=group) if lyrics and lines else compose_overlay(bg,overlay)
                img=QImage(im.tobytes(),im.width,im.height,im.width*3,QImage.Format_RGB888).copy()
                self.preview_image.setPixmap(QPixmap.fromImage(img))
            elif code:self.preview_image.setText('Footage: '+error[-350:])
            if abs(at-self._playhead)>.04 or revision!=self._review_revision:self._schedule_live_preview()
        deadline=QTimer(process);deadline.setSingleShot(True);deadline.timeout.connect(process.kill);process.finished.connect(deadline.stop)
        def failed(error):
            if error==QProcess.FailedToStart:
                deadline.stop();self._footage_preview=None;self.preview_image.setText('Không mở được FFmpeg: '+process.errorString());process.deleteLater()
        process.errorOccurred.connect(failed);process.finished.connect(done);process.start(command[0],command[1:]);deadline.start(10000)
    def _close_footage(self):
        self._preview_timer.stop();self._player_timer.stop()
        if self._footage_playing:self._toggle_footage_clock()
        if self._footage_preview and self._footage_preview.state()!=QProcess.NotRunning:
            self._footage_preview.blockSignals(True);self._footage_preview.kill();self._footage_preview.waitForFinished(2000)
        self._footage_temp.cleanup()
