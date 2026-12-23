# HAY AI Editor · Kết quả nhận diện lời

## Cập nhật mới nhất · Tách nhận diện theo ngôn ngữ

Hai bộ dùng chung trọng số Large V3 với cách xử lý khác nhau. **Nhạc Việt** ưu tiên giọng nhỏ và đối chiếu điệp khúc. **Nhạc tiếng Anh** thêm lượt nghe các đoạn chồng nhau. Chọn **Tự chọn · Việt / Anh** để máy tự xác định một ngôn ngữ cho cả bài. Xem [hướng dẫn chạy](README.md).

Khi chỉ định ngôn ngữ, điểm 1 − WER trên hai bài giữ riêng đạt **72,83%** so với 72,34% trước đó. Bài Anh đạt 81,54%, giảm 5 lỗi. Bài Việt đạt 65,86%, tăng 1 lỗi. Chưa có bộ kiểm tra mới đã nghe duyệt. Chi tiết ở lần 28.

## Tổng kết trước khi tách bộ nhận diện

Đã dùng 4 bài để huấn luyện và 2 bài để xác thực. Hai bài giữ riêng đạt **72,34% theo 1 − WER** với Large V3 gốc, beam 1 và nghe lại có tách khoảng lặng. Bài Anh đạt 80,17%, bài Việt đạt 66,08%. Còn 226 phép sửa trên 817 đơn vị. Hai cặp khác được cách ly vì lời và bản thu có dấu hiệu khác phiên bản. Chưa đạt 100% và chưa có bộ kiểm tra mới đã nghe duyệt.

Mốc đầu câu của hai bài giữ riêng chưa được xác nhận. Khi kiểm tra cấu hình mới trên 7 Years bằng cùng kết quả nhận diện đầu và LRC phát triển, 42/48 câu đạt sai số tối đa 0,5 giây. Điểm lời trên bài đó là 93,64%. Đã xác minh cả bốn tệp xuất khớp từng byte với Large V3 ở lần 21. Bài này không tham gia điểm gộp.

Xem [nhu cầu bổ sung](CAN_CUNG_CAP.md) và [hướng dẫn sử dụng](README.md). Chi tiết các lượt chạy được lưu theo thứ tự thời gian bên dưới.

## Thử nghiệm ban đầu ngày 18/12/2026

Các liên kết tới runs/ chỉ mở được trên máy đã xử lý nhạc. Tệp âm thanh và lời không được đóng gói trong Git.

Máy Apple Silicon 16 GB, Demucs htdemucs, OpenAI Whisper medium trên CPU. Đây là phép đối chiếu với tệp LRC tìm được trên máy. Chưa có tập kiểm tra độc lập được người nghe duyệt.

## 7 Years

- Nhận diện toàn bài với đầu vào âm thanh, không cấp lời. Ngôn ngữ nhận được là en. 34 phép sửa trên 456 từ, WER 7,46%, CER 7,22%. Điểm 1 − WER là 92,54%.
- 30 trong 48 mốc đầu câu lệch tối đa 0,5 giây. So từ đầu từng câu tham khảo với mốc từ ASR khớp tương ứng, kể cả khi ASR ngắt câu khác. Tỷ lệ đạt 62,5%.
- Khi cung cấp LRC, bộ căn giữ đủ 48 câu, không có câu chồng thời gian. Vì mốc đầu câu đã được cung cấp, không tính bước này vào điểm nhận diện.
- [Kết quả độc lập](runs/65062ee873030164/blind/lyrics.srt) · [Karaoke theo LRC](runs/65062ee873030164/synced/lyrics.words.lrc) · [Chỉ số](runs/65062ee873030164/comparison.json)

## Liệu Rằng Người Đó – FG Remix

Đoạn đầu dài thiếu giọng làm lần tự phát hiện đầu tiên chọn tiếng Anh. Chạy lại bằng vi, sau đó thêm gợi ý theo tên bài và phát hiện ngôn ngữ từ vùng giọng mạnh cho chế độ auto. Lần thử vi ban đầu có lời từ giây 75,50. Chạy lại riêng vùng có năng lượng giọng lớn đã bổ sung 6 đoạn từ giây 53,65. Vẫn nghe nhầm chữ. LRC có quảng bá và thiếu nội dung nên WER đối chiếu thô 116,95% không phản ánh độ chính xác thực tế. WER có thể lớn hơn 100% do phép chèn. Không đưa vào huấn luyện.

[Bản nháp cần nghe lại](runs/e25e1eaa1d0aac36/blind/lyrics.srt) · [Cờ cảnh báo](runs/e25e1eaa1d0aac36/comparison.json)

## Các kiểm tra khác

- Túp Lều Lý Tưởng – AM Remix đã qua nhập và ghép lời. LRC chứa quảng bá. Kết quả chạy toàn bài được cập nhật ở lần 4.
- MP4 thử 12 giây đi qua tiến trình ASR của ứng dụng, xuất được LRC và SRT. Đã thử căn hai câu với cả LRC và TXT. Chưa kiểm tra tương tác toàn bộ giao diện.
- Sáu kiểm thử ban đầu đạt. Thử huấn luyện, tiếp tục checkpoint và nạp adapter bằng mô hình nhỏ khởi tạo ngẫu nhiên và dữ liệu giả trên CPU. Chưa huấn luyện dữ liệu thật, chưa chạy GPU. Không có bài nào tự động được duyệt vào manifest.

Xem [danh sách cần cung cấp](CAN_CUNG_CAP.md) để chuẩn bị tập phát triển và kiểm tra.

## Cập nhật lần 2

- Mục tiêu đã thống nhất là đúng 100% lời sau chuẩn hóa trên tập độc lập và đo thời gian riêng. Chưa đủ dữ liệu để xác nhận mục tiêu.
- Đã thêm kiểm tra khoảng lặng đầu từ bằng năng lượng giọng. Trên cùng LRC thử nghiệm của 7 Years, số mốc đầu câu đạt ±0,5 giây tăng từ 30 lên 31 trong 48 câu (64,58%). WER không đổi. Đây là dữ liệu phát triển.
- Đã bổ sung ghép lời cho bản phối khác, lưu riêng kết quả hỗ trợ và kết quả nhận diện độc lập. Đã tìm được bản lời tham khảo cho Liệu Rằng Người Đó, cần xác nhận phần được sử dụng và đoạn lặp của bản FG.
- 8 kiểm thử đạt, gồm giữ câu chưa khớp và điều chỉnh mốc đầu từ. Dữ liệu, lời bài hát và kết quả riêng chỉ được lưu ở máy.

## Cập nhật lần 3

- Đã ghép và căn từ cho 26 trong 29 câu đầu ra của Liệu Rằng Người Đó. Ba câu chưa khớp giữ bản nhận diện. Không có câu chồng thời gian. Số câu ghép được không phải độ chính xác.
- Đã tạo trang duyệt cục bộ có chuyển nguồn nghe, sửa chữ, sửa mốc, thêm câu và xuất LRC. Đã thử logic xuất bằng JavaScript với 29 và 48 dòng. Chưa kiểm tra phát âm thanh trực tiếp trong trình duyệt.
- Tìm kiếm thêm bằng tên bài đã bỏ hậu tố phối, giữ cờ phiên bản và nghệ sĩ thiếu. Tìm thấy lời một bản khác của Túp Lều Lý Tưởng trên LRCLIB. Không sử dụng mốc thời gian của bản đó làm nhãn.
- 10 kiểm thử tự động đạt. Mục tiêu WER bằng 0 cần tập kiểm tra độc lập.

## Cập nhật lần 4

Đã xử lý toàn bộ Túp Lều Lý Tưởng – AM Remix dài 4 phút 58 giây. Khi thử riêng đoạn 18–32 giây, nhận diện từ bản phối tạo câu quảng bá. Tách giọng và chọn lại cửa sổ giúp khôi phục bốn câu hát bắt đầu từ giây 18,82. Lọc theo mức năng lượng tương đối của giọng cũng loại hai cụm ngắn nghi là lời ảo ở giây 100 và 224.

Đối chiếu thô với LRC cũ, WER giảm từ 51,36% xuống 44,03%. Mốc đầu câu đạt ±0,5 giây tăng từ 28 lên 31 trong 50 câu. LRC cũ có quảng bá, nên chỉ dùng kết quả này để chẩn đoán. Đã ghép được 32 trong 43 câu đầu ra với lời tham khảo của bản thu khác. Mười một câu giữ lời nhận diện. Chưa xác nhận tính chính xác của lời ghép.

- [Nghe và sửa Túp Lều Lý Tưởng](runs/741182b07e21dbc9/review-assisted.html)
- [Nghe và sửa Liệu Rằng Người Đó](runs/e25e1eaa1d0aac36/review-assisted.html)
- [Nghe và sửa 7 Years](runs/65062ee873030164/review-synced.html)

Đã thêm bộ nhớ đệm theo câu khi chỉ một phần bản nhận diện thay đổi. 12 kiểm thử tự động đạt, gồm hai tình huống mới về đoạn nhạc nền và thử lại khi nhận ra câu quảng bá.

## Cập nhật lần 5

Đã tách thư mục đánh giá khỏi thư mục xử lý chính. Checkpoint LoRA mới giữ thông tin nhận dạng dữ liệu phát triển để phát hiện bài trùng ngay cả khi chuyển checkpoint sang máy không có manifest. Đã kiểm tra cả trường hợp hai tệp WAV khác byte nhưng chứa cùng âm thanh và trường hợp đoạn đã thay đổi sau khi xuất dữ liệu.

14 kiểm thử tự động đạt. Đã chạy lại toàn bộ chuỗi xử lý bằng Whisper small trên MP4 thử 12 giây trong thư mục đánh giá mới. Cả 26 từ và 3 mốc đầu câu đều khớp trong dung sai 0,5 giây. Đoạn này lấy từ 7 Years đã dùng để phát triển. Kết quả kiểm tra kỹ thuật này không chứng minh độ chính xác 100% trên tập độc lập. Tập huấn luyện và tập kiểm tra độc lập vẫn chưa có cặp bài được duyệt.

## Cập nhật lần 6

Bản Git đã bổ sung 58 tệp của Editor 3.36, gồm mã nguồn giao diện, bộ tích hợp nhận diện, cấu hình và tài nguyên đi kèm. Trình khởi chạy Mac có thể dùng môi trường Python dự án khi thiếu bộ cài cục bộ. Không đóng gói thư mục môi trường chạy, hồ sơ người dùng, âm thanh, lời bài hát hay trọng số. Đã kiểm tra biên dịch mã Python và cú pháp trình khởi chạy. Bản thử trên máy dùng Python đi kèm ứng dụng. Chưa kiểm tra GUI trên một máy Mac mới.

## Cập nhật lần 7

Nhận diện tự động tổng hợp xác suất từ tối đa ba đoạn giọng không chồng nhau. Tên tiếng Việt đóng vai trò gợi ý để tránh ép sai ngôn ngữ khi tên tệp khác tiếng hát. Whisper medium chọn đúng ngôn ngữ ở 9/9 đoạn trên 3 bài thử. Các mốc tính theo giây từ đầu bản thu.

| Bài | Mốc lấy mẫu | Kết quả |
|---|---|---|
| 7 Years | 165, 90, 60 | en |
| Liệu Rằng Người Đó | 105, 75, 45 | vi |
| Túp Lều Lý Tưởng | 150, 15, 180 | vi |

16 kiểm thử tự động đạt. Kết quả trên đo ngôn ngữ, không đo độ chính xác phiên âm. Vẫn cần bài độc lập đã duyệt trước khi kết luận về mục tiêu đúng 100% lời.

## Cập nhật lần 8

Đã khởi tạo cửa sổ chính từ bản clone của gói Git bằng Qt offscreen trên Mac, kích thước 1500 × 940. Đã tạo công cụ nhập danh sách kiểm tra Việt và Anh, kiểm tra thiếu lời, bản ghi trùng và LRC thiếu mốc. 17 kiểm thử đạt. Dữ liệu bổ sung chưa nằm trong bộ kiểm tra độc lập.

## Cập nhật lần 9

Đã nhập 10 cặp WAV và Word không có mốc thời gian. Hai cặp tiếng Anh không có câu nào đạt ngưỡng khớp nên đang được cách ly. Đã thêm bộ lọc lặp bất thường và nhận diện lại trên cửa sổ ngắn. Thử cập nhật LoRA trên Metal thành công, lưu được checkpoint. 19 kiểm thử đạt. Đây là báo cáo trước khi đo mô hình trên hai bài kiểm tra giữ riêng.

## Cập nhật lần 10 · Huấn luyện song ngữ

Đã tách giọng 10 bản ghi. Sau khi loại 2 cặp tiếng Anh không có câu đạt ngưỡng, 4 bài cung cấp 49 đoạn huấn luyện (482,9 giây) và 2 bài cung cấp 19 đoạn validation (135,7 giây). Hai bài còn lại được giữ nguyên để kiểm tra, mỗi ngôn ngữ một bài. Lời Word do người dùng cung cấp, mốc cắt được suy ra tự động và chưa nghe duyệt từng đoạn.

Whisper small với LoRA hạng 8 trên GPU Apple. WER trung bình theo đoạn validation giảm từ 43,42% xuống 42,44%. Hai tốc độ học 0,0001 và 0,00002 cho cùng mức tốt nhất. Theo thứ tự ưu tiên, chọn vòng 1 của lượt 0,0001. Cả hai lượt dừng sau vòng 3. Bản ghi kiểm tra không tham gia cập nhật trọng số hoặc chọn checkpoint. Đã chạy lại checkpoint được chọn và xác nhận kết quả trùng khớp.

| Tập kiểm tra nguyên bài | Đơn vị tham chiếu | WER small gốc | WER small + LoRA | CER gốc | CER LoRA |
|---|---:|---:|---:|---:|---:|
| Tiếng Anh | 363 | 33,33% | 32,51% | 93,26% | 91,89% |
| Tiếng Việt | 454 | 46,26% | 47,14% | 36,49% | 38,12% |
| Gộp | 817 | 40,51% | 40,64% | 61,61% | 61,91% |

Tổng số phép sửa tăng từ 331 lên 332. Điểm 1 − WER giảm từ 59,49% xuống 59,36%. Không có bài nào đúng toàn bộ. WER tính theo đơn vị tách bằng khoảng trắng sau chuẩn hóa, CER theo tổng ký tự không có khoảng trắng. Một âm bị lặp thành chuỗi 889 ký tự ở cả hai đầu ra tiếng Anh làm CER tăng mạnh. Đã bổ sung giới hạn lặp khi xuất phụ đề sau phép đo và giữ nguyên điểm thô đã ghi.

Chưa triển khai LoRA small làm mặc định. Không thể chấm mốc thời gian vì lời Word thiếu mốc người nghe xác nhận. 22 kiểm thử đạt. Đã thử lệnh infer --pilot với video mẫu và xuất đủ bốn tệp. Trọng số, bản thu, lời và đầu ra chi tiết chỉ lưu cục bộ.

## Cập nhật lần 11 · Whisper medium

Đã huấn luyện thêm một adapter LoRA hạng 8 với tốc độ học 0,00002 trên cùng 49 đoạn. Chọn vòng 4 theo WER trung bình trên 19 đoạn validation, giảm từ 27,89% xuống 27,33%. Hai bản ghi nguyên bài bên dưới không tham gia train hay chọn vòng. Đã xem điểm của small trên chính hai bản ghi này ở lần 10, nên đây là phép đo lại. Cần bài mới để xác nhận khả năng áp dụng cho nhạc khác.

| Bản thu | Số lỗi trước → sau | WER trước → sau | CER trước → sau | Điểm 1 − WER sau train |
|---|---:|---:|---:|---:|
| Anh | 69 → 69 | 19,01% → 19,01% | 13,65% → 13,65% | 80,99% |
| Việt | 175 → 173 | 38,55% → 38,11% | 32,57% → 32,30% | 61,89% |
| Gộp | 244 → 242 | 29,87% → 29,62% | 24,20% → 24,05% | **70,38%** |

Điểm gộp tăng từ 70,13% lên 70,38% trên 817 đơn vị sau chuẩn hóa. Mức tăng do tinh chỉnh là 2 phép sửa, tương đương khoảng 0,24 điểm phần trăm tính trước khi làm tròn. Phần lớn chênh lệch so với small đã có ở mô hình medium gốc. Thử nghiệm dùng cùng giọng tách, chỉ định ngôn ngữ, beam 1 và GPU Apple cho hai phiên bản. Không có bài nào đúng toàn bộ. Chưa đo được mốc thời gian do thiếu LRC chuẩn.

Giữ nguyên mô hình mặc định. Dùng cờ --pilot-backbone để thử medium đã tinh chỉnh. Đã xác minh cả hai adapter trên video mẫu và 23 kiểm thử tự động đạt. Có thể dùng trang review-document.html trên máy để đánh dấu thời gian từng câu từ Word mà không xem dự đoán. Các tệp đã đánh dấu cần được người nghe kiểm tra trước khi dùng.

## Cập nhật lần 12 · Đối chiếu hai cặp đã cách ly

Đã thử tra cứu theo tên bài và nghệ sĩ thay thế, so sánh với các đoạn giọng có sẵn rồi căn lại trên WAV cục bộ. Khi một kết quả có cả LRC lỗi và văn bản hợp lệ, bước tìm lời có thể dùng văn bản của cùng nguồn.

| Bản thu | Phần giọng nhận diện | Tương đồng văn bản | Đoạn dùng lời tham khảo | Đoạn giữ ASR |
|---|---:|---|---:|---:|
| Bản ghép | 2 | 80,69% và 72,01% | 50 | 8 |
| Bản còn lại | 1 | 77,11% | 62 | 6 |

Đã kiểm tra 126 đoạn xuất ra, không có thời lượng âm, đoạn chồng nhau hay mốc từ ngoài câu. Đã xuất cả hai trang nghe duyệt và bốn định dạng lời cho mỗi bản. 26 kiểm thử đạt. Các điểm trên đo mức khớp với kết quả nhận diện đã có, không đo độ chính xác trên tập độc lập. Cả hai bản vẫn cách ly, chưa thay đổi checkpoint hoặc số liệu ở lần 11.

## Cập nhật lần 13 · Thử mô hình trong HAY AI Editor

Đã thêm lựa chọn Medium + LoRA vào Nguồn & AI Lyrics khi có checkpoint medium khớp mã xác minh. Dùng Qt chạy ẩn với Python của bản sao ứng dụng trên máy để kiểm tra chọn mô hình, lưu và mở dự án, chạy tiến trình nhận diện tách riêng rồi đọc lại cả LRC và SRT bằng mã của trình biên tập.

| Trích đoạn validation | Thời lượng | Câu LRC | Câu SRT |
|---|---:|---:|---:|
| Tiếng Anh | 17 giây | 4 | 4 |
| Tiếng Việt | 18 giây | 5 | 5 |

Hai lần chạy đều đạt. Đây là kiểm tra đường đi của dữ liệu và khả năng đọc tệp, không chứng minh lời hoặc thời gian từng câu chính xác. Chưa thử kết xuất video hoàn chỉnh trong giao diện. Mô hình mặc định không đổi.

## Cập nhật lần 14 · So sánh cách giải mã trên validation

Giữ nguyên checkpoint Medium + LoRA, chạy toàn bộ hai bài validation gồm 900 đơn vị theo lời Word. Mỗi cấu hình dùng cùng bản tách giọng, ngôn ngữ và quy tắc chuẩn hóa. Đếm số phép sửa tối thiểu sau khi xuất dòng theo từ. Các bài này được dùng để chọn mô hình và điều chỉnh bộ lọc. Điểm dưới đây không thay thế kết quả kiểm tra ở lần 11.

| Cấu hình | WER Anh | WER Việt | Số phép sửa | WER gộp |
|---|---:|---:|---:|---:|
| Beam 1 trước và sau lọc bổ sung | 24,02% | 34,62% | 263 | 29,22% |
| Beam 5 trước lọc bổ sung | 32,31% | 35,29% | 304 | 33,78% |
| Beam 5 sau lọc bổ sung | 27,07% | 35,29% | 280 | 31,11% |

Bộ lọc phát hiện cụm lặp bất thường bị ngắt thành nhiều câu ngắn. Trên bài tiếng Anh với beam 5, lỗi chèn giảm từ 28 xuống 3, thay thế giảm từ 54 xuống 45, lỗi bỏ sót tăng từ 66 lên 76. Cần nghe lại các đoạn có tốc độ hát rất nhanh. Giữ beam 1 cho thử nghiệm Medium + LoRA. Không áp dụng mức cải thiện của beam 5 cho mô hình mặc định.

28 kiểm thử đạt. Đã chạy lại phép đo từ kết quả trung gian, kiểm tra manifest, mã âm thanh và checkpoint. Chưa có bản thu độc lập mới hoặc mốc thời gian đã nghe duyệt. Trên tập kiểm tra cũ, số liệu gần nhất vẫn là 70,38% theo 1 − WER. Chưa đạt mục tiêu 100%.

## Cập nhật lần 15 · Đối chiếu văn bản thực xuất

Đã chấm lại 8 tệp TXT có sẵn từ hai bài kiểm tra, hai kích thước Whisper và hai cấu hình có hoặc không có LoRA. Trên bài tiếng Anh, đầu ra TXT của small ít hơn 1 đơn vị so với lời nhận diện trong JSON, của medium ít hơn 2 đơn vị. Trên bài tiếng Việt cả bốn cặp trùng sau chuẩn hóa. Chưa kết luận nguyên nhân chênh lệch.

Medium + LoRA có 242 phép sửa ở dữ liệu ASR và 241 ở TXT trên 817 đơn vị tham chiếu. Điểm 1 − WER tương ứng 70,38% và 70,50%. Đây là cùng một lượt nhận diện. Phần chênh lệch do cách xuất không chứng minh mô hình đã cải thiện. Lệnh chấm pilot báo riêng export_wer, export_cer và cờ export_matches_asr cho từng bản ghi. Chưa có dữ liệu kiểm tra mới hay LRC được nghe duyệt để đo thời gian.

Kiểm tra tiếp trên cả bốn đầu ra tiếng Anh cho thấy chênh lệch xuất hiện khi dựng lại câu bằng danh sách từ có mốc. Sau bước này, nội dung chuẩn hóa trùng TXT ở cả bốn tệp. Chưa xác định được vì sao các từ có mốc khác nội dung câu do bộ nhận diện trả về. Đã lưu mã và báo cáo trước ngưỡng hạn mức 5%.

## Cập nhật lần 16 · Mốc hạn mức 5%

Đã kiểm tra từng đoạn của bốn đầu ra tiếng Anh. Cả bốn chênh lệch đều nằm ở đoạn nhận diện lại trong khoảng trống. Small có câu 2 đơn vị nhưng chỉ 1 đơn vị có mốc ở giây 38,46. Medium có 6 đơn vị nhưng chỉ 4 có mốc ở giây 90,74. Trong lyrics/audio.py, recover giới hạn danh sách từ theo cuối cửa sổ nhưng giữ nguyên văn bản toàn câu. Cần đồng bộ nội dung với các từ được giữ, lưu lại câu gốc để đối chiếu và thử lại. Điểm nhận diện 70,38% và điểm TXT 70,50% vẫn là số liệu trước khi sửa. Chưa có LRC chuẩn mới.

Đã sửa recover để văn bản nhận diện lại chỉ gồm các từ trong cửa sổ và lưu câu ban đầu ở decoder_text. Lệnh infer tính lại bước này khi gặp bộ nhớ đệm cũ. 29 kiểm thử đạt, gồm ca có từ nằm ngoài mốc kết thúc. Chưa đo lại toàn bài sau sửa. Các tệp kết quả thí nghiệm cũ vẫn được bảo toàn.

## Cập nhật lần 17 · Kiểm chứng sau sửa

Đã kiểm tra mã SHA-256 của checkpoint Medium + LoRA, giọng tách và lời tham chiếu. Dùng lại raw.json của cả hai bài kiểm tra nguyên vẹn, chạy lại từ bước nhận diện khoảng trống qua hiệu chỉnh thời gian, lọc lặp, chia câu và xuất tệp vào backbone/recovery-audit. Đã đối chiếu từng đơn vị sau chuẩn hóa giữa timed.json và TXT, cả hai bài đều trùng.

| Bản ghi | Phép sửa | WER | Điểm 1 − WER |
|---|---:|---:|---:|
| Anh | 68/363 | 18,73% | 81,27% |
| Việt | 173/454 | 38,11% | 61,89% |
| Gộp | 241/817 | 29,50% | 70,50% |

Điểm TXT không đổi so với lần 15. Đã khắc phục sự khác biệt giữa lời dùng để chấm và lời xuất. Không huấn luyện lại trọng số, không dùng bài mới và chưa có mốc thời gian độc lập.

Đã đọc lại 6 tệp LRC theo câu, LRC theo từ và SRT của hai bản thu sau sửa. Cả 6 trùng TXT sau chuẩn hóa, gồm 336 đơn vị Anh và 477 đơn vị Việt. Phép kiểm tra này chỉ xác minh nội dung xuất.

## Cập nhật lần 18 · Whisper Large V3 Turbo

Đã xác minh SHA-256 của trọng số Turbo và thử LoRA hạng 8 trên cùng 49 đoạn train. Qua 4 vòng với tốc độ học 0,00002, WER trung bình trên 19 đoạn validation giảm nhẹ từ 36,94% xuống 36,80%. Vòng 3 được chọn theo điểm thấp nhất đầu tiên.

| Validation nguyên bài, beam 1 | Số lỗi Anh / 458 | Số lỗi Việt / 442 | WER gộp |
|---|---:|---:|---:|
| Medium + LoRA lần 14 | 110 | 153 | 29,22% |
| Turbo gốc | 124 | 144 | 29,78% |
| Turbo + LoRA | 124 | 144 | 29,78% |

Turbo ít hơn 9 lỗi trên bài Việt và nhiều hơn 14 lỗi trên bài Anh so với lần đo Medium + LoRA trước đó. Không có cải thiện số lỗi nguyên bài sau tinh chỉnh Turbo. Mỗi ngôn ngữ chỉ có một bài validation nguyên vẹn. Không thay mô hình mặc định hoặc đưa các kết quả này vào điểm độc lập.

Bộ nạp theo vùng nhớ trên MPS giảm tổng số byte tham số Turbo từ 3.078,3 xuống 1.867,4 MiB. Hai lượt chạy trên đoạn Việt 18 giây và Anh 17 giây có cùng chuỗi từ và thời gian lần lượt 49 và 46 từ so với cách nạp chuẩn. Đặc trưng encoder trùng trong phép thử, điểm đầu ra decoder có sai số số học nhỏ. Chưa xác nhận tương đương cho mọi bản ghi. 32 kiểm thử đạt.

## Cập nhật lần 19 · Large V3 gốc và kiểm tra đầu ra

Đã tải Large V3 và đối chiếu mã SHA-256 với thư viện Whisper. Chạy trên GPU Apple với bộ nạp theo vùng nhớ, beam 1, cùng hai bản thu validation và giọng tách của các lượt trước.

| Validation nguyên bài | Phép sửa | WER | Điểm 1 − WER |
|---|---:|---:|---:|
| Anh | 95/458 | 20,74% | 79,26% |
| Việt | 111/442 | 25,11% | 74,89% |
| Tổng | 206/900 | 22,89% | 77,11% |

Đối chiếu với lần 14, Large V3 gốc giảm 57 phép sửa so với Medium + LoRA. Riêng trên bài Anh, xử lý lại vùng bỏ trống giảm từ 156 lỗi ban đầu còn 95. Kết quả dùng để chọn mô hình, chưa phải đánh giá độc lập.

Đã kiểm tra thứ tự thời gian và sự thống nhất giữa bốn định dạng của 7 bộ kết quả trên máy, gồm hai bản kiểm tra cũ, hai bản ghép lời cần xem lại và ba trích đoạn. 35 kiểm thử đạt. Đã lưu checkpoint Large V3 vòng đầu. Sẽ chọn phiên bản có ít lỗi nguyên bài validation hơn, khi hòa dùng mô hình gốc.

## Cập nhật lần 20 · Kết quả Large V3 trên hai bài giữ riêng

LoRA dừng sau 3 vòng. WER trung bình trên 19 đoạn validation giữ ở 35,20%. Cả 128 ma trận đầu ra LoRA trong checkpoint đã thay đổi so với giá trị khởi tạo bằng 0. Khi chấm hai bài validation nguyên vẹn, cả Large V3 gốc và Large V3 + LoRA có 206 phép sửa trên 900 đơn vị. Đã chốt Large V3 gốc, beam 1 theo quy tắc hòa trước khi chấm lại hai bài kiểm tra.

| Kiểm tra nguyên bài | Medium + LoRA lần 17 | Large V3 | Thay | Chèn | Bỏ sót | WER Large V3 | 1 − WER Large V3 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Anh | 68 lỗi | 72 lỗi | 25 | 10 | 37 | 19,83% | 80,17% |
| Việt | 173 lỗi | 159 lỗi | 42 | 59 | 58 | 35,02% | 64,98% |
| Tổng | 241 lỗi | 231 lỗi | 67 | 69 | 95 | 28,27% | **71,73%** |

Điểm gộp tăng khoảng 1,22 điểm phần trăm theo số liệu chưa làm tròn. Cải thiện đến từ việc đổi mô hình gốc và cấu hình nhận diện. Chưa thấy bằng chứng LoRA Large V3 cải thiện WER trên validation. Hai bài không tham gia huấn luyện và đã được chấm ở các lần trước. Chưa có bộ kiểm tra mới, chưa nghe duyệt mốc độc lập và chưa đạt 100%.

Đã đọc lại bốn tệp xuất cho từng bài, kiểm tra 34 câu Anh và 52 câu Việt. Thử từ giao diện Qt chạy ẩn với hai trích đoạn validation, lưu và mở lại dự án, xuất và đọc lại cả LRC và SRT với 5 câu Anh và 6 câu Việt. Chưa thay mặc định của ứng dụng.

Đã nhập riêng lẻ 10 cặp WAV và Word qua lệnh pair. Nội dung đọc trùng 10/10 bản tham chiếu đã lưu. Chạy lại không xử lý lại các cặp còn nguyên dữ liệu. Hai cặp sai phiên bản ban đầu vẫn cách ly. 38 kiểm thử đạt, pip check không báo thiếu hoặc xung đột thư viện.

## Cập nhật lần 21 · Nghe lỗi và đo thời gian riêng

Đã tạo trang nghe ngoại tuyến cho 40 đoạn lệch tiếng Anh và 49 đoạn lệch tiếng Việt của Large V3. Tổng số phép sửa khớp với kết quả chấm, lần lượt 72 và 159. Đã kiểm tra các khoảng phát nằm trong thời lượng của cả bản phối và giọng tách, kiểm tra cú pháp JavaScript và chạy 40 kiểm thử Python thành công. Cần người nghe xác định các đoạn lặp có thực sự được hát hay không.

Đọc lại TXT, hai loại LRC và SRT đã xuất khi nhận diện 7 Years từ âm thanh. Dùng cùng tệp LRC trên máy để so sánh. Bài này thuộc tập phát triển và các mốc tham chiếu chưa được người nghe duyệt.

| Mô hình | Số lỗi / 456 | 1 − WER | CER | Mốc trong ±0,5 giây | Trung vị sai số tuyệt đối | P90 sai số tuyệt đối |
|---|---:|---:|---:|---:|---:|---:|
| Medium sau chỉnh khoảng lặng | 34 | 92,54% | 7,22% | 31/48 | 0,40 giây | 0,80 giây |
| Large V3, beam 1 | 29 | 93,64% | 6,44% | 42/48 | 0,09 giây | 0,36 giây |

Cả hai ghép được 44 mốc từ đầu câu. Bốn mốc còn thiếu tính là trượt trong tỷ lệ đạt, không tham gia tính trung vị và P90. Hai bài kiểm tra từ Word vẫn chưa có mốc do người nghe xác nhận. Điểm lời gộp trên hai bài đó giữ ở 71,73%.

Đã khởi chạy một lượt LoRA khác với tốc độ học 0,0001, dự kiến so sánh beam 1 và 3 trên hai bài xác thực nguyên vẹn.

## Cập nhật lần 22 · Kiểm tra bài trùng trước khi chấm tập mới

Lệnh benchmark nhận --trial để dùng cấu hình đã chốt, kể cả khi mô hình gốc thắng LoRA. Trên máy đã lập danh sách loại trừ gồm 13 bản ghi cũ và 68 đoạn phát triển. Khi thử đưa lại từng cặp WAV và Word của đợt 10 bài, cả 10 bị từ chối trước khi gọi nhận diện. Kiểm thử riêng cũng phát hiện bản trùng tín hiệu PCM khi đã đổi tên và vỏ tệp. Chưa thể phát hiện mọi bản phối mới của cùng bài chỉ dựa trên âm thanh.

Đã bổ sung điểm theo từng ngôn ngữ, số câu có mốc và kiểm tra giới hạn thời lượng. 41 kiểm thử đạt. Chưa có thêm bản thu mới đã duyệt để tính điểm độc lập.

Lượt LoRA với tốc độ học 0,0001 dừng ở vòng 3. WER trung bình trên 19 đoạn xác thực lần lượt là 35,40%, 35,56% và 35,76% so với 35,20% ở bản gốc. Đang so sánh thêm trên hai bài xác thực nguyên vẹn.

## Cập nhật lần 23 · Huấn luyện LoRA và nghe lại đoạn giọng nhỏ

Đã hoàn thành thử nghiệm Large V3 với tốc độ học 0,0001. Dùng cùng 49 đoạn học, 19 đoạn xác thực và so sánh đầu ra trên hai bài xác thực nguyên vẹn. Bảng dưới ghi số phép sửa theo Word. Cả bốn cấu hình dùng cùng 900 đơn vị tham chiếu.

| Cấu hình | Anh / 458 | Việt / 442 | Tổng | WER |
|---|---:|---:|---:|---:|
| Gốc, beam 1 | 95 | 111 | 206 | 22,89% |
| LoRA, beam 1 | 95 | 111 | 206 | 22,89% |
| Gốc, beam 3 | 127 | 128 | 255 | 28,33% |
| LoRA, beam 3 | 127 | 130 | 257 | 28,56% |

Giữ bản gốc beam 1 khi hòa. Chưa có bằng chứng tốc độ học mới giúp giảm WER. Thử thay ngưỡng nghe lại từ 8 lên 12 rồi 14 dB đều có 206 lỗi. Với 14 dB, bài Việt giảm 11 lỗi bỏ sót nhưng tăng 11 lỗi thay chữ. Có một đoạn 11 từ bị dồn vào 0,02 giây. Cả hai cấu hình không được chọn.

Thử nghiệm large_pauses tách cửa sổ khi giọng nhỏ hơn mức sàn liên tục 3 giây và giới hạn vùng âm thanh phụ. Cụm có mốc bất thường biến mất, nhưng vẫn bỏ sót phần đầu bài Việt. Lỗi xác thực giảm còn 205 trên 900 (WER 22,78%) nhờ bớt một phép chèn ở bài Anh. Chốt cấu hình riêng trước khi chấm lại hai bài kiểm tra cũ.

44 kiểm thử Python đạt. Đã kiểm tra việc tiếp tục sau gián đoạn, thay đổi phiên bản nghe lại, tạo lại phụ đề thiếu, loại bộ nhớ đệm khi đổi ngôn ngữ hoặc hỏng dữ liệu, tách khoảng lặng và chỉ lưu cấu hình thử nghiệm mới khi giảm lỗi xác thực.

### Kết quả trên hai bài kiểm tra đã có

| Bài | Thay | Chèn | Bỏ sót | Lỗi / tham chiếu | 1 − WER | CER |
|---|---:|---:|---:|---:|---:|---:|
| Anh | 25 | 10 | 37 | 72 / 363 | 80,17% | 13,48% |
| Việt | 45 | 59 | 50 | 154 / 454 | 66,08% | 29,32% |
| Tổng | 70 | 69 | 87 | 226 / 817 | **72,34%** | — |

So với Large V3 lần 20, bài Việt giảm 8 lỗi bỏ sót và tăng 3 lỗi thay chữ. Bài Anh giữ nguyên. Tăng 0,61 điểm phần trăm gộp. Cải thiện đến từ xử lý khoảng trống sau khi nhận diện. Không thể quy phần tăng này cho LoRA. Trên bài Anh, lượt nghe lại sinh hai đoạn lặp dài. Bước lọc đã loại cả hai trước khi xuất. Đã đọc lại TXT, SRT và cả hai loại LRC gồm 34 câu Anh và 53 câu Việt.

Đây là hai bài giữ riêng đã chấm nhiều lần. Chưa có mốc độc lập cho hai bài, chưa thể khẳng định khả năng tổng quát hóa trên bài mới. Chưa đạt 100%.

### Kiểm tra trong ứng dụng

Đã chọn **Giọng nhỏ · large-v3 · 14 dB · ngắt 3 s** trong Qt chạy ẩn. Lưu và mở lại dự án, xuất và đọc lại LRC và SRT trên hai trích đoạn xác thực, 5 câu Anh và 6 câu Việt. Thêm kiểm thử để hai bản mã kết nối giao diện không bị lệch phiên bản, tổng cộng 45 kiểm thử đạt. Không đổi mặc định ứng dụng. Báo cáo riêng trên máy đã có liên kết tới 51 đoạn lệch tiếng Việt và 40 đoạn lệch tiếng Anh, kiểm tra khoảng phát với cả giọng tách và bản phối.

## Cập nhật lần 24 · Kiểm tra tiếng đệm và lỗi dồn mốc

Trong bài xác thực tiếng Việt, 16 đơn vị ở bốn dòng đầu là tiếng đệm được phiên âm. Thử trên các cửa sổ giọng tách từ giây 4 đến 14, từ 20,5 đến 24,84 và từ đầu đến 24,84. Đã thử cả việc thêm ngữ cảnh tới giây 30,84 nhưng chỉ giữ từ bắt đầu bên trong khoảng cần nghe.

Với tiếng Việt, cả bốn phép thử đều không khớp đơn vị nào trong 16 đơn vị trên. Khi chuyển sang tiếng Anh, riêng đoạn 4–14 giây sinh 112 đơn vị, chỉ khớp 5 và có xác suất từ trung bình 93,29%. Giữ nguyên ngôn ngữ đã chọn. Xác suất cao vẫn có thể đi kèm lặp chữ.

Đã bổ sung bộ lọc khi giải mã lại một đoạn đã phát hiện vòng lặp. Nội dung chỉ lấy từ các từ trong cửa sổ. Loại kết quả nhiều đơn vị quá nhanh theo phrase_min_rate, hiện là 7 đơn vị mỗi giây. Các đoạn nhận diện thông thường không áp dụng bộ lọc này. Có thể bỏ sót giọng hát nhanh khi sửa vòng lặp. Bộ nhớ đệm của bước sửa được cập nhật để tính lại mà vẫn giữ kết quả nhận diện đầu.

46 kiểm thử đạt, có kiểm tra trường hợp 11 đơn vị trong 0,02 giây. Đã chạy lại bước sửa vòng lặp từ dữ liệu nhận diện lưu trên máy, xuất và chấm cả hai bài giữ riêng. Kết quả giữ nguyên 72 lỗi tiếng Anh và 154 lỗi tiếng Việt, tổng 226 trên 817 đơn vị, điểm 72,34%. Đã tạo lại 91 đoạn nghe đối chiếu. Chưa có bộ bài mới đã duyệt hoặc mốc thời gian độc lập.

## Cập nhật lần 25 · Tạo lại gói nghe thử

Đã bổ sung lệnh lyrics.listen để tạo ZIP ngoại tuyến trực tiếp từ các tệp đã chấm. Kiểm tra lại trên ba bài gồm hai bài giữ riêng và một bài phát triển. Sáu WAV và mười hai tệp lời, phụ đề khớp từng byte với gói đã gửi. Ba trang có 34, 53 và 50 câu. Kiểm tra cú pháp JavaScript và toàn vẹn ZIP đều đạt. Không thay đổi mô hình hoặc điểm số.

## Cập nhật lần 26 · Kiểm tra chéo điểm lời

Đã kiểm tra lại nhóm bài, PCM, mã băm giọng tách và lời tham chiếu của hai bài giữ riêng, đọc lại bốn định dạng xuất rồi tính khoảng cách chỉnh sửa bằng quy hoạch động trực tiếp. Kết quả khớp với RapidFuzz, gồm 72/363 lỗi tiếng Anh và 154/454 lỗi tiếng Việt. Đây là kiểm tra chéo phép tính trên cùng hai bài. Chưa có bản thu mới trong thư mục tiếp nhận để chấm độc lập.

## Cập nhật lần 27 · Chọn bộ nhận diện riêng cho từng ngôn ngữ

Hai bài xác thực có 458 đơn vị tiếng Anh và 442 đơn vị tiếng Việt. Lượt nghe chồng đoạn giảm tổng lỗi từ 205 xuống 195 trên 900 đơn vị. Bài Anh giảm từ 94 xuống 86, bài Việt giảm từ 111 xuống 109. Thử đối chiếu điệp khúc bằng phổ giọng và các từ trùng mốc, chỉ dùng thông tin trong cùng bản thu. Khi ghép với large_overlap, kết quả là 83 lỗi Anh và 102 lỗi Việt. Khi ghép với large_pauses, kết quả là 89 lỗi Anh và 101 lỗi Việt.

Đã tải và đối chiếu SHA-256 Whisper medium.en. Kho [PhoWhisper-medium của VinAI](https://huggingface.co/vinai/PhoWhisper-medium) yêu cầu quyền truy cập, chưa tải hoặc đo mô hình này. Đang thử huấn luyện LoRA riêng cho tiếng Việt trên Large V3. Tập học gồm 38 đoạn Việt và 11 đoạn Anh. Tập xác thực gồm 8 đoạn Việt và 11 đoạn Anh, mỗi ngôn ngữ một bài nguyên vẹn.

Đã sửa trường hợp Word và lời tìm qua mạng mâu thuẫn, kiểm tra offset LRC và phát hiện thay đổi tệp sau khi lập danh sách kiểm tra. Whisper medium.en sinh một từ có thời lượng bằng 0 trên bài xác thực. Bộ xuất giữ mốc từ và nhóm cùng câu liền kề để tránh mất chữ. 74 kiểm thử đạt. Chưa chấm lại bài giữ riêng bằng hai bộ mới.

## Cập nhật lần 28 · Hai bộ nhận diện theo ngôn ngữ

Đã huấn luyện LoRA riêng từng ngôn ngữ, tốc độ học 0,00005. Tiếng Việt dùng Large V3 với 38 đoạn học từ 3 bài và 8 đoạn xác thực từ 1 bài. Tiếng Anh dùng medium.en với 11 đoạn học từ 1 bài và 11 đoạn xác thực từ 1 bài. Cả hai dừng sau 3 vòng. Mỗi ứng viên được so sánh trên toàn bài xác thực cùng ngôn ngữ. Bước đối chiếu điệp khúc chỉ dùng âm thanh và các từ nhận diện được trong cùng bản thu.

| Ứng viên | Lỗi Việt trước / sau đối chiếu | Lỗi Anh trước / sau đối chiếu |
|---|---:|---:|
| Large V3, nghe lại giọng nhỏ | 111 / **101** | 94 / 89 |
| Large V3, thêm nghe chồng đoạn | 109 / 102 | 86 / **83** |
| Large V3 + LoRA Việt | 111 / 101 | — |
| medium.en gốc | — | 124 / 122 |
| medium.en + LoRA Anh | — | 124 / 122 |

Khi hòa, ưu tiên bản không cần trọng số LoRA. Cấu hình Việt đạt 341/442 và Anh đạt 375/458 theo số đơn vị tham chiếu trừ số phép sửa. Gộp 184 lỗi trên 900 đơn vị, tương ứng 79,56% theo 1 − WER trên tập xác thực. Việc thêm lượt nghe chồng đoạn cho tiếng Việt chậm hơn và nhiều hơn một lỗi. Đã chốt hai cấu hình trước khi mở lại bài kiểm tra. Mỗi ngôn ngữ chỉ có một bài xác thực nên chưa thể kết luận mô hình nào tốt nhất trên mọi thể loại.

78 kiểm thử Python đạt. Qt chạy ẩn xác nhận ba mục Việt, Anh, Tự chọn hiện đúng trong giao diện và đặt đúng ô ngôn ngữ. Các bộ nhận diện này dùng cùng trọng số nền và hai quy trình xử lý khác nhau. Cấu hình mặc định và lựa chọn đã lưu của người dùng vẫn được giữ.

### Điểm trên hai bài giữ riêng sau khi chốt

| Bộ nhận diện | Số câu xuất | Thay | Chèn | Bỏ sót | Tổng lỗi | 1 − WER | CER |
|---|---:|---:|---:|---:|---:|---:|---:|
| Nhạc Việt | 53 | 45 | 60 | 50 | 155 / 454 | 65,86% | 29,18% |
| Nhạc tiếng Anh | 36 | 24 | 12 | 31 | 67 / 363 | 81,54% | 13,40% |
| Gộp | 89 | 69 | 72 | 81 | 222 / 817 | **72,83%** | — |

So với bộ dùng chung lần 23, bài tiếng Anh giảm 5 lỗi. Bài Việt tăng 1 lỗi chèn. Điểm gộp tăng 0,49 điểm phần trăm. Giữ nguyên cấu hình đã chốt trên tập xác thực, chưa có bằng chứng bộ mới cải thiện tiếng Việt trên bài chưa nghe. Bản giọng nhỏ trước đây vẫn có trong danh sách nếu máy có cấu hình large_pauses.

Đây là các bài kiểm tra đã chấm nhiều lần. Khi đo, ngôn ngữ được chỉ định từ đầu. Điểm gộp không đo khả năng tự phát hiện ngôn ngữ. Chưa có LRC đã nghe duyệt cho hai bài để chấm thời gian. Đã đọc lại các tệp xuất và tạo gói nghe HAY-Viet-Anh.zip trên máy, gồm 41 đoạn lệch tiếng Anh và 51 đoạn lệch tiếng Việt. Các tệp riêng không được đưa lên Git.

Đã chạy trọn quy trình Qt ẩn bốn lần, chọn thủ công từng ngôn ngữ rồi chọn tự động trên hai trích đoạn xác thực. Tự chọn nhận đúng hai ngôn ngữ. TXT, SRT và hai định dạng LRC trùng từng byte với chế độ chọn tay cho từng đoạn. Các dự án lưu và mở lại được. Kết quả 2/2 đoạn ngắn chưa thể dùng làm tỷ lệ phát hiện ngôn ngữ trên toàn bộ nhạc mới.

## Cập nhật lần 29 · Kiểm tra tự chọn trên 10 bản thu

Chế độ tự chọn đã chọn đúng **5/5 bài Việt và 5/5 bài Anh** trong đợt này. Mỗi bản thu dùng ba đoạn giọng mạnh, tối đa 30 giây mỗi đoạn. Ba tên bài có gợi ý tiếng Việt. Khi chỉ so tổng xác suất âm thanh giữa hai ngôn ngữ trước khi cộng gợi ý, cả 10 lựa chọn đều giữ nguyên. Phép đo sử dụng cả hai bản thu có lời Word lệch phiên bản, vì chỉ đối chiếu ngôn ngữ. Không dùng hai bản lời lệch để chấm WER hoặc huấn luyện.

Đây là phép thử chọn một trong hai ngôn ngữ trên những bài đã có. **Điểm lời vẫn là 72,83% trên hai bài giữ riêng**, với ngôn ngữ chỉ định. Chưa có đủ dữ liệu để suy rộng kết quả tự chọn cho bài mới hoặc bài song ngữ. Độ chính xác thời gian vẫn cần LRC do người nghe xác minh.

Đã tải lại commit 29e7a88 từ GitHub vào thư mục trống, không có runs hay versions. Dùng môi trường Python và trọng số có sẵn trên Mac. Một lần chạy --engine auto với hai trích đoạn xác thực đã tự chuyển từ tiếng Anh sang tiếng Việt. Tám tệp TXT, SRT và LRC đều khớp từng byte với hai lần chọn tay. Đây là kiểm tra mã nguồn tải về trên cùng máy, chưa thử cài thư viện trên máy mới.

Bổ sung kiểm tra liên kết giữa bản thu, giọng tách, ngôn ngữ và mốc trước khi cắt đoạn học. Cả tám bản ghi ngoài tập kiểm tra khớp trạng thái đã lưu. Hai bản ghi bị cách ly vẫn không thuộc tập học. 80 kiểm thử đạt. Ruff không báo lỗi.

## Cập nhật lần 30 · Mốc hạn mức còn 5%

Đã lưu hai bộ nhận diện và kiểm tra lại nguồn mốc thời gian. Chưa có bài hoặc LRC mới trong thư mục bổ sung. Hai LRC remix tiếng Việt có 14 và 50 mốc, đều gắn cờ khác phiên bản và quảng bá nên không đưa vào điểm thời gian. Hai bài giữ riêng từ Word vẫn thiếu mốc đã nghe duyệt. Điểm lời gần nhất là 72,83%. Đang đo lại bằng bộ tiếng Anh trên 7 Years với LRC phát triển 48 câu. Tệp nhạc và lời chỉ lưu trên máy.

### Kết quả đo lại trên 7 Years

Bộ tiếng Anh sử dụng cùng lượt nhận diện ban đầu rồi chạy thêm 16 cửa sổ chồng nhau và đối chiếu điệp khúc. Đọc lại bốn tệp xuất và chấm theo cùng LRC cục bộ. Lỗi giảm từ 29 xuống 18 trên 456 đơn vị. Điểm lời tăng từ 93,64% lên **96,05%**, CER còn 4,15%.

Mốc đầu câu trong ±0,5 giây tăng từ 42/48 lên **45/48 (93,75%)**. Ghép được 47 mốc, một mốc thiếu tính là trượt. Trung vị sai số tuyệt đối là 0,08 giây và P90 là 0,36 giây trên mốc đã ghép. Đây là một bài phát triển có LRC chưa được người nghe duyệt. Điểm hai bài giữ riêng vẫn là 72,83%. Gói nghe ba bài đã được tạo lại và kiểm tra trên máy.

## Cập nhật lần 31 · Chấm lại ngoại tuyến

Chạy `python -m lyrics.rescore runs/Nghe-Hai-engine/02 "loi-da-duyet.lrc"` để chấm thư mục nghe đã giải nén mà không chạy lại mô hình. Cần LRC riêng đã nghe duyệt. Đã tái hiện 45/48 mốc trên 7 Years và xác minh lệnh từ chối dùng chính LRC đã xuất làm đáp án. Kiểm tra trùng tệp không bảo đảm nguồn lời độc lập. Chưa có LRC mới cho hai bài giữ riêng.

## Cập nhật lần 32 · Thử tốc độ nghe riêng cho tiếng Việt

Đã cố định cấu hình `bilingual_v2` trên hai bài xác thực trước khi chấm lại các bài giữ riêng. Vẫn dùng trọng số Large V3 gốc. Thay đổi ở bước nhận diện và ghép từ. Không cập nhật trọng số trong lần thử tốc độ này.

| Cấu hình xác thực tiếng Việt | Lỗi trên 442 đơn vị |
|---|---:|
| Bản đã chốt lần trước, giọng nhỏ và điệp khúc | 101 |
| Thêm ba tốc độ 1×, 1,16×, 1,30× | 108 |
| Cùng ba tốc độ nhanh, thêm các đoạn chồng nhau | 100 |
| Tốc độ 0,8×, 0,9×, 1×, đoạn chồng nhau | 96 |
| Cùng ba tốc độ chậm, chỉ thay khi độ tin cậy tăng ít nhất 0,05 | **95** |

Bản chọn giảm số lỗi thay từ 54 xuống 53, lỗi bỏ sót từ 43 xuống 38, giữ 4 lỗi chèn. Điểm lời xác thực tiếng Việt là 78,51%, CER 15,04%. Tiếng Anh giữ 83 lỗi trên 458 đơn vị. Điểm gộp xác thực là **80,22%** với 178 lỗi trên 900 đơn vị. Một bài mỗi ngôn ngữ và nhiều lần thử trên cùng bài có thể khiến kết quả lạc quan.

Các lượt bổ sung chỉ đọc âm thanh. Khi bỏ phiếu cần ít nhất hai lượt đồng ý và quá nửa số lượt bổ sung đã ghép vào vị trí đó. Bộ lọc kiểm tra năng lượng giọng ở thời gian gốc. Chi phí lớn nhất là nghe thêm toàn bài ở ba tốc độ. Giữ đường chạy cũ qua `--trial bilingual` trên máy có cấu hình đã chốt. Đã kiểm tra lại cả hai cấu hình và 86 kiểm thử Python đạt. Ruff đạt.

## Cập nhật lần 33 · Chuẩn bị huấn luyện tăng cường và gói nghe so sánh

| Ngôn ngữ | Bài học | Đoạn học gốc | Tốc độ bổ sung | Tổng đoạn học | Đoạn xác thực giữ nguyên |
|---|---:|---:|---|---:|---:|
| Việt | 3 | 38 | 0,9× | 76 | 8 |
| Anh | 1 | 11 | 0,95× và 1,05× | 33 | 11 |

Các bản bổ sung vẫn thuộc nhóm bài gốc. Đã kiểm tra lại mã băm của tệp nguồn và âm thanh, giới hạn 30 giây của Whisper và khả năng chạy lại. Cả hai cấu hình kiểm tra độc lập loại 13 bản thu đã xử lý trên máy. Chưa có bản ghi mới trong thư mục bổ sung. Bước này chưa xác nhận tăng độ chính xác.

Lệnh tạo gói nghe hỗ trợ `--compare` để đổi bản lời trong lúc phát cùng bản thu. Mỗi trang chỉ lưu một bản phối và một tệp giọng. Bộ chọn phiên bản chỉ xuất hiện khi kết quả thay đổi. Đã chạy 90 kiểm thử đạt và kiểm tra cú pháp JavaScript.

## Cập nhật lần 34 · Kết quả hai bài giữ riêng của bilingual_v2

| Ngôn ngữ | Thay | Chèn | Bỏ sót | Lỗi / đơn vị | 1 − WER trước | 1 − WER mới | CER mới |
|---|---:|---:|---:|---:|---:|---:|---:|
| Việt | 37 | 64 | 28 | 129 / 454 | 65,86% | **71,59%** | 24,17% |
| Anh | 24 | 12 | 31 | 67 / 363 | 81,54% | **81,54%** | 13,40% |
| Gộp | 61 | 76 | 59 | 196 / 817 | 72,83% | **76,01%** | — |

Tiếng Việt giảm 22 lỗi bỏ sót và 8 lỗi thay, tăng 4 lỗi chèn. Tổng giảm 26 lỗi, cải thiện 5,73 điểm phần trăm cho tiếng Việt và 3,18 điểm phần trăm khi gộp. Ở tiếng Anh, cả bốn tệp xuất trùng từng byte với bản trước. Đã đọc lại tệp xuất và kiểm tra điểm khớp với kết quả trong bộ nhớ. Hai bài này đã được chấm ở các lần trước và được chỉ định ngôn ngữ. Cần thêm bài mới để đánh giá độc lập. Chưa có mốc chuẩn của hai bài để chấm thời gian.

Gói nghe trên máy có 54 câu tiếng Việt, 36 câu tiếng Anh và 50 câu ở bài phát triển. Đã kiểm tra mã băm ba bản phối và ba giọng tách, so với gói trước. Đã dùng Chrome ẩn kiểm tra đổi bản lời và đổi nguồn âm thanh ngay tại vị trí đã chọn. Các trang nghe có cả âm thanh và văn bản riêng nên chỉ lưu trên máy.

## Cập nhật lần 35 · Kết quả train LoRA riêng từng ngôn ngữ

Đã chạy hai đợt train Large V3 riêng, LoRA hạng 8, tốc độ học 0,00005. Mỗi đợt dừng sau ba vòng vì WER không giảm thêm trong hai vòng liên tiếp. Bảng dưới là **WER trung bình từng đoạn xác thực**, càng thấp càng tốt. Mỗi đoạn có trọng số như nhau. Phép đo này khác cách tính điểm lời trên toàn bài.

| Ngôn ngữ | Đoạn học | Đoạn xác thực | Gốc | Vòng 1 | Vòng 2 | Vòng 3 |
|---|---:|---:|---:|---:|---:|---:|
| Việt | 76 | 8 | 23,62% | 24,10% | 24,10% | 24,97% |
| Anh | 33 | 11 | 43,61% | 43,61% | 43,61% | 43,61% |

Giữ trọng số gốc ở cả hai bộ vì chưa có cải thiện ở cấp đoạn. Đã lưu và xác minh hai tệp LoRA cùng danh sách dữ liệu trên máy. Không dùng hai bài kiểm tra để lựa chọn LoRA. Không chấm thêm hai bộ trọng số này trên bài giữ riêng. Điểm 76,01% đến từ cấu hình nhận diện đã chốt trước đợt train.

Kiểm tra độc lập có thêm bước loại trùng toàn bộ lời sau chuẩn hóa, bên cạnh nhóm bài, mã bản thu và dữ liệu âm thanh. Cả hai cấu hình đã nhận diện được 13 bộ lời đã dùng. Vẫn cần người cung cấp chỉ rõ các bản phối khác lời của cùng bài. 92 kiểm thử Python đạt, Ruff không báo lỗi.

Đã thử trên giao diện Qt ẩn ở hai đoạn xác thực. Cả bốn lần chọn tay và tự chọn đều lưu, mở lại dự án và đọc phụ đề thành công. Đoạn Việt có 6 câu, đoạn Anh có 5 câu. Tám tệp TXT, SRT, LRC theo câu và LRC theo từ trùng từng byte giữa hai chế độ. Trạng thái hiển thị đúng bộ nhận diện, mốc cửa sổ và ba lượt tốc độ tiếng Việt. Đây là kiểm tra tích hợp trên đoạn ngắn.

## Cập nhật lần 36 · Căn lời theo ngôn ngữ và chấm mốc riêng

Hai engine và chế độ tự chọn hỗ trợ dán lời vào HAY Editor, đọc TXT, Word hoặc LRC từ dòng lệnh. Nhận diện từ âm thanh vẫn chạy trước và lưu riêng. Phần căn lời tìm các từ trùng theo thứ tự bài, xác định đoạn có giọng rồi chạy Whisper để tìm mốc từng từ. Khi chưa có mốc, các khoảng không có từ trùng được kiểm tra trên giọng tách. Các đoạn hoàn tất được lưu để tiếp tục sau khi ngắt.

| Bài phát triển | Lời đầu vào | Câu xuất đủ | Câu tự đánh dấu cần nghe |
|---|---|---:|---:|
| Xác thực Việt | Word đã trích văn bản | 37/37 | 8 |
| Xác thực Anh | Word đã trích văn bản | 52/52 | 17 |
| Bài Anh có LRC | Văn bản đã bỏ hết mốc | 48/48 | 0 |

Đã đọc lại TXT, SRT, LRC theo câu và LRC theo từ của cả 137 câu. Bản xuất giữ lời đã cung cấp. Các số đếm này không đo khả năng nghe ra chữ. Cờ cảnh báo dùng độ khớp của từ, xác suất, độ lệch và thời lượng. Cờ có thể bỏ sót lỗi.

### Kiểm tra mốc trên một bài phát triển

Khi bỏ toàn bộ mốc trước khi chạy, 47/48 mốc đầu câu trong ±0,5 giây so với LRC cục bộ, tương ứng **97,92%**. Trung vị sai số tuyệt đối 0,02 giây, P90 là 0,34 giây. Câu 28 sớm 0,68 giây, vượt ngưỡng dù không có cảnh báo. LRC này chưa được người nghe duyệt. Thử riêng với LRC còn nguyên mốc, cả hai định dạng LRC xuất ra giữ đúng 48/48 mốc và văn bản. Phép thử thứ hai chỉ kiểm tra việc lưu dữ liệu.

Đã chạy bốn lượt Qt ẩn trên hai đoạn ngắn, chọn tay và tự chọn ngôn ngữ. LRC và SRT mở lại đúng lời đã dán. Đã kiểm tra gói ZIP trên máy và xác nhận lệnh chấm WER ngoại tuyến từ chối gói dùng lời có sẵn. 98 kiểm thử Python đạt, Ruff đạt. Điểm máy tự nhận diện trên hai bài giữ riêng vẫn là **76,01%**. Chưa có cặp bài và lời mới để chấm độc lập.

## Cập nhật lần 37 · Theo dõi thư mục tải bằng hai engine

Đã kết nối `run` và `watch` với `--engine vi`, `--engine en` và `--engine auto`. Kết quả của hai lệnh vẫn ở thư mục dữ liệu để có thể duyệt và tạo manifest. Khi kiểm tra cặp, bộ theo ngôn ngữ dùng lời sau xử lý. Lời đến sau chỉ kích hoạt ghép và căn lại.

Đã mô phỏng bốn lượt quét bằng lệnh watch trên một thư mục tải tạm và chạy Demucs, Whisper thật, dùng hai trích đoạn xác thực dài 18 và 17 giây. Lượt thứ nhất nhận tiếng Việt và bỏ qua tệp .crdownload.wav của bài Anh. Lượt thứ hai nhận tiếng Anh khi tệp hoàn tất, chưa có lời. Lượt thứ ba bổ sung TXT, xuất đủ bốn câu chuẩn mỗi bài và giữ nguyên giọng tách, lần nghe đầu tiên, kết quả nghe lại và mốc tự nhận diện. Lượt thứ tư thay lời Anh bằng nội dung sai. Hệ thống gắn cờ lệch lời, thu hồi bản căn trong synced và giữ nguyên bản máy tự nhận diện. Không có bài được tự động duyệt.

Thử nghiệm chạy ngoại tuyến trên thư mục tạm. Không sửa cấu hình Cốc Cốc của người dùng và không để dịch vụ chạy nền. 99 kiểm thử đạt, bao gồm trường hợp ghi chú do người dùng tạo được giữ lại khi thay lời. Ruff đạt. Thư mục bổ sung chưa có bản thu mới. 10 mã bản thu WAV của đợt trước vẫn khớp.

## Cập nhật lần 38 · Chấm tự chọn ngôn ngữ riêng với chấm lời

Bổ sung `--auto-language` cho lệnh benchmark với cấu hình phân tuyến. Mỗi bản thu vào bộ nhận diện với ngôn ngữ auto. Nhãn vi hoặc en dùng để đối chiếu và tổng hợp sau khi dự đoán. Báo cáo kiểm tra ngôn ngữ mà bộ nhận diện thực sự dùng, đếm cả các lần chọn sai, giữ đủ mọi bài khi tính WER và tách khỏi kết quả chạy chỉ định ngôn ngữ. Có kiểm thử cố ý chọn sai một trong hai bài để xác nhận điều này.

Chạy thử từ âm thanh với hai trích đoạn phát triển đặt tên trung tính, dài 18 và 17 giây. Chọn đúng 2/2. Điểm lời tính trên đoạn Việt có 13 lỗi trên 56 đơn vị, đoạn Anh có 10 lỗi trên 49 đơn vị. Lời xuất trùng kết quả đã căn của bộ tự nhận diện. Không có mốc LRC cho hai đoạn. Đây là kiểm tra cách chấm trên đoạn đã biết, chưa thể kết luận độ chính xác tự chọn cho bài mới. Điểm trên hai bài giữ riêng trước đây vẫn là 76,01% khi chỉ định ngôn ngữ.

101 kiểm thử Python đạt. Ruff đạt. Đã kiểm tra thư mục tiếp nhận, chưa có bản thu kèm lời mới. Muốn đo trên bài độc lập cần thêm bản thu chưa từng dùng và lời đã kiểm tra, ưu tiên LRC cho từng ngôn ngữ.

## Cập nhật lần 39 · Mốc hạn mức còn 5%

Đã khôi phục nhánh codex/hay-ai-editor ở commit 3aeb66c từ Git bundle trong thư mục trống. Cả 119 tệp khớp từng byte với ZIP mã nguồn. Đã đọc và đối chiếu từng tệp của hai gói nghe trên máy, gồm 28 tệp so sánh hai lần nhận diện và 25 tệp căn lời có sẵn. Hai gói không có lỗi nén hoặc khác dữ liệu đã giải nén.

Đã đối chiếu mã cấu hình bilingual_v2 và cộng lại 196 lỗi trên 817 đơn vị từ hai bài giữ riêng, đạt 76,01% theo 1 − WER với ngôn ngữ chỉ định. Cả 101 kiểm thử đã đạt. Thử tự chọn mới chỉ dùng trích đoạn phát triển. Còn thiếu nhạc và lời mới độc lập để đo mục tiêu 100% và LRC đã nghe duyệt để đánh giá thời gian. Danh sách CAN_CUNG_CAP.md nêu dữ liệu cần bổ sung. Tệp âm thanh, lời riêng và trọng số tiếp tục được giữ trên máy.

## Cập nhật lần 40 · Chạy được trên Windows và thử ghép nhiều mô hình tiếng Việt

Mã nguồn chạy được trên cả macOS và Windows. `config.toml` giữ nguyên giá trị cho Mac. Máy khác có thể ghi đè bằng `config.local.toml`, tệp này không đưa lên Git. Đọc ghi tệp luôn dùng UTF-8. Có thêm đường nhận diện CTranslate2 tùy chọn cho máy chỉ có CPU, tắt mặc định. Bước chia câu ưu tiên ngắt trước chữ viết hoa đầu câu, áp dụng cho cả hai hệ điều hành, nên kết quả chia câu đã lưu sẽ được tính lại.

Bảng dưới đo trên năm bài phát triển tiếng Việt, 2.217 đơn vị, chạy CPU trên Windows. Mốc Large V3 là cấu hình `large_pauses` qua CTranslate2 int8, chưa có ba tốc độ của lần 32.

| Cách nhận diện | WER |
|---|---:|
| Large V3 | 20,07% |
| ChunkFormer-RNNT-Large-Vie, giọng tách | 18,31% |
| Bỏ phiếu Large V3, ChunkFormer và VietASR, thông số chọn theo kiểu bỏ ra từng bài | **15,88%** |

`lyrics/ensemble.py` là bộ bỏ phiếu theo độ tin cậy. Bộ này **chưa nối vào pipeline** và chưa đo trên bài giữ riêng. Năm bài này gồm cả bài từng dùng để xác thực và kiểm tra ở các lần trước, nên không phải phép đo độc lập. Chưa rõ dữ liệu huấn luyện của ChunkFormer có chứa các bài này hay không.

Trong bài tiếng Việt 454 đơn vị, hai mô hình khác kiến trúc cùng nghe ra trọn một điệp khúc ở khoảng 3:50 đến 4:10 mà lời tham chiếu không có. Cần người nghe kiểm tra lại. Chưa sửa lời tham chiếu.

110 kiểm thử Python đạt trên Windows với cả cấu hình Mac và cấu hình riêng của máy. Chưa chạy lại trên máy Mac.
