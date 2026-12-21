# Nhạc và lời cần bổ sung

## Ưu tiên hiện tại sau đợt 10 bài

1. Để đo trên nhạc chưa từng chấm, ưu tiên thêm ít nhất một bài Việt và một bài Anh mới. Mỗi bài cần một bản WAV, MP3 hoặc video, kèm lời cùng tên đã nghe kiểm tra. Nếu có LRC với mốc đầu câu chính xác thì có thể chấm lời và thời gian riêng.
2. Với hai bài giữ riêng đã có trên máy, chỉ cần bổ sung LRC đã nghe duyệt. Kiểm tra đoạn lặp, giọng bè và chỗ đổi lời. Có trang ghi mốc trống trong báo cáo riêng ở runs/batch10/BAO_CAO.md.
3. Với hai cặp tiếng Anh bị cách ly, có thể gửi lời đúng bản phối hoặc sửa trên trang nghe nháp. Không cần gửi lại âm thanh nếu giữ nguyên bản thu.

## Danh sách ban đầu và nhu cầu dài hạn

| Ưu tiên | Bản ghi | Đã có trên máy | Cần bổ sung |
|---|---|---|---|
| 1 | Liệu Rằng Người Đó – FG Remix | WAV 3 phút 21 giây | Xác nhận ca sĩ, phần lời và đoạn lặp của bản FG so với bản tham khảo đã tìm được. LRC cũ có câu quảng bá. |
| 2 | Túp Lều Lý Tưởng – AM Remix | WAV 4 phút 58 giây | Lời bản có giọng, tên ca sĩ và mốc câu. LRC cũ cũng có câu quảng bá. |
| 3 | Lukas Graham – 7 Years | MP3 3 phút 54 giây và LRC | Xác nhận lời, câu lặp và thời điểm bắt đầu từng câu trong đúng bản này. |
| 4 | Bài mới tiếng Việt và tiếng Anh | Chưa có bộ đã duyệt | Đợt thử đề xuất 20 bài Việt và 10 bài Anh để phát triển, thêm 5 bài Việt và 5 bài Anh giữ riêng để kiểm tra. |

Số lượng trên là đề xuất khởi đầu. Không có số bài cố định bảo đảm đúng 100%. Chọn nhiều giọng, có cả bản phòng thu, remix, song ca và đoạn nhạc dài. Giữ mọi bản phối của cùng bài trong cùng một nhóm. Đừng gửi lại các tệp âm thanh đã có nếu đúng bản.

Mỗi bài đặt hai tệp cùng tên, ví dụ `Ca sĩ - Tên bài (FG Remix).wav` và `Ca sĩ - Tên bài (FG Remix).lrc`. Dùng MP4 hoặc MP3 cũng được. Ưu tiên LRC UTF-8 đã nghe kiểm tra. TXT mỗi câu một dòng cũng dùng được để căn lời. Ghi đủ các đoạn lặp, giữ dấu tiếng Việt, bỏ nhãn điệp khúc, quảng bá, hợp âm và dòng hướng dẫn. Nếu có giọng tách riêng, gửi thêm kèm bản phối. Ghi rõ tiếng Việt, tiếng Anh hoặc song ngữ và bản nào được phép dùng huấn luyện.

Để đo thời gian, cần mốc đầu câu do người nghe xác nhận. Để đo nhận diện, cần lời độc lập với đầu ra của mô hình. Không dùng bản xuất tự động chưa duyệt làm đáp án.

## Thư mục tiếp nhận trên máy

- Đợt kiểm tra đầu tiên đặt 5 bài Việt vào `NHAC BO SUNG/Kiem tra/vi` và 5 bài Anh vào `NHAC BO SUNG/Kiem tra/en`. Mỗi bài cần một tệp âm thanh hoặc video và một tệp LRC hoặc TXT có cùng tên gốc.
- Nhạc được phép huấn luyện đặt riêng trong `NHAC BO SUNG/Huan luyen/vi` hoặc `NHAC BO SUNG/Huan luyen/en`. Không dùng bài kiểm tra hoặc bản phối khác của cùng bài để huấn luyện.
- Dữ liệu này được loại khỏi Git. Không cần cung cấp đồng thời cả video và audio.

## Bổ sung sau đợt 5 bài Việt và 5 bài Anh

- Ưu tiên sửa hai cặp tiếng Anh đang bị cách ly. Tên bài ghi trong runs/batch10/BAO_CAO.md trên máy. Chỉ cần thay bản thu hoặc lời để hai tệp cùng phiên bản.
- Để chấm thời gian, ưu tiên LRC có mốc đầu câu đã nghe kiểm tra cho hai bài giữ riêng. Nếu chỉ có TXT hoặc Word vẫn có thể đánh giá lời.
- Để kiểm tra phiên bản tiếp theo sau khi đã xem kết quả, cần thêm bài chưa dùng trong các lượt trước. Ưu tiên mỗi ngôn ngữ ít nhất một bản thu kèm lời chính xác. Chỉ cần một trong WAV, MP3 hoặc video cho mỗi bài.

## Sau khi đối chiếu hai cặp lệch lời

Đã có bản nháp để nghe duyệt trên máy cho cả hai cặp. Có thể dùng trang review-recheck.html trong thư mục từng bản ghi, sửa và lưu LRC. Không cần gửi lại WAV nếu đúng bản phối đang dùng. Với bài ghép, giữ đủ hai phần và khoảng nhạc giữa bài. Hai bài kiểm tra vẫn cần LRC có mốc người nghe xác nhận độc lập.

## Đợt kiểm tra tiếp theo

Có thể gửi từng cặp WAV, MP3 hoặc MP4 và Word cùng tên, kể cả dạng .lrs.docx đang dùng. Ưu tiên bài mới có lời đã đối chiếu từng câu và đoạn lặp. LRC đã nghe duyệt cho phép chấm cả thời gian. Khi chỉ có Word, mỗi câu hát nên đặt trên một dòng. Không dùng bản lời tự nhận diện chưa duyệt làm đáp án. Xem các khoảng cần nghe lại trong báo cáo riêng ở runs/batch10/BAO_CAO.md.
