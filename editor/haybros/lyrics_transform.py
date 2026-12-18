"""Post-layout foreground transform: text moves as a group, the backdrop does not."""
from dataclasses import dataclass,asdict
import math
from PIL import Image

@dataclass(frozen=True)
class LyricsTransform:
    scale:float=1.
    x:float=0.
    y:float=0.
    def validate(self):
        for name,lo,hi in [('scale',.1,3.),('x',-1.5,1.5),('y',-1.5,1.5)]:
            value=getattr(self,name)
            if isinstance(value,bool) or not isinstance(value,(float,int)) or not math.isfinite(value) or not lo<=value<=hi:raise ValueError('Vị trí / thu phóng cụm lyrics không hợp lệ: '+name)
        return self
    @property
    def identity(self):return self.scale==1. and self.x==0. and self.y==0.
    def to_dict(self):return asdict(self)
    @classmethod
    def from_dict(cls,data=None):
        if data is None:return cls()
        if isinstance(data,cls):return data.validate()
        if not isinstance(data,dict):raise ValueError('Thiết lập cụm lyrics không hợp lệ.')
        try:return cls(**data).validate()
        except TypeError as exc:raise ValueError('Thiết lập cụm lyrics không được hỗ trợ.') from exc

def transform_box(box,transform,anchor):
    """Both box and anchor use normalized video coordinates, independent of UI size."""
    opts=LyricsTransform.from_dict(transform);x,y,w,h=box;ax,ay=anchor
    return (ax+(x-ax)*opts.scale+opts.x,ay+(y-ay)*opts.scale+opts.y,w*opts.scale,h*opts.scale)

def tile_bounds(tiles):
    boxes=[]
    for image,x,y in tiles:
        bounds=image.getchannel('A').getbbox()
        if bounds:boxes.append((x+bounds[0],y+bounds[1],x+bounds[2],y+bounds[3]))
    if not boxes:return None
    left=min(b[0] for b in boxes);top=min(b[1] for b in boxes)
    return left,top,max(b[2] for b in boxes)-left,max(b[3] for b in boxes)-top

def paste_tiles(canvas,tiles,transform,anchor):
    opts=LyricsTransform.from_dict(transform);w,h=canvas.size;ax,ay=anchor[0]*w,anchor[1]*h
    for tile,x,y in tiles:
        if opts.identity:canvas.paste(tile,(x,y),tile);continue
        # Resize small text tiles, never a full video frame. Keep transparent
        # padding for the resampling kernel and clip safely outside the canvas.
        box=tile.getchannel('A').getbbox()
        if not box:continue
        box=(max(0,box[0]-4),max(0,box[1]-4),min(tile.width,box[2]+4),min(tile.height,box[3]+4))
        x+=box[0];y+=box[1];tile=tile.crop(box)
        size=(max(1,round(tile.width*opts.scale)),max(1,round(tile.height*opts.scale)))
        px=round(ax+(x-ax)*opts.scale+opts.x*w);py=round(ay+(y-ay)*opts.scale+opts.y*h)
        if px>=w or py>=h or px+size[0]<=0 or py+size[1]<=0:continue
        if tile.size!=size:tile=tile.resize(size,Image.Resampling.LANCZOS)
        canvas.paste(tile,(px,py),tile)
    return canvas

def composite_layer(canvas,layer,transform,anchor):
    opts=LyricsTransform.from_dict(transform)
    if opts.identity:return Image.alpha_composite(canvas.convert('RGBA'),layer).convert('RGB')
    return paste_tiles(canvas,[(layer,0,0)],opts,anchor)
