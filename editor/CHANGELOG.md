## v3.36 · 2026-11-17

- Kéo cả cụm lyrics trên preview, kéo bốn góc thu/phóng cả khoảng cách dòng.
- Global X/Y/scale, nudge, undo/redo, fit cả bài vào trái/phải/chân hình và lưu dự án.
- Cinematic / Chorus Impact cùng dùng transform, giữ riêng footage và lớp phủ.

## v3.35 · 2026-11-16

- Sửa FFmpeg7 rawvideo mặc định25fps khiến xuất footage60fps dừng40%.
- Sửa trim/EOF/đếm khung, báo decoder error, giới hạn playhead.
- Tối ưu dựng chữ giữ nguyên pixel; giảm runtime38.4MB bằng bỏ thành phần không dùng.

## v3.34 · 2026-11-16

- Thư viện nhiều footage, V1/V2, trim/split, tốc độ, transform, undo/redo và lưu dự án.
- Phủ nền đen độc lập, bật/tắt và kéo trực tiếp trên preview.
- Cỡ chữ 30–160%; giữ 1080p/2K/4K, Cinematic và ASR v3.33.

## v3.19
- Audio-specific edited lyrics + visual sidecars, collision-resistant names.
- Atomic backups of editable LRC/visual state.
- Stale preview cannot be approved; refresh on style/placement edits.
- All v3.18 tools and both workflows retained.

# HAYBros Auto Editor 3.4

- Added editable **per-track on-video title**. Select an audio file and type any display title; the original filename is only the fallback.
- Added **Lyrics Manager** with an in-app LRC/SRT editor so generated files can be reviewed and corrected before render.
- Added a clear **Open Lyrics Folder** workflow and current-track lyric file status.
- Added optional **ASR promo/hallucination filter** for common false phrases such as “subscribe”, “thanks for watching”, channel promos, and subtitle credits.
- The promo filter is enabled by default for newly generated AI lyrics and can be disabled in the UI.
- Existing LRC/SRT files are never silently rewritten: edit them in Lyrics Manager or regenerate them with the filter enabled.
- Kept Smart Lyrics Vocal Focus, exact TXT timing, 9:16/16:9, 1080p/2K/4K, 30/60 FPS, 6-visual loop/crossfade, and audio visualizer controls.

## 3.5 — Lyrics Motion Local (test)
- Add four selectable lyric motion modes via separate `haybros/motion.py` module.
- Add image still as visual input via existing FFmpeg prepare_visual pipeline.
- Preserve classic renderer by default and retain 3.4 audio/AI/visualizer functionality.
- Motion options stored in v8 portable presets, backward-compatible with presets v2–v7.
- 18 unit/regression tests and 5 short end-to-end rendered videos tested on Linux.

## 3.6 — Local Typography Library + Dual Format Test
- Nâng cấp ngay trên v3.5: 14 kiểu chữ mới + Original, độc lập với 4 engine chuyển động.
- Tự căn chữ theo 16:9/9:16; có vị trí tùy chọn, màu chữ và màu nhấn riêng, font tự chọn.
- Xem mẫu chữ tĩnh trong Settings, giữ nguyên giao diện preview cũ và luồng render.
- Preset JSON v9, đọc được preset 2–9; classic + Original giữ bộ render cũ.
- Không dùng API bên ngoài trong quá trình render.

## 3.7 — Creative Motion + No Audio Filename Overlay
- Add Creative Motion scenes and user-approved storyboard editing.
- Hide audio filename overlay by default; only explicit custom titles can appear.
- Preserve all existing lyrics/visual settings; 184 automated tests passed.

## v3.8 (2026-11-05) — HAY AI Visual Designer (local test)

- Integrated an in-app Visual Designer dialog instead of a new application.
- Added local graphic scene planner, five consistent art palettes, thirteen motifs, editable separate RGBA assets.
- Added timeline-aligned animated layered background reel and import into existing Editor.
- Optional, strictly local GGUF concept inference and optional local Diffusers background generation. Weights are not bundled; paths must exist on disk.
- Retained v3.7 title-off policy and classic/kinetic/cinematic/motion/TikTok/creative modes; regression tests passed.
- See RELEASE_NOTES_3.8.md for limitations and end-to-end test instructions.

## 3.10 · M05 Typography Lab
- 8 native typographic behavior modes, per-scene editor, approved-scene protection, 16:9/9:16 preview/render.
- Old v3.9 flows unchanged, no cloud APIs.

## 3.11 · Polished M05 Typography (Independent Module QA)
- Tạo `typography_m05_polished.py`, 8 kiểu layout riêng cho 16:9 và 9:16.
- Sửa vấn đề chữ quá bé, chữ lặp khi elastic, occlusion che khuất cả câu và mask không thực sự animate.
- 266/266 tests passed; end-to-end 16-sec 16:9 and 9:16 audio video passes.
- Chưa thay đổi audio pipeline và non-M05 renderer.
