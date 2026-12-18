"""Independent contrast layer, composed between footage and typography."""
from dataclasses import dataclass,asdict
from functools import lru_cache
import math
from PIL import Image,ImageDraw,ImageFilter

@dataclass(frozen=True)
class BackgroundOverlay:
    enabled:bool=True
    mode:str='legacy'
    opacity:float=.7
    x:float=.5
    y:float=.75
    width:float=.86
    height:float=.3
    feather:float=.03

    def validate(self):
        if type(self.enabled) is not bool or self.mode not in ('legacy','bar'):raise ValueError('Lớp phủ nền không hợp lệ.')
        for name,lo,hi in [('opacity',0,1),('x',-.5,1.5),('y',-.5,1.5),('width',.05,2),('height',.05,2),('feather',0,.25)]:
            value=getattr(self,name)
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not lo<=value<=hi:raise ValueError('Lớp phủ nền: '+name+' không hợp lệ.')
        return self

    @classmethod
    def from_dict(cls,data=None):
        if data is None:return cls()
        if isinstance(data,cls):return data.validate()
        if not isinstance(data,dict):raise ValueError('Thiết lập lớp phủ nền không hợp lệ.')
        try:return cls(**data).validate()
        except TypeError as exc:raise ValueError('Thiết lập lớp phủ nền không được hỗ trợ.') from exc

    def to_dict(self):return asdict(self)

@lru_cache(maxsize=4)
def _bar_mask(size,settings):
    w,h=size;mask=Image.new('L',size,0);d=ImageDraw.Draw(mask)
    bounds=((settings.x-settings.width/2)*w,(settings.y-settings.height/2)*h,
            (settings.x+settings.width/2)*w,(settings.y+settings.height/2)*h)
    d.rectangle(bounds,fill=round(settings.opacity*255))
    if settings.feather:mask=mask.filter(ImageFilter.GaussianBlur(settings.feather*min(w,h)))
    return mask

def compose_overlay(raw,settings=None,*,legacy=None):
    """No text geometry is read here. Disabling never applies another hidden veil."""
    opts=BackgroundOverlay.from_dict(settings)
    if not opts.enabled:return raw.copy()
    if opts.mode=='legacy':
        if legacy is None:return raw.copy()  # Footage-only export has no automatic text veil.
        if opts.opacity==.7:return legacy
        if opts.opacity<=.7:return Image.blend(raw,legacy,opts.opacity/.7)
        return Image.blend(legacy,Image.new('RGB',raw.size,'black'),(opts.opacity-.7)/.3)
    result=raw.copy();result.paste((0,0,0),(0,0,*raw.size),_bar_mask(raw.size,opts));return result
