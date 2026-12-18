"""Cross-platform HAYBros rendering core (no GUI dependencies)."""
from __future__ import annotations

import math
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont
from .lyrics import parse_lyrics, find_lyrics, write_ass

BASE_W, BASE_H = 1920, 1080
LANDSCAPE_RESOLUTIONS = {"1080p": (1920, 1080), "2K": (2560, 1440), "4K": (3840, 2160)}
PORTRAIT_RESOLUTIONS = {"1080p": (1080, 1920), "2K": (1440, 2560), "4K": (2160, 3840)}
ASPECT_RATIOS = {"16:9", "9:16"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
VISUAL_EXT = VIDEO_EXT | IMAGE_EXT
MAX_VISUALS = 6
Progress = Callable[[str, float, str], None]


@dataclass
class RenderOptions:
    visual: Path
    output: Path
    visuals: list[Path] = field(default_factory=list)
    visual_mode: str = "playlist"  # playlist, per_track
    crossfade: bool = True
    crossfade_seconds: float = 0.8
    resolution: str = "1080p"
    aspect_ratio: str = "16:9"  # 16:9 YouTube, 9:16 Shorts/TikTok/Reels
    visual_fit: str = "fill"    # fill = crop to frame, fit_blur = preserve full visual over blurred background
    logo: Path | None = None
    display_title: bool = False  # No song/audio filename on video by default
    title_overrides: dict[str, str] = field(default_factory=dict)
    spectrum: bool = True
    repair_seam: bool = True
    seam_seconds: float = 0.8
    quality: str = "balanced"  # fast, balanced, high
    fps: int = 60
    title_x: float = 0.038
    title_y: float = 0.75
    logo_x: float = 0.966      # logo right-edge fraction
    logo_y: float = 0.06
    spectrum_x: float = 0.5   # spectrum horizontal center fraction
    spectrum_y: float = 0.833 # top fraction
    spectrum_width: float = 0.47
    spectrum_style: str = "bars"  # bars, freq_line, wave_line, wave_fill
    spectrum_color: str = "white" # white, gold, cyan, purple, green
    lyrics_enabled: bool = False
    lyrics_dir: Path | None = None
    lyrics_x: float = .50
    lyrics_y: float = .67
    lyrics_size: int = 56
    lyrics_gold: bool = False
    lyrics_font: str = "Arial"
    lyrics_style: str = "Classic White"
    motion_style: str = "classic"  # old rendering stays default
    motion_intensity: int = 65
    motion_variation: bool = True
    typography_preset: str = 'original'  # independent of 4 motion modes
    typography_placement: str = 'auto'   # format-aware safe positions
    typography_color: str = ''           # optional #RRGGBB override
    typography_accent: str = ''          # optional #RRGGBB override
    typography_custom_font: bool = False


def output_dimensions(opt: RenderOptions) -> tuple[int, int]:
    if opt.aspect_ratio not in ASPECT_RATIOS:
        raise ValueError("Tỷ lệ khung hình chỉ hỗ trợ 16:9 hoặc 9:16")
    table = LANDSCAPE_RESOLUTIONS if opt.aspect_ratio == "16:9" else PORTRAIT_RESOLUTIONS
    try:
        return table[opt.resolution]
    except KeyError as exc:
        raise ValueError("Độ phân giải chỉ hỗ trợ 1080p, 2K hoặc 4K") from exc


def preview_dimensions(opt: RenderOptions) -> tuple[int, int]:
    """Small exact-aspect preview surface."""
    return (960, 540) if opt.aspect_ratio == "16:9" else (540, 960)



def logical_canvas_dimensions(opt: RenderOptions) -> tuple[int, int]:
    """Logical design canvas used by ASS subtitles so text scales consistently across 1080p/2K/4K."""
    return (1920, 1080) if opt.aspect_ratio == "16:9" else (1080, 1920)


def visual_files(opt: RenderOptions) -> list[Path]:
    items = [Path(v) for v in (opt.visuals or [])]
    if not items and opt.visual:
        items = [Path(opt.visual)]
    # preserve order, remove duplicates
    out=[]
    seen=set()
    for item in items:
        key=str(item.expanduser().resolve()) if item.exists() else str(item.expanduser())
        if key not in seen:
            seen.add(key);out.append(item)
    return out


class Cancelled(Exception):
    pass


def ffmpeg_path() -> str:
    """Use imageio's OS-specific bundled FFmpeg; system fallback for development."""
    override = os.environ.get("HAYBROS_FFMPEG")
    if override:
        return override
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError, OSError):
        path = shutil.which("ffmpeg")
        if path:
            return path
        raise RuntimeError("Không tìm thấy FFmpeg. Hãy cài dependencies trong requirements.txt.")


@lru_cache(maxsize=1)
def ffmpeg_capabilities() -> dict[str, object]:
    """Inspect the bundled FFmpeg once so rendering can degrade gracefully instead of crashing."""
    ff = ffmpeg_path()
    def out(args):
        r = subprocess.run([ff, '-hide_banner', *args], capture_output=True, text=True, errors='replace', **subproc_args())
        return (r.stdout or '') + (r.stderr or '')
    filters = out(['-filters'])
    encoders = out(['-encoders'])
    return {
        'path': ff,
        'ass': bool(re.search(r'\bass\s', filters)),
        'showfreqs': 'showfreqs' in filters,
        'showwaves': 'showwaves' in filters,
        'overlay': bool(re.search(r'\boverlay\s', filters)),
        'libx264': 'libx264' in encoders,
        'aac': bool(re.search(r'\baac\s', encoders)),
    }


def system_diagnostic() -> dict[str, object]:
    caps = ffmpeg_capabilities().copy()
    caps.update({
        'python': sys.version.split()[0],
        'platform': sys.platform,
    })
    return caps


def ensure_render_capabilities() -> None:
    caps = ffmpeg_capabilities()
    missing=[]
    for key,label in [('overlay','overlay filter'),('libx264','H.264 encoder'),('aac','AAC encoder')]:
        if not caps.get(key): missing.append(label)
    if missing:
        raise RuntimeError('FFmpeg thiếu thành phần bắt buộc: ' + ', '.join(missing) + '. Hãy dùng FFmpeg đi kèm HAYBros hoặc cài lại ứng dụng.')


def subproc_args() -> dict:
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def ffmpeg_info(path: Path) -> tuple[float, str]:
    """Obtain duration and stream types without requiring a separate ffprobe executable."""
    result = subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-i", str(path)],
        capture_output=True, text=True, errors="replace", **subproc_args(),
    )
    desc = result.stderr + result.stdout
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", desc)
    if not m:
        raise ValueError(f"Không đọc được thời lượng: {path.name}")
    seconds = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return seconds, desc


def validate_files(audio: list[Path], opt: RenderOptions) -> None:
    if not audio:
        raise ValueError("Chưa chọn nhạc.")
    for track in audio:
        if not track.is_file() or track.suffix.lower() not in AUDIO_EXT:
            raise ValueError(f"File nhạc không hợp lệ: {track}")
    visuals = visual_files(opt)
    if not visuals:
        raise ValueError("Chưa chọn visual.")
    for visual in visuals:
        if not visual.is_file() or visual.suffix.lower() not in VISUAL_EXT:
            raise ValueError(f"Visual không hợp lệ: {visual}")
    if opt.visual_mode not in {"playlist", "per_track"}:
        raise ValueError("Chế độ visual không hợp lệ")
    if opt.aspect_ratio not in ASPECT_RATIOS:
        raise ValueError("Tỷ lệ video phải là 16:9 hoặc 9:16")
    if opt.visual_fit not in {"fill", "fit_blur"}:
        raise ValueError("Cách căn visual không hợp lệ")
    if len(visuals) > MAX_VISUALS:
        raise ValueError(f"Tối đa {MAX_VISUALS} visual cho một project.")
    if not 0 <= opt.crossfade_seconds <= 3:
        raise ValueError("Crossfade phải trong khoảng 0–3 giây.")
    output_dimensions(opt)
    if opt.logo and (not opt.logo.is_file() or opt.logo.suffix.lower() != ".png"):
        raise ValueError("Logo cần là file PNG.")
    for value in (opt.title_x, opt.title_y, opt.logo_x, opt.logo_y,
                  opt.spectrum_x, opt.spectrum_y, opt.lyrics_x, opt.lyrics_y):
        if not 0 <= value <= 1:
            raise ValueError("Vị trí layer phải nằm trong khoảng 0..1")
    if not .15 <= opt.spectrum_width <= .85:
        raise ValueError("Độ rộng visualizer phải từ 15–85% khung hình")
    if opt.spectrum_style not in {"bars","freq_line","wave_line","wave_fill"}:
        raise ValueError("Kiểu visualizer không hợp lệ")
    if opt.spectrum_color not in {"white","gold","cyan","purple","green"}:
        raise ValueError("Màu visualizer không hợp lệ")
    if not 24 <= opt.lyrics_size <= 100:
        raise ValueError("Cỡ chữ lyrics phải từ 24–100")
    if opt.motion_style not in {"classic","kinetic","cinematic","motion","tiktok","creative"}:
        raise ValueError("Phong cách lyrics motion không hợp lệ")
    if not 0 <= opt.motion_intensity <= 100:
        raise ValueError("Cường độ motion phải trong 0–100")
    if opt.lyrics_enabled:
        missing=[track.name for track in audio if find_lyrics(track,opt.lyrics_dir) is None]
        if missing:
            raise ValueError("Chưa có lyrics .lrc/.srt cùng tên: " + ", ".join(missing[:4]))
    if opt.quality not in {"fast", "balanced", "high"}:
        raise ValueError("Quality không hợp lệ")
    if opt.fps not in {30, 60}:
        raise ValueError("FPS chỉ hỗ trợ 30 hoặc 60")
    opt.output.mkdir(parents=True, exist_ok=True)
    if opt.seam_seconds < 0 or opt.seam_seconds > 3:
        raise ValueError("Seam phải trong khoảng 0–3 giây.")


def safe_name(name: str) -> str:
    # Maintain international titles, strip Windows-reserved filename characters.
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", name).strip(" .")
    return (name[:100].rstrip(" .") or "Untitled")


def unique_output(folder: Path, stem: str) -> Path:
    candidate = folder / f"{safe_name(stem)}.mp4"
    idx = 2
    while candidate.exists():
        candidate = folder / f"{safe_name(stem)}_{idx:02d}.mp4"
        idx += 1
    return candidate


def _font_candidates(family: str | None = None) -> list[str]:
    family=(family or '').strip()
    compact=re.sub(r'[^a-z0-9]','',family.lower())
    candidates=[]
    # Search common system font folders so preview/PNG fallback follows the chosen family.
    roots=[
        Path('/System/Library/Fonts'), Path('/System/Library/Fonts/Supplemental'), Path.home()/'Library/Fonts',
        Path(r'C:\Windows\Fonts'), Path('/usr/share/fonts'), Path.home()/'.fonts',
    ]
    if compact:
        for root in roots:
            if not root.exists(): continue
            try:
                for f in root.rglob('*'):
                    if f.suffix.lower() not in {'.ttf','.otf','.ttc'}: continue
                    key=re.sub(r'[^a-z0-9]','',f.stem.lower())
                    if compact in key or key in compact:
                        candidates.append(str(f))
            except OSError:
                pass
    candidates += [
        '/System/Library/Fonts/Supplemental/Arial Bold.ttf',
        '/System/Library/Fonts/Supplemental/Arial.ttf',
        '/System/Library/Fonts/SFNS.ttf',
        r'C:\Windows\Fonts\arialbd.ttf',
        r'C:\Windows\Fonts\segoeuib.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    ]
    return candidates


def selected_font(size: int, family: str | None = None) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in _font_candidates(family):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def display_title_for_track(track: Path, opt: RenderOptions) -> str:
    """Return the editable on-video title for one audio track.

    Title overrides are deliberately project/session data and are not written to
    reusable style presets.  Keys use the resolved audio path so multiple tracks
    with identical filenames can still have independent titles.
    """
    try:
        key = str(Path(track).expanduser().resolve())
    except Exception:
        key = str(Path(track))
    custom = (opt.title_overrides or {}).get(key, '').strip()
    name = custom or Path(track).stem.replace('_', ' ').strip()
    return name if len(name) < 76 else name[:73] + '...'


def explicit_video_title(track: Path, opt: RenderOptions) -> str:
    """Only explicitly entered text may be drawn as a title.

    In particular, a legacy preset with display_title=True must never render
    the filename/stem of the audio onto the video.  The filename is used only
    for identifying files in the editor and for output file paths.
    """
    try:
        key = str(Path(track).expanduser().resolve())
    except Exception:
        key = str(Path(track))
    title = (opt.title_overrides or {}).get(key, '').strip()
    return title if len(title) <= 75 else title[:72] + '...'


def overlay_boxes(track: Path, logo: Path | None, show_title: bool,
                  opt: RenderOptions, size: tuple[int, int]) -> dict[str, tuple[int, int, int, int]]:
    """Display and drag hitboxes; geometry matches rasterized logo/title."""
    w, h = size
    ratio = w / (BASE_W if opt.aspect_ratio == '16:9' else 1080)
    boxes = {}
    name = explicit_video_title(track, opt) if show_title else ''
    if name:
        sz = (56 if len(name) < 37 else 42)
        font = selected_font(max(9, round(sz * ratio)))
        dw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        t = dw.textbbox((0, 0), name, font=font)
        x, y = round(opt.title_x * w), round(opt.title_y * h)
        text_width = min(t[2] - t[0], w - x - max(8, round(38*ratio)))
        boxes["title"] = (max(0,x-round(22*ratio)), y-round(14*ratio),
                          min(w,x+text_width+round(26*ratio)), y+round(75*ratio))
    if logo and logo.exists():
        with Image.open(logo) as im:
            ow, oh = im.size
        k = min(360 / max(1, ow), 165 / max(1, oh), 1.) * ratio
        lw, lh = max(1,round(ow*k)), max(1,round(oh*k))
        x, y = round(opt.logo_x*w)-lw, round(opt.logo_y*h)
        boxes["logo"] = (x, y, x+lw, y+lh)
    if opt.lyrics_enabled:
        y = round(opt.lyrics_y*h)
        boxes["lyrics"]=(round(opt.lyrics_x*w-w*.33), y-round(50*ratio),
                         round(opt.lyrics_x*w+w*.33),y+round(50*ratio))
    if opt.spectrum:
        sw, sh = spectrum_dimensions(opt, size)
        x, y = round(opt.spectrum_x*w-sw/2),round(opt.spectrum_y*h)
        boxes["spectrum"] = (x, y, x+sw, y+sh)
    return boxes


def spectrum_dimensions(opt: RenderOptions, size: tuple[int, int] | None = None) -> tuple[int,int]:
    w,h = size or output_dimensions(opt)
    return max(128,round(w*opt.spectrum_width)), max(28,round(h*.125))


VISUALIZER_COLORS = {
    'white': '0xFFFFFF',
    'gold': '0xFFD700',
    'cyan': '0x00F5FF',
    'purple': '0xB06CFF',
    'green': '0x57E389',
}


def visualizer_filter_chain(opt: RenderOptions, fps: int, w: int, h: int, caps: dict,
                            audio_label: str='[1:a]', bg_label: str='[bg]', out_label: str='[visual]') -> list[str]:
    """Build a transparent audio visualizer overlay with multiple styles."""
    if not opt.spectrum:
        return [f'{bg_label}null{out_label}']
    sw, sh = spectrum_dimensions(opt, (w,h))
    sx=round(opt.spectrum_x*w-sw/2); sy=round(opt.spectrum_y*h)
    color=VISUALIZER_COLORS.get(opt.spectrum_color, VISUALIZER_COLORS['white'])
    style=opt.spectrum_style
    if style in {'bars','freq_line'} and caps.get('showfreqs'):
        mode='bar' if style=='bars' else 'line'
        source=(f'{audio_label}aformat=sample_rates=44100:channel_layouts=stereo,'
                f'showfreqs=s={sw}x{sh}:r={fps}:mode={mode}:ascale=sqrt:fscale=log:colors={color},'
                f'format=rgba,colorkey=0x000000:0.15:0.03,colorchannelmixer=aa=0.90[aviz]')
    elif style in {'wave_line','wave_fill'} and caps.get('showwaves'):
        mode='line' if style=='wave_line' else 'cline'
        source=(f'{audio_label}aformat=sample_rates=44100:channel_layouts=mono,'
                f'showwaves=s={sw}x{sh}:r={fps}:mode={mode}:scale=sqrt:colors={color},'
                f'format=rgba,colorkey=0x000000:0.12:0.02,colorchannelmixer=aa=0.92[aviz]')
    elif caps.get('showfreqs'):
        source=(f'{audio_label}aformat=sample_rates=44100:channel_layouts=stereo,'
                f'showfreqs=s={sw}x{sh}:r={fps}:mode=bar:ascale=sqrt:fscale=log:colors={color},'
                f'format=rgba,colorkey=0x000000:0.15:0.03,colorchannelmixer=aa=0.90[aviz]')
    else:
        return [f'{bg_label}null{out_label}']
    return [source, f'{bg_label}[aviz]overlay=x={sx}:y={sy}:eof_action=pass{out_label}']


def make_overlay(track: Path, logo: Path | None, show_title: bool,
                 opt: RenderOptions, size: tuple[int,int] | None = None) -> Image.Image:
    size = size or output_dimensions(opt)
    w, h = size
    ratio = w/(BASE_W if opt.aspect_ratio == '16:9' else 1080)
    canvas = Image.new("RGBA",size,(0,0,0,0))
    boxes = overlay_boxes(track,logo,show_title,opt,size)
    draw = ImageDraw.Draw(canvas)
    if "title" in boxes:
        name = explicit_video_title(track, opt)
        fontsize = 56 if len(name) < 37 else 42
        font = selected_font(max(9,round(fontsize*ratio)))
        x, y = round(opt.title_x*w),round(opt.title_y*h)
        draw.rounded_rectangle(boxes["title"], radius=max(3,round(15*ratio)),fill=(8,13,24,145))
        draw.text((x,y),name,font=font,fill="white",
                  stroke_width=max(0,round(ratio)), stroke_fill=(0,0,0,180))
    if "logo" in boxes:
        x0,y0,x1,y1 = boxes["logo"]
        with Image.open(logo) as im:
            im = im.convert("RGBA")
            im = im.resize((x1-x0,y1-y0),Image.Resampling.LANCZOS)
            # alpha_composite safely accepts negative coordinates on supported Pillow versions,
            # but paste with mask also clips on frame edges.
            canvas.paste(im,(x0,y0),im)
    return canvas


def render_overlay(track: Path, logo: Path | None, show_title: bool,
                   target: Path, opt: RenderOptions | None = None) -> None:
    opt = opt or RenderOptions(visual=Path('dummy.mp4'),output=Path('.'))
    make_overlay(track,logo,show_title,opt).save(target)


def save_preset(path: Path, opt: RenderOptions) -> None:
    """Portable style-only file: never save machine-specific asset paths."""
    fields = ('display_title','spectrum','repair_seam','seam_seconds','quality','fps','resolution','aspect_ratio','visual_fit','visual_mode','crossfade','crossfade_seconds',
              'title_x','title_y','logo_x','logo_y','spectrum_x','spectrum_y','spectrum_width','spectrum_style','spectrum_color', 'lyrics_enabled','lyrics_x','lyrics_y','lyrics_size','lyrics_gold','lyrics_font','lyrics_style','motion_style','motion_intensity','motion_variation','typography_preset','typography_placement','typography_color','typography_accent','typography_custom_font')
    data = {'format':'HAYBros-Preset','version':9,'style':{key:getattr(opt,key) for key in fields}}
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')


def load_preset(path: Path) -> dict:
    data=json.loads(path.read_text(encoding='utf-8'))
    if data.get('format') != 'HAYBros-Preset' or data.get('version') not in {2,3,4,5,6,7,8,9} or not isinstance(data.get('style'),dict):
        raise ValueError('Không phải preset HAYBros hợp lệ')
    allowed = ('display_title','spectrum','repair_seam','seam_seconds','quality','fps','resolution','aspect_ratio','visual_fit','visual_mode','crossfade','crossfade_seconds',
               'title_x','title_y','logo_x','logo_y','spectrum_x','spectrum_y','spectrum_width','spectrum_style','spectrum_color', 'lyrics_enabled','lyrics_x','lyrics_y','lyrics_size','lyrics_gold','lyrics_font','lyrics_style','motion_style','motion_intensity','motion_variation','typography_preset','typography_placement','typography_color','typography_accent','typography_custom_font')
    bad=set(data['style'])-set(allowed)
    if bad:
        raise ValueError('Preset có trường không hợp lệ')
    return {x:data['style'][x] for x in allowed if x in data['style']}


def run_ffmpeg(cmd: list[str], total: float, label: str,
               callback: Progress | None, cancel: threading.Event | None, cwd=None) -> None:
    cmd = list(cmd)
    # Progress goes to stdout; diagnostics to stderr file (avoids deadlocks).
    if "-progress" not in cmd:
        cmd[1:1] = ["-progress", "pipe:1", "-nostats", "-loglevel", "error"]
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as logs:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=logs,
                                text=True, errors="replace", bufsize=1, cwd=cwd, **subproc_args())
        try:
            for line in proc.stdout or ():
                if cancel and cancel.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    raise Cancelled("Đã dừng render")
                if line.startswith("out_time="):
                    s = line.partition("=")[2].strip()
                    try:
                        hh, mm, ss = s.split(":")
                        done = int(hh)*3600 + int(mm)*60 + float(ss)
                    except ValueError:
                        continue
                    if callback:
                        callback(label, max(0.0, min(1.0, done/max(.01, total))), s)
            exit_code = proc.wait()
            if cancel and cancel.is_set():
                raise Cancelled("Đã dừng render")
            if exit_code:
                logs.seek(0)
                diagnostic=(logs.read() or "FFmpeg failed")[-5000:]
                short_cmd=' '.join(str(x) for x in cmd[:24])
                raise RuntimeError(f"FFmpeg render failed (code {exit_code}).\n{diagnostic}\nCMD: {short_cmd} …")
            if callback:
                callback(label, 1.0, "done")
        finally:
            if proc.stdout is not None:
                try: proc.stdout.close()
                except Exception: pass
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def visual_normalise_graph(opt: RenderOptions, w: int, h: int, fps: int,
                           input_label: str = "[0:v]", output_label: str = "norm") -> list[str]:
    """Build a resolution/aspect-safe visual normalization graph.

    fill: center crop to the requested frame.
    fit_blur: preserve the full visual over a blurred full-frame background.
    """
    if opt.visual_fit == "fit_blur":
        return [
            f"{input_label}fps={fps},setsar=1,split=2[vbg][vfg]",
            f"[vbg]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,"
            f"boxblur=luma_radius=24:luma_power=1,eq=brightness=-0.08:saturation=0.88[blur]",
            f"[vfg]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1[fit]",
            f"[blur][fit]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[{output_label}]",
        ]
    return [
        f"{input_label}fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase,"
        f"crop={w}:{h},setsar=1,format=yuv420p[{output_label}]"
    ]


def prepare_visual(visual: Path, opt: RenderOptions, prepared: Path,
                   callback: Progress | None = None, cancel: threading.Event | None = None) -> None:
    if visual.suffix.lower() in IMAGE_EXT:
        # Local still photo: generate an 8 second clip; old playlist/loop logic stays intact.
        fps=int(opt.fps); w,h=output_dimensions(opt)
        # -loop 1 avoids FFmpeg's missing-duration error on JPEG/PNG inputs.
        graph=';'.join(visual_normalise_graph(opt,w,h,fps,'[0:v]','norm'))
        cmd=[ffmpeg_path(),'-y','-loop','1','-framerate',str(fps),'-i',str(visual),
             '-filter_complex',graph,'-map','[norm]','-t','8','-an','-r',str(fps),
             '-c:v','libx264','-preset','veryfast','-crf','21','-pix_fmt','yuv420p',
             '-movflags','+faststart',str(prepared)]
        run_ffmpeg(cmd,8,'Ảnh nền · '+visual.name,callback,cancel)
        if not prepared.exists() or prepared.stat().st_size < 1024:
            raise RuntimeError('Không tạo được video từ ảnh tĩnh')
        return
    d, desc = ffmpeg_info(visual)
    if "Video:" not in desc:
        raise ValueError("Visual không có video stream")
    if d < 1.5:
        raise ValueError("Visual phải dài ít nhất 1.5 giây")
    sec = min(opt.seam_seconds, d/3)
    # Align fade length, period and segment boundaries to integer frames.
    fps = int(opt.fps)
    w, h = output_dimensions(opt)
    d_frames = max(1, math.floor(d * fps - 0.01))
    seam_frames = round(sec * fps) if opt.repair_seam else 0
    if d_frames - 2*seam_frames < 3:
        seam_frames = 0
    duration = d_frames / fps
    p = (d_frames - seam_frames) / fps
    s = seam_frames / fps
    graph_parts = visual_normalise_graph(opt, w, h, fps, "[0:v]", "norm")
    if seam_frames:
        # Seam mathematically joins: first frame derives from original at t=P,
        # while the last frame approaches that same t=P. Blend tail -> head
        # during the first S seconds, then continue original from S to P.
        graph_parts += [
            "[norm]split=3[base][head][tail]",
            f"[head]trim=start=0:duration={s:.6f},setpts=PTS-STARTPTS[he]",
            f"[tail]trim=start={p:.6f}:duration={s:.6f},setpts=PTS-STARTPTS[ta]",
            f"[ta][he]blend=all_expr='A*(1-min(1,T/{s:.6f}))+B*min(1,T/{s:.6f})',"
            f"trim=duration={s:.6f},setpts=PTS-STARTPTS[bridge]",
            f"[base]trim=start={s:.6f}:duration={p-s:.6f},setpts=PTS-STARTPTS[mid]",
            f"[bridge][mid]concat=n=2:v=1:a=0,fps={fps},format=yuv420p[v]",
        ]
        length = p
    else:
        graph_parts += [f"[norm]trim=duration={duration:.6f},setpts=PTS-STARTPTS[v]"]
        length = duration
    graph = ";".join(graph_parts)
    cmd = [ffmpeg_path(), "-y", "-i", str(visual), "-filter_complex", graph,
           "-map", "[v]", "-an", "-t", f"{length:.6f}", "-r", str(fps),
           "-c:v", "libx264", "-crf", "21", "-preset", "veryfast"]
    if opt.resolution == "4K":
        cmd += ["-threads", "2"]
    cmd += ["-pix_fmt", "yuv420p", "-movflags", "+faststart", str(prepared)]
    run_ffmpeg(cmd, d, "Chuẩn hóa visual + seam", callback, cancel)
    if not prepared.exists() or prepared.stat().st_size < 1024:
        raise RuntimeError("Không tạo được visual")



def prepare_visuals(visuals: list[Path], opt: RenderOptions, folder: Path,
                    callback: Progress | None = None, cancel: threading.Event | None = None) -> list[Path]:
    prepared=[]
    count=max(1,len(visuals))
    for i, visual in enumerate(visuals):
        out=folder / f"visual_{i+1:03d}.mp4"
        label=f"Visual {i+1}/{count}: {visual.name}"
        def cb(_label, progress, detail, label=label):
            if callback: callback(label, progress, detail)
        prepare_visual(visual,opt,out,cb,cancel)
        prepared.append(out)
    return prepared


def build_visual_playlist(prepared: list[Path], opt: RenderOptions, target: Path,
                          callback: Progress | None = None, cancel: threading.Event | None = None) -> Path:
    """Build one *cyclic* visual reel.

    With crossfade enabled the end transition is last -> first, and the reel starts
    at the exact phase where that transition ends. Therefore ``-stream_loop -1``
    can repeat the reel without a hard cut at the playlist boundary.
    """
    if len(prepared) == 1:
        return prepared[0]
    durations = [ffmpeg_info(p)[0] for p in prepared]
    total = sum(durations)
    if not opt.crossfade or opt.crossfade_seconds <= 0:
        with tempfile.NamedTemporaryFile('w',suffix='.txt',delete=False,encoding='utf-8') as fh:
            list_path=Path(fh.name)
            for p in prepared:
                escaped=str(p.resolve()).replace("'", "'\\''")
                fh.write(f"file '{escaped}'\n")
        try:
            cmd=[ffmpeg_path(),'-y','-f','concat','-safe','0','-i',str(list_path),'-an',
                 '-c:v','copy','-movflags','+faststart',str(target)]
            run_ffmpeg(cmd,total,'Ghép playlist visual',callback,cancel)
        finally:
            list_path.unlink(missing_ok=True)
        return target

    fps = int(opt.fps)
    # Each visual needs a body between its incoming and outgoing crossfades.
    # Reduce the requested fade automatically when a short source is supplied.
    shortest = min(durations)
    fade = min(float(opt.crossfade_seconds), max(1/fps, (shortest - 2/fps) / 2.5))
    fade_frames = max(1, round(fade * fps))
    fade = fade_frames / fps
    if any(d <= 2*fade + 2/fps for d in durations):
        fade = max(1/fps, (shortest - 3/fps) / 2.1)
        fade = max(1/fps, round(fade*fps)/fps)
    if fade <= 1/fps + 1e-6:
        # Too short to make a meaningful crossfade: retain a safe hard playlist.
        fallback = RenderOptions(**{**opt.__dict__, 'crossfade': False})
        return build_visual_playlist(prepared, fallback, target, callback, cancel)

    inputs=[]
    for p in prepared:
        inputs += ['-i', str(p.resolve())]
    graph=[]
    body_labels=[]
    head_labels=[]
    tail_labels=[]
    for i,d in enumerate(durations):
        body_d=max(1/fps, d-2*fade)
        tail_start=max(fade, d-fade)
        graph.append(f'[{i}:v]fps={fps},format=yuv420p,split=3[b{i}][h{i}][t{i}]')
        graph.append(f'[b{i}]trim=start={fade:.6f}:duration={body_d:.6f},setpts=PTS-STARTPTS[body{i}]')
        graph.append(f'[h{i}]trim=start=0:duration={fade:.6f},setpts=PTS-STARTPTS[head{i}]')
        graph.append(f'[t{i}]trim=start={tail_start:.6f}:duration={fade:.6f},setpts=PTS-STARTPTS[tail{i}]')
        body_labels.append(f'[body{i}]'); head_labels.append(f'[head{i}]'); tail_labels.append(f'[tail{i}]')
    transition_labels=[]
    for i in range(len(prepared)):
        j=(i+1)%len(prepared)
        graph.append(
            f'[tail{i}][head{j}]blend=all_expr='
            f"'A*(1-min(1,T/{fade:.6f}))+B*min(1,T/{fade:.6f})',"
            f'trim=duration={fade:.6f},setpts=PTS-STARTPTS[tr{i}]'
        )
        transition_labels.append(f'[tr{i}]')
    order=[]
    for i in range(len(prepared)):
        order.extend([body_labels[i], transition_labels[i]])
    graph.append(''.join(order)+f'concat=n={len(order)}:v=1:a=0,fps={fps},format=yuv420p[v]')
    cycle_duration=sum(max(1/fps,d-2*fade) for d in durations)+len(prepared)*fade
    profile = {"fast": ("ultrafast", "23"), "balanced": ("veryfast", "20"), "high": ("medium", "18")}.get(opt.quality, ("veryfast", "20"))
    cmd=[ffmpeg_path(),'-y',*inputs,'-filter_complex',';'.join(graph),'-map','[v]','-an',
         '-t',f'{cycle_duration:.6f}','-r',str(fps),'-c:v','libx264','-preset',profile[0],'-crf',profile[1]]
    if opt.resolution == '4K':
        cmd += ['-threads','2']
    cmd += ['-pix_fmt','yuv420p','-movflags','+faststart',str(target)]
    run_ffmpeg(cmd,cycle_duration,f'Crossfade {len(prepared)} visual · {fade:.2f}s',callback,cancel)
    if not target.exists() or target.stat().st_size < 1024:
        raise RuntimeError('Không tạo được playlist crossfade')
    return target

def _wrap_lyric_text(text: str, font, max_width: int) -> list[str]:
    text=text.replace('\\N','\n')
    draw=ImageDraw.Draw(Image.new('RGBA',(8,8),(0,0,0,0)))
    rows=[]
    for para in text.splitlines() or ['']:
        words=para.split()
        if not words:
            rows.append(''); continue
        line=words[0]
        for word in words[1:]:
            candidate=line+' '+word
            box=draw.textbbox((0,0),candidate,font=font,stroke_width=2)
            if box[2]-box[0] <= max_width:
                line=candidate
            else:
                rows.append(line); line=word
        rows.append(line)
    return rows


def _make_lyric_card(text: str, opt: RenderOptions, size: tuple[int,int], target: Path) -> tuple[int,int]:
    w,h=size
    scale=w/(BASE_W if opt.aspect_ratio == '16:9' else 1080)
    font=selected_font(max(18,round(opt.lyrics_size*scale)), opt.lyrics_font)
    rows=_wrap_lyric_text(text,font,round(w*.72))
    draw=ImageDraw.Draw(Image.new('RGBA',(8,8),(0,0,0,0)))
    style=opt.lyrics_style or ('Royal Gold' if opt.lyrics_gold else 'Classic White')
    if opt.lyrics_gold and style=='Classic White': style='Royal Gold'
    stroke=max(1,round((5 if style=='Bold Outline' else 4 if style in {'Royal Gold','Neon Cyan'} else 2 if style=='Minimal' else 3)*scale))
    spacing=max(4,round(8*scale))
    boxes=[draw.textbbox((0,0),r or ' ',font=font,stroke_width=stroke) for r in rows]
    widths=[b[2]-b[0] for b in boxes]; heights=[b[3]-b[1] for b in boxes]
    pad=round((62 if style=='Subtitle Box' else 48)*scale)
    iw=max(16,max(widths)+pad); ih=max(16,sum(heights)+spacing*max(0,len(rows)-1)+round(34*scale))
    im=Image.new('RGBA',(iw,ih),(0,0,0,0)); d=ImageDraw.Draw(im)
    if style=='Subtitle Box':
        d.rounded_rectangle((0,0,iw-1,ih-1),radius=max(6,round(14*scale)),fill=(0,0,0,160))
    y=round(17*scale)
    fill_map={'Royal Gold':(255,215,0,255),'Neon Cyan':(0,245,255,255)}
    fill=fill_map.get(style,(255,255,255,255))
    stroke_fill=(18,8,28,245) if style=='Neon Cyan' else (6,8,12,235)
    for row,bw,bh in zip(rows,widths,heights):
        x=(iw-bw)//2
        d.text((x,y),row,font=font,fill=fill,stroke_width=stroke,stroke_fill=stroke_fill)
        y += bh+spacing
    im.save(target)
    x=round(opt.lyrics_x*w-iw/2); y=round(opt.lyrics_y*h-ih/2)
    return x,y


def _render_track_png_lyrics(track: Path, prepared: Path, dest: Path, opt: RenderOptions,
                             duration: float, overlay: Path, td: Path,
                             callback: Progress | None, cancel: threading.Event | None) -> None:
    """Portable lyric fallback that requires only FFmpeg overlay; no libass dependency."""
    fps=int(opt.fps); w,h=output_dimensions(opt)
    lyric_path=find_lyrics(track,opt.lyrics_dir)
    lines=parse_lyrics(lyric_path,duration)
    image_inputs=[]; placements=[]
    for i,line in enumerate(lines):
        card=td/f'lyric_{i:04d}.png'
        x,y=_make_lyric_card(line.text,opt,(w,h),card)
        image_inputs += ['-loop','1','-framerate',str(fps),'-i',str(card.resolve())]
        placements.append((3+i,x,y,line.start,line.end))
    filters=[f'[0:v]fps={fps},format=yuv420p[bg]']
    caps=ffmpeg_capabilities()
    filters += visualizer_filter_chain(opt,fps,w,h,caps,'[1:a]','[bg]','[visual]')
    filters.append('[visual][2:v]overlay=0:0:eof_action=pass,format=yuv420p[layer0]')
    prev='layer0'
    for n,(idx,x,y,start,end) in enumerate(placements,1):
        out=f'layer{n}'
        filters.append(f'[{prev}][{idx}:v]overlay=x={x}:y={y}:enable=\'between(t,{start:.3f},{end:.3f})\':eof_action=pass[{out}]')
        prev=out
    filters.append(f'[{prev}]format=yuv420p[outv]')
    profile={"fast":("ultrafast","23"),"balanced":("veryfast","20"),"high":("medium","18")}.get(opt.quality,("veryfast","20"))
    cmd=[ffmpeg_path(),'-y','-stream_loop','-1','-i',str(prepared.resolve()),'-i',str(track.resolve()),'-loop','1','-framerate',str(fps),'-i',str(overlay.resolve()),*image_inputs,
         '-filter_complex',';'.join(filters),'-map','[outv]','-map','1:a:0','-t',f'{duration:.4f}','-r',str(fps),'-c:v','libx264','-preset',profile[0],'-crf',profile[1],'-pix_fmt','yuv420p','-c:a','aac','-b:a','256k','-movflags','+faststart',str(dest.resolve())]
    if opt.resolution=='4K': cmd[-1:-1]=['-threads','2']
    run_ffmpeg(cmd,duration,track.name,callback,cancel,cwd=td)


def render_track(track: Path, prepared: Path, dest: Path, opt: RenderOptions,
                 callback: Progress | None = None, cancel: threading.Event | None = None) -> None:
    ensure_render_capabilities()
    duration, desc = ffmpeg_info(track)
    if "Audio:" not in desc:
        raise ValueError(f"Không phát hiện audio stream trong {track.name}")
    fps = int(opt.fps)
    w, h = output_dimensions(opt)
    caps=ffmpeg_capabilities()
    with tempfile.TemporaryDirectory(prefix="haybros_overlay_") as td_raw:
        td=Path(td_raw)
        overlay = td / "overlay.png"
        render_overlay(track, opt.logo, opt.display_title, overlay, opt)
        # If libass is unavailable, lyrics still render through portable PNG cards.
        if opt.lyrics_enabled and (opt.motion_style != 'classic' or opt.typography_preset != 'original') and not caps.get('ass'):
            raise RuntimeError('Chế độ Motion cần FFmpeg có libass; cài FFmpeg đầy đủ để dùng các phong cách.')
        if opt.lyrics_enabled and not caps.get('ass'):
            _render_track_png_lyrics(track,prepared,dest,opt,duration,overlay,td,callback,cancel)
            check_output(dest,duration)
            return
        filters = [f"[0:v]fps={fps},format=yuv420p[bg]"]
        filters += visualizer_filter_chain(opt,fps,w,h,caps,'[1:a]','[bg]','[visual]')
        filters.append("[visual][2:v]overlay=0:0:eof_action=pass,format=yuv420p[composed]")
        if opt.lyrics_enabled:
            lyric_path=find_lyrics(track,opt.lyrics_dir)
            lines=parse_lyrics(lyric_path,duration)
            if opt.motion_style == 'classic' and opt.typography_preset == 'original':
                write_ass(td/"lyrics.ass",lines,opt.lyrics_x,opt.lyrics_y,opt.lyrics_size,opt.lyrics_gold,play_res=logical_canvas_dimensions(opt),font_name=opt.lyrics_font,style_name=opt.lyrics_style)
            else:
                from .motion import write_motion_ass
                scene_plan = None
                if opt.motion_style == 'creative':
                    from .creative import read_scene_plan
                    creative_file = lyric_path.with_name(track.stem + '.hay-scenes.json')
                    if creative_file.is_file():
                        scene_plan = read_scene_plan(creative_file, lines)
                write_motion_ass(td/"lyrics.ass",lines,opt,play_res=logical_canvas_dimensions(opt),scene_plan=scene_plan)
            filters.append("[composed]ass=filename=lyrics.ass,format=yuv420p[outv]")
        else:
            filters.append("[composed]null[outv]")
        profile = {"fast": ("ultrafast", "23"), "balanced": ("veryfast", "20"), "high": ("medium", "18")}.get(opt.quality, ("veryfast", "20"))
        cmd = [ffmpeg_path(), "-y", "-stream_loop", "-1", "-i", str(prepared.resolve()),
               "-i", str(track.resolve()), "-loop", "1", "-framerate", str(fps), "-i", str(overlay.resolve()),
               "-filter_complex", ";".join(filters), "-map", "[outv]", "-map", "1:a:0",
               "-t", f"{duration:.4f}", "-r", str(fps), "-c:v", "libx264", "-preset", profile[0], "-crf", profile[1]]
        if opt.resolution == "4K": cmd += ["-threads", "2"]
        cmd += ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", str(dest.resolve())]
        run_ffmpeg(cmd, duration, track.name, callback, cancel, cwd=td)
    check_output(dest, duration)

def check_output(path: Path, duration: float) -> None:
    if not path.exists() or path.stat().st_size < 10000:
        raise RuntimeError("MP4 không tồn tại hoặc file quá nhỏ")
    actual, desc = ffmpeg_info(path)
    if "Video:" not in desc or "Audio:" not in desc:
        raise RuntimeError("MP4 bị thiếu video hoặc audio")
    if abs(actual-duration) > max(0.6, duration*.01):
        raise RuntimeError(f"MP4 lệch thời lượng: {actual:.2f}s vs {duration:.2f}s")


def batch_render(tracks: list[Path], opt: RenderOptions,
                 callback: Progress | None = None, cancel: threading.Event | None = None) -> list[tuple[str, str]]:
    ensure_render_capabilities()
    validate_files(tracks, opt)
    statuses: list[tuple[str, str]] = []
    visuals=visual_files(opt)
    if callback:
        callback("Chuẩn bị", 0, "start")
    with tempfile.TemporaryDirectory(prefix="haybros_batch_") as temp:
        temp_path=Path(temp)
        prepared=prepare_visuals(visuals,opt,temp_path,callback,cancel)
        playlist=None
        if opt.visual_mode == "playlist":
            playlist=build_visual_playlist(prepared,opt,temp_path/'visual_playlist.mp4',callback,cancel)
        for i, track in enumerate(tracks):
            if cancel and cancel.is_set():
                raise Cancelled("Đã dừng toàn bộ hàng đợi")
            visual_source = playlist if playlist is not None else prepared[i % len(prepared)]
            dest = unique_output(opt.output, track.stem)
            try:
                if callback:
                    callback(f"[{i+1}/{len(tracks)}] {track.name}", 0, "start")
                render_track(track, visual_source, dest, opt, callback, cancel)
                statuses.append((track.name, str(dest)))
            except Cancelled:
                dest.unlink(missing_ok=True)
                raise
            except Exception as exc:
                dest.unlink(missing_ok=True)
                statuses.append((track.name, f"LỖI: {exc}"))
                if callback:
                    callback(track.name, 0, f"LỖI: {exc}")
    report = opt.output / 'HAYBros_render_report.csv'
    try:
        with report.open('w',newline='',encoding='utf-8-sig') as fh:
            writer=csv.writer(fh)
            writer.writerow(['music','status','file_or_error'])
            for track_name, status in statuses:
                writer.writerow([track_name,'ERROR' if status.startswith('LỖI') else 'OK',status])
    except OSError:
        pass
    return statuses
