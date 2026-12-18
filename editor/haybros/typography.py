"""Local typography presets for HAYBros Auto Editor 3.6.

Presets are recreated with FFmpeg/libass primitives. No third-party templates,
web requests, or fonts are bundled. Font names are system preferences with fallback.
"""
from __future__ import annotations
from dataclasses import dataclass
import re

@dataclass(frozen=True)
class TypographyLook:
    label: str
    font: str
    primary: str
    accent: str
    outline: str
    border: float
    shadow: float
    scale: float = 1.0
    spacing: float = 0.0
    blur: float = 0.0
    bold: bool = True
    italic: bool = False
    casing: str = 'keep'
    highlight: bool = False
    boxed: bool = False

# A curated set of typography treatments, not a claim of numeric popularity ranking.
LOOKS: dict[str, TypographyLook] = {
    'original': TypographyLook('Original · style v3.5', 'Arial', 'FFFFFF', 'FFD04C', '160D18', 3, 1),
    'bold_pop': TypographyLook('Bold Pop · chữ đậm nảy', 'Arial Black', 'FFFFFF', 'FFE75A', '15151A', 5, 2, 1.23),
    'word_highlight': TypographyLook('Word Highlight · tô từng từ', 'Avenir Next', 'FFFFFF', 'F6D04D', '14131D', 4, 1, 1.07, highlight=True),
    'clean_sans': TypographyLook('Clean Sans · tối giản', 'Helvetica Neue', 'FFFFFF', 'FFFFFF', '15151A', 1.8, 0, .94),
    'cinematic_serif': TypographyLook('Cinematic Serif · điện ảnh', 'Georgia', 'FFF3E2', 'DAB88A', '1C1A21', 1.7, .8, 1.02, 1.1, 0, False),
    'luxury_gold': TypographyLook('Luxury Gold · sang trọng', 'Georgia', 'EFCB77', 'FFF1CC', '24171A', 2.2, 1.4, 1.04, .6),
    'neon_glow': TypographyLook('Neon Glow · ánh sáng', 'Avenir Next', '6CF5F8', 'FF6BCF', '075D75', 3, 0, 1.08, .5, 1.6),
    'marker': TypographyLook('Marker Notes · viết tay', 'Marker Felt', 'FFF6E4', 'F7DB70', '222026', 2.4, 0.5, 1.05, .1, 0, False),
    'retro_vhs': TypographyLook('Retro VHS · hoài cổ', 'Courier New', 'FFDBA5', 'FD7D86', '3B1D40', 3, 2, 1.00, 1.5),
    'brat_lime': TypographyLook('Lime Impact · xanh acid', 'Arial Narrow', 'D5FB36', '111211', '121212', 2, 0, 1.20, -1.0),
    'subtitle_pill': TypographyLook('Caption Pill · nền nổi', 'Avenir Next', 'FFFFFF', 'F8CB5D', '21252A', 2.5, .4, 1.04, boxed=True),
    'editorial_outline': TypographyLook('Editorial Outline · viền lớn', 'Impact', 'FFFFFF', 'FFBB55', '12151A', 6, 0, 1.19, .1),
    'soft_lower': TypographyLook('Soft Lowercase · dịu nhẹ', 'Helvetica Neue', 'F1EDE8', 'E1C2BF', '292329', 1.2, 0, .93, .7, 0, False, False, 'lower'),
    'typewriter': TypographyLook('Typewriter · máy đánh chữ', 'Menlo', 'F6F2E9', 'FFC878', '171717', 2.0, 1.0, .97, .6),
    'highlight_box': TypographyLook('Highlight Box · ô màu nổi', 'Arial Black', 'FFFFFF', 'FFDA57', '352223', 3.5, 0.2, 1.12, boxed=True, highlight=True),
}

PRESET_LABELS = [(look.label, code) for code,look in LOOKS.items()]
PLACEMENTS = [('Tự căn theo định dạng', 'auto'), ('Giữa màn hình', 'center'),
              ('Nửa trên', 'upper'), ('Nửa dưới', 'lower'), ('Sát vùng an toàn dưới', 'bottom')]

def safe_hex(value: str | None, fallback: str) -> str:
    value = (value or '').strip().lstrip('#')
    return value.upper() if re.fullmatch('[0-9a-fA-F]{6}',value) else fallback

def chosen_look(opt) -> TypographyLook:
    return LOOKS.get(getattr(opt,'typography_preset','original'), LOOKS['original'])

def typography_params(opt, *, canvas:tuple[int,int]) -> dict:
    """Resolve overrides with aspect-aware placement, without modifying legacy defaults."""
    look=chosen_look(opt)
    w,h=canvas; portrait=h>w
    original = getattr(opt,'typography_preset','original') == 'original'
    font = getattr(opt,'lyrics_font','Arial') if (original or getattr(opt,'typography_custom_font',False)) else look.font
    primary=safe_hex(getattr(opt,'typography_color',''), look.primary)
    accent=safe_hex(getattr(opt,'typography_accent',''), look.accent)
    location=getattr(opt,'typography_placement','auto')
    ys={
        'center': .5, 'upper': .31 if portrait else .32,
        'lower': .63 if portrait else .69,
        'bottom': .74 if portrait else .82,
    }
    if location=='auto' and original:
        y=float(getattr(opt,'lyrics_y',.67))
    elif location=='auto':
        y=.48 if portrait else .67
    else:
        y=ys.get(location, .48 if portrait else .67)
    y=max(.13,min(.84,y))
    x=max(.13,min(.87, float(getattr(opt,'lyrics_x',.5))))
    size=int(round(float(getattr(opt,'lyrics_size',56))*(1 if original else look.scale)))
    size=max(19,min(180,size))
    return {'look':look,'font':font,'primary':primary,'accent':accent,'outline':look.outline,
            'x':round(x*w),'y':round(y*h),'size':size,'portrait':portrait}

def transform_text(text: str, look: TypographyLook) -> str:
    if look.casing=='lower': return text.lower()
    if look.casing=='upper': return text.upper()
    return text
