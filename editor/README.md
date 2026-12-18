HAY AI Editor v3.36 · Apple Silicon · 17/11/2026

DI CHUYỂN / THU PHÓNG CẢ CỤM LYRICS
Bản cũ thu nhỏ font nhưng vẫn giữ nhiều khoảng cách bố cục, nên chữ có thể còn nằm lên ca sĩ. Bản này thêm transform riêng sau khi dàn chữ: cả nhóm dòng, chữ nhấn, chữ ngữ cảnh và khoảng cách cùng thu/phóng và di chuyển. Nền video và lớp phủ đen giữ thông số riêng.

CÁCH DÙNG
1. Mở lại dự án có footage gốc và lyrics. Đặt playhead vào đoạn có lời. Bấm Kéo lyrics ngay trên preview hoặc Bố trí lyrics ở thanh trái.
2. Preview mở rộng. Kéo bên trong khung xanh để di chuyển cả cụm; kéo bốn góc để thu/phóng đúng tỷ lệ. Tắt Kéo lyrics để hiện lại bảng lời.
3. Tab Cụm lyrics có Thu/phóng cả cụm10–300%, Dịch ngang/dọc theo phần trăm khung hình. Thông số cụm áp dụng toàn bài; font, màu và cỡ chữ riêng từng câu vẫn chỉnh ở Font & mẫu chữ30–160%.
4. Vùng trái / Vùng phải / Chân hình thu gọn tất cả các câu vào vùng chọn, kể cả câu dài về sau. Sau đó kéo chỉnh theo bố cục của bạn.
5. Phím mũi tên dịch1px; Shift dịch10px. Khi preview có focus, Cmd-Z / Cmd-Shift-Z hoặc Hoàn tác / Làm lại ở tab Cụm lyrics. Bắt đầu thao tác sẽ dừng playback để chỉnh chính xác.
6. Lưu dự án giữ vị trí và thu/phóng. Tạo preview mới, duyệt rồi xuất. Khung xanh / tay nắm chỉ để thao tác, không ghi vào MP4.

ÁP DỤNG
Cinematic Lyrics dùng transform lên các tile chữ; khoảng cách và glyph cùng thay đổi, không dàn lại dòng chỉ vì kéo vị trí. Font được dựng ở độ phân giải xuất. Chorus Impact áp dụng cùng transform lên chữ chính, chữ lân cận, chữ ghost và cả hai đầu chuyển động ASS; nền đỏ/đen giữ riêng. Khi không đổi transform, frame mặc định giữ như3.35.
Khung chọn bao trọn câu hoàn chỉnh để không nhảy kích thước khi các từ xuất hiện. Ở Chorus Impact, khung thao tác đại diện cho cả cảnh chữ động. Bố cục chữ3.35 cũ mở với transform mặc định; dự án có thông số cụm mới cần mở bằng3.36 để dùng phần mới.
Chữ đã ghi sẵn trong MP4 không còn là lớp lyrics rời. Để sửa vị trí chữ của file preview tham khảo, dùng lại dự án / footage gốc rồi xuất mới.

GIỮ TÍNH NĂNG
Hai track footage, trim/split/speed/crop/fit/opacity/fade, undo/redo, Cinematic bản cũ, Chorus Impact, lớp phủ đen độc lập, auto lyrics Việt/Anh, LRC/SRT,1080p/2K/4K và nút mở thư mục. Giữ bản sửa FFmpeg7 xuất60fps dừng40% từ3.35. Không có dependency hay model mới cho kéo/thu phóng; bộ runtime gọn3.35 được dùng lại.

KIỂM THỬ
333 regression và51 kiểm tra tính năng cũ đã qua,6 bài cũ/optional bỏ qua như trước.12 kiểm tra transform/pixel mới và6 kiểm tra Impact đã qua: frame mặc định giống3.35, dịch đồng nhất, thu nhỏ cả khoảng cách dòng, giữ nguyên lớp phủ và timing, canvas4K ở ba tỷ lệ.
GUI Qt đã kéo thân, kéo góc giữ góc đối diện, undo/redo, nudge1/10px, fit cả bài, save/load và mở dự án cũ. Xuất MP4 preview và full1080p thật, so pixel với compositor chung. Chuột được kiểm tra đúng offset video khi có letterbox ở ngang/dọc/vuông. Tìm và sửa trường hợp thiếu khung chọn ở lyrics có timing từng từ kèm khoảng nghỉ cuối câu.
Kiểm thử chạy Linux CPU/offscreen với FFmpeg7.1; chưa chạy app native trên Mac và chưa thử loa/macOS Finder. Gói chưa ký Developer ID/notarization.

CÀI ĐẶT
Đóng app cũ, giải nén ZIP, kéo HAY AI Editor.app vào Applications và chọn Replace nếu cập nhật. Mở3.36, mở lại dự án / footage gốc, chọn Bố trí lyrics. Môi trường AI đã cài trước vẫn được giữ. Không cần mở source code. Hướng dẫn nằm trong Trợ giúp > Di chuyển / thu phóng cả cụm lyrics.
