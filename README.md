# HAY AI Editor · bản thử nhận diện giọng hát

[Báo cáo tiến độ](KET_QUA.md) · [Dữ liệu cần bổ sung](CAN_CUNG_CAP.md)

## Chọn bộ nhận diện theo nhạc Việt hoặc tiếng Anh

Mở **HAY Editor Vocals.command** → **Nguồn & AI Lyrics**. Để trống ô lời chuẩn khi cần máy tự nhận diện. Nếu đã có lời đúng phiên bản, dán văn bản mỗi câu một dòng hoặc dán LRC để căn lời. Chọn một mục trong danh sách mô hình rồi bấm **Tạo lyrics từ audio**. Mỗi mục tự đặt ngôn ngữ tương ứng. Chọn lại mô hình thông thường để mở khóa ô ngôn ngữ.

| Tùy chọn | Xử lý |
|---|---|
| **Nhạc Việt · Nghe kỹ ở ba tốc độ** | Large V3, nghe lại giọng nhỏ và các đoạn chồng nhau. Cân âm lượng giọng, bổ sung ba lượt 0,8×, 0,9× và 1×, quy mốc về bản gốc, đối chiếu điệp khúc. Chạy lâu hơn. |
| **Nhạc tiếng Anh · Nghe chồng đoạn** | Large V3, thêm lượt nghe cửa sổ 28 giây, bước 14 giây, kết hợp những từ được nhiều đoạn xác nhận rồi đối chiếu điệp khúc. Tốn thêm thời gian. |
| **Tự chọn · Việt / Anh** | Nghe các đoạn giọng mạnh, chọn một trong hai bộ cho toàn bài. Với bài song ngữ, ưu tiên chọn tay ngôn ngữ chính. |

Cả hai bộ đều chạy từ trọng số Large V3 gốc. Mỗi bộ có cấu hình riêng trong [engines] và trỏ tới mục tương ứng trong [trials] của config.toml. Các lệnh nhận diện này không cần tệp nhạc huấn luyện hoặc choice.json. Lần chạy đầu cần có trọng số Whisper và Demucs trên máy hoặc kết nối để tải. Thiết lập GPU hiện tại dành cho Apple Silicon.

```sh
python -m lyrics infer "nhac-viet.wav" --engine vi
python -m lyrics infer "english.mp3" --engine en
python -m lyrics infer "bai-moi.mp4" --engine auto
```

Kết quả ở runs/batch10/engines/vi, en hoặc auto, trong inference/MA_BAN_THU/blind. Với --engine auto, có thể dùng --language vi hoặc --language en nếu đã biết ngôn ngữ. Hai bộ cố định từ chối ngôn ngữ mâu thuẫn trên dòng lệnh. Thanh trạng thái trong ứng dụng hiển thị bộ đã chọn, thời điểm bắt đầu cửa sổ và tốc độ ở những lượt cần chạy thêm.

### Nhận nhạc từ thư mục tải của Cốc Cốc

Đặt `downloads` trong `config.toml` bằng thư mục mà Cốc Cốc dùng. Nếu cả thư mục có nhiều tệp không liên quan, chỉ định riêng thư mục bài hát trong lệnh. Chạy một lượt bằng `run` hoặc theo dõi liên tục bằng `watch`. Dừng theo dõi bằng Ctrl+C.

```sh
python -m lyrics run "thu-muc-nhac" --engine auto
python -m lyrics watch --engine auto
```

Hai chế độ này ghi vào `output/MA_BAN_THU` để tiếp tục dùng chung các lệnh `approve` và `dataset`. Mặc định ứng dụng tìm tệp lời cùng tên trên máy. Thêm `--online` nếu muốn tìm trên LRCLIB bằng tên bài và ca sĩ. Chương trình không gửi âm thanh đi tra cứu.

Xem `blind` để nghe kết quả máy, `pair.json` để kiểm tra nguồn lời, `comparison.json` để xem độ khớp và `synced` để lấy bản căn khi không có cảnh báo. Thêm hoặc đổi lời trong khi theo dõi sẽ kích hoạt ghép lại. Nếu nghi khác bản phối, sai lời hay lỗi thời gian, hệ thống vẫn giữ bản nhận diện. Cần nghe duyệt trước khi đưa vào tập học.

### Căn lời đã có bằng hai engine

```sh
python -m lyrics align "bai-hat.wav" --engine vi --reference "loi.docx"
python -m lyrics align "recording.mp3" --engine en --reference "words.txt"
python -m lyrics align "video.mp4" --engine auto --reference "loi.lrc"
```

Khi bỏ `--reference`, đặt đúng một tệp TXT, DOCX hoặc LRC cùng tên bên cạnh mỗi bản thu. Với Word, mỗi câu nên nằm trên một dòng văn bản. LRC cần mốc riêng cho từng câu. Chế độ này chạy ngoại tuyến sau khi cài đủ trọng số.

Máy tự nhận diện trước rồi tìm các cụm từ trùng theo thứ tự bài hát. Whisper căn từng từ trên phần giọng tách. Với LRC, các mốc đầu câu được giữ theo độ phân giải của tệp xuất. Với TXT và Word, cần nghe lại mốc ước tính, nhất là câu ít từ trùng. Lời không khớp đủ với bản thu hoặc thiếu một câu khi xuất sẽ báo lỗi. Có thể sửa lời và chạy lại. Các đoạn đã căn của cùng phiên bản được lưu để tiếp tục sau khi gián đoạn.

Kết quả tự nhận diện ở thư mục `blind`. Bản có lời chuẩn ở `guided/MA_LOI` của cùng bản ghi, có bốn định dạng và danh sách câu cần kiểm tra trong `complete.json`. Trong ứng dụng, xem cảnh báo sau khi xuất hoặc mở tệp `.lyrics-info.json` cạnh LRC. Để tạo gói nghe, dùng `python -m lyrics.listen runs/Can-loi.zip "duong-dan/den/guided/MA_LOI"`. Chỉ chấm WER của kết quả tự nhận diện. Để đo khả năng căn thời gian, bỏ mốc khỏi lời đầu vào và đối chiếu mốc máy dự đoán với LRC đã kiểm tra riêng.

### Đo lại trên dữ liệu đã chuẩn bị

Sau khi có large_pauses và large_overlap, chạy ba bước base, train và lora của lyrics.specialist cho en, cùng hai bước train và lora cho vi. Lệnh freeze bên dưới so sánh các ứng viên trên từng bài xác thực, cả trước và sau khi đối chiếu điệp khúc. Chỉ ghi nhận khi cấu hình triển khai khớp kết quả tốt nhất. Lệnh evaluate sử dụng hai bài đã giữ riêng, với ngôn ngữ được cung cấp. Dùng benchmark với bộ mới đã nghe duyệt để có đánh giá độc lập.

```sh
python -m lyrics.trial freeze bilingual_v2
python -m lyrics.trial evaluate bilingual_v2
python -m lyrics.differences bilingual_v2
python -m lyrics.listen runs/HAY-Hai-engine-v2.zip --trial bilingual_v2
python -m lyrics.benchmark "NHAC BO SUNG/Kiem tra/test.jsonl" --trial bilingual_v2
python -m lyrics.benchmark "NHAC BO SUNG/Kiem tra/test.jsonl" --trial bilingual_v2 --auto-language
```

Lệnh chấm đầu dùng ngôn ngữ trong danh sách và ghi `benchmark.json` trong thư mục inference của đợt. Lệnh có `--auto-language` để máy tự chọn bộ nhận diện, ghi riêng `benchmark-auto.json` và `evaluation-auto`. Nhãn vi/en trong danh sách chỉ dùng để kiểm tra lựa chọn và chia nhóm kết quả. Mọi bài đều được tính vào WER kể cả khi chọn sai ngôn ngữ. Trường `language_detection` đếm lựa chọn đúng và sai theo ngôn ngữ thật. Tương tự ứng dụng, máy có thể dùng gợi ý từ tên bài. Dùng tên trung tính và bỏ gợi ý trong thẻ tiêu đề nếu cần thử riêng khả năng nghe.

Trên máy đã chốt bản đầu, dùng `--trial bilingual` để chạy lại cấu hình cũ. Mỗi bản giữ riêng kết quả xác thực và kiểm tra. Bản `bilingual_v2` có thể dùng lại kết quả nhận diện thô và các cửa sổ đã khớp đầu vào. Mỗi tốc độ được lưu riêng trong thư mục tempo. Xóa bộ nhớ đệm này nếu thay đổi bản dựng FFmpeg và cần chạy lại phép đổi tốc độ. Cấu hình tiếng Anh không thêm các lượt đổi tốc độ.

Để so sánh hai lần chấm cùng bài, dùng `python -m lyrics.listen runs/So-sanh.zip --trial bilingual_v2 --compare bilingual`. Giải nén và mở `Nghe-thu/index.html`. Khi lời hoặc mốc thay đổi, chọn **Bản mới** hay **Bản trước** trong khi nghe. Các liên kết tải lời trong trang đổi theo lựa chọn. Trang đối chiếu Word sử dụng kết quả mới.

Khi chấm bằng `lyrics.benchmark --trial`, hệ thống kiểm tra trùng toàn bộ chuỗi lời sau khi bỏ mốc, dấu câu, kiểu viết hoa và xuống dòng. Việc này giúp phát hiện lời đã dùng ở các đợt trước, kể cả bản chuyển sang định dạng khác. Vẫn cần xếp các bản cover, remix và lời sửa của cùng bài vào cùng nhóm. Bản có thêm bớt từ có thể vượt qua kiểm tra trùng toàn văn.

### Huấn luyện riêng với đoạn học đổi tốc độ

Sau khi tạo manifest của đợt thử, chạy từng lệnh bên dưới trên Mac. Tham số nằm trong `[augmentation.vi]` và `[augmentation.en]`. Mỗi ngôn ngữ dùng thư mục riêng ở `runs/batch10/augmentation`. Đoạn học gốc, đoạn xác thực và các lần train trước được giữ nguyên.

```sh
python -m lyrics.specialist train vi --augmented
python -m lyrics.specialist train en --augmented
```

So WER trung bình các đoạn xác thực trong `baseline.json` và `history.json`. Để đo trên bài xác thực đầy đủ sau khi chốt `bilingual_v2`, chạy `python -m lyrics.specialist lora vi --augmented` hoặc thay vi bằng en. Các lệnh này không tự thay trọng số đang dùng trong ứng dụng. Mốc start và end của bản đổi tốc độ chỉ vị trí ở bản thu gốc. Trường clip_seconds cho biết độ dài thực sau khi đổi tốc độ.

## Cài từ Git

Mã CLI chạy độc lập. Cần Python 3.12, FFmpeg và FFprobe.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-mac.txt
python -m unittest -v test_pipeline
python -m lyrics infer "/path/to/song.mp4" --language vi
```

Thư mục editor/ chứa mã nguồn giao diện HAY AI Editor 3.36 cùng bộ nhận diện mới. Từ bản clone sạch trên Mac, cài thêm thư viện giao diện rồi khởi chạy.

```sh
python -m pip install -r editor/requirements.txt -r editor/requirements-ai.txt
./HAY\ Editor\ Vocals.command
```

Nếu đã có bản sao ứng dụng trong versions/, trình khởi chạy ưu tiên Python đi kèm ứng dụng. Nếu thiếu, chương trình dùng .venv. Git không lưu bộ cài, tệp riêng, trọng số hoặc lời bài hát. Không cần áp dụng bản vá thủ công.

## Bản cục bộ

Mở **HAY Editor Vocals.command** trong Finder. Ứng dụng trong Applications vẫn giữ nguyên. Bản thử dùng mã nguồn trong editor/ và Python đi kèm bản sao HAY AI Editor 3.36. Hai bộ theo ngôn ngữ và chế độ tự chọn hỗ trợ cả nhận diện lẫn căn lời. Chọn small khi cần thử nhanh. Các lựa chọn small, medium và large-v3 cũng dùng bước tách giọng khi tự nhận diện. Dịch và căn lời bằng các lựa chọn cũ vẫn dùng chức năng cũ. Đã chạy kiểm tra cửa sổ Qt ẩn trên đoạn ngắn.

## Cấu trúc

- versions/ có bản sao HAY AI Editor 3.36 và HAYBros Auto Editor 3.8. Các mục runtime là liên kết tới thư mục hỗ trợ của những bản cũ trên máy, không phải bộ cài. Không xóa nội dung bên trong liên kết. samples/ cũng chỉ liên kết đến tệp của bạn.
- lyrics/ingest.py đọc tệp tải xong, lấy thẻ bằng FFprobe, chuẩn hóa âm thanh bằng FFmpeg và ghép lời. Tệp LRC, TXT hoặc Word cùng tên hoặc LRCLIB cung cấp bản tham khảo. Điểm ghép đo độ khớp thông tin, không đo độ đúng của từng chữ.
- lyrics/audio.py dùng Demucs trên bản phối stereo, đưa giọng mono 16 kHz sang Whisper. Chế độ auto so sánh xác suất ngôn ngữ từ tối đa ba đoạn giọng mạnh không chồng nhau. Tên bài có dấu tiếng Việt chỉ bổ sung trọng số nhỏ khi kết quả chưa rõ. language.json ghi mốc lấy mẫu và ba ngôn ngữ có xác suất cao nhất từng đoạn. Có thể điều chỉnh trong config.toml hoặc đặt --language vi hay --language en để bỏ qua tự động nhận diện.
- lyrics/sync.py dùng từ khớp theo thứ tự để tìm vùng hát của TXT, rồi căn từ bằng attention và DTW của Whisper. LRC có sẵn dùng mốc đầu câu. Bỏ qua câu thiếu điểm tựa, quá dài hoặc quá nhỏ. So số câu aligned.json với pair.json trước khi duyệt.
- runs/<mã nội dung>/ có mix.wav, vocals.wav, metadata.json, pair.json, asr.json, comparison.json, aligned.json tùy bước. blind/ chứa TXT, LRC câu, LRC từ và SRT nhận diện độc lập. synced/ dùng lời tham khảo. Mỗi bước lưu trạng thái sau khi thành công. Chạy lại lệnh để tiếp tục. Nhật ký nằm ở runs/events.jsonl. Tránh chạy hai tác vụ cho cùng bản ghi đồng thời.
- config.toml tập trung đường dẫn, bộ lọc, ngưỡng, thiết bị và tham số đào tạo. Máy hiện tại có Python 3.12, FFmpeg, môi trường .venv cùng trọng số small và medium. Trên Mac mới tạo venv và cài requirements-mac.txt, cài riêng FFmpeg. Lần đầu tải trọng số cần mạng. Bản CLI có thể chạy độc lập với GUI.

## Lệnh từ thư mục dự án

```sh
source .venv/bin/activate
python -m lyrics pair samples
python -m lyrics run "samples/Lukas Graham - 7 Years.mp3" --language en
python -m lyrics infer "bai-moi.mp4" --language vi
python -m lyrics align "Ca sĩ - Bài hát.wav" --language vi
python -m lyrics watch --online
```

pair dừng sau ghép lời. infer chỉ dùng âm thanh và gợi ý ngôn ngữ. run chỉ căn bản tham khảo đủ điểm và không có cờ cảnh báo. align cho phép xem thử cặp bị cảnh báo. Không dùng bản đã căn để chấm khả năng nhận diện độc lập.

watch quét cả tệp hiện có và tệp mới trong downloads. Đặt đường dẫn đúng thư mục tải Cốc Cốc nếu khác ~/Downloads. Dừng bằng Ctrl+C. Không đọc cookie. Với --online, chương trình có thể gửi tên bài và nghệ sĩ đến LRCLIB khi thiếu lời đồng bộ phù hợp. Chỉ bật cho thư mục nhạc muốn tra. Nếu nguồn lỗi, xem errors trong pair.json. Không có tiến trình theo dõi thường trực được cài thêm.

## Duyệt, huấn luyện và kiểm tra độc lập

Nghe và đối chiếu đủ từng câu, kể cả phần lặp. Sửa LRC cùng tên và chạy lại nếu sai. Dùng chung mã nhóm cho mọi bản phối cùng bài. Thay đường dẫn và mã ví dụ bằng bản đã duyệt.

```sh
python -m lyrics approve runs/MA_BAN_GHI --group bai-hat-01 --language vi
python -m lyrics dataset
python -m lyrics.train
python -m lyrics.benchmark test.jsonl
python -m unittest -v test_pipeline
```

dataset chỉ tạo chunks và manifest.jsonl cho cặp đã duyệt có chữ ký còn khớp. Chia train và validation theo hàm băm mã bài. Cần cả hai tập. Chạy lại dataset sau mỗi lần thay đổi nhãn. Chưa có bài thật nào được tự phê duyệt.

Huấn luyện mặc định dùng một GPU CUDA. Chuyển mã, config.toml, runs/manifest.jsonl và các thư mục chunks giữ nguyên đường dẫn tương đối. Dùng PyTorch tương thích GPU trên máy đích, openai-whisper, RapidFuzz, numpy, certifi và FFmpeg. Mac có thể đặt train.device thành cpu để kiểm tra, sẽ chậm. LoRA chỉ học query và value của decoder. last.pt dùng tiếp tục theo epoch, best.pt chọn theo WER trung bình từng đoạn validation. history.json lưu WER và CER. Đặt adapter trong config.toml thành đường dẫn best.pt và giữ đúng mô hình gốc. Không dùng cùng thư mục checkpoint cho hai bộ dữ liệu khác nhau.

Tệp test.jsonl gồm một đối tượng mỗi dòng, đường dẫn tính từ vị trí tệp. Ví dụ

```json
{"audio":"test/song.wav","reference":"test/song.lrc","group":"bai-giu-rieng-01","language":"vi"}
```

Dùng lời người nghe xác minh. Giữ manifest khi kiểm tra để phát hiện trùng nhóm. benchmark.json báo WER theo tổng từ, CER theo tổng ký tự sau chuẩn hóa bỏ khoảng trắng, và tỷ lệ mốc đầu câu trong ±0,5 giây. Mốc thiếu tính là trượt. Với tiếng Việt, đơn vị WER là tiếng tách bằng khoảng trắng. Mục tiêu là đúng 100% lời đã chuẩn hóa trên toàn bộ tập độc lập, tức WER bằng 0. Độ chính xác thời gian được báo cáo riêng. Không dùng kết quả của một bài hoặc đoạn thử để kết luận cho cả bộ.

## Ghép lời cho bản phối khác

Sau bước infer, chạy `python -m lyrics.reference runs/MA_BAN_GHI duong-dan/loi.txt`. Mỗi câu tham khảo một dòng. Bộ ghép tìm chuỗi câu theo thứ tự, cho phép bỏ câu thiếu hoặc gộp các đoạn nhận diện. Khi không đủ bằng chứng, chương trình giữ lời nhận diện. Các tệp nằm ở assisted/ và chỉ dùng để duyệt. review.json ghi câu gốc và vị trí tham khảo, progress.json cho phép chạy tiếp sau khi gián đoạn. Khi bản phối đổi thứ tự các đoạn hoặc thêm điệp khúc, cần kiểm tra thủ công. Không dùng kết quả này làm đáp án kiểm tra.

timed.json ghi mốc từ sau khi loại khoảng lặng dài ở đầu từ. asr.json vẫn giữ mốc đo ban đầu. Trong comparison.json, line_hits dùng mốc ban đầu và export_line_hits dùng mốc hiệu chỉnh. benchmark.json đọc lại lời và mốc từ các tệp đã xuất và tách riêng tỷ lệ đúng từ, số bài đúng hoàn toàn và tỷ lệ mốc đầu câu đạt dung sai.

## Nghe và duyệt trên máy

Chạy `python -m lyrics.review runs/MA_BAN_GHI assisted` để tạo trang nghe lại trong cùng thư mục với mix.wav và vocals.wav. Thay assisted bằng blind hoặc synced để duyệt nguồn tương ứng. Mở tệp HTML trên máy, chọn bản phối hoặc giọng tách, phát từng câu, sửa lời và thời gian rồi chọn **Lưu LRC**. Đóng trang khi chưa tải tệp sẽ mất thay đổi. Trang không gửi dữ liệu ra mạng. Đặt LRC đã kiểm tra cùng tên với bản thu trong một thư mục riêng rồi chạy lại bước align. Không dùng các câu tự động ghép chưa được nghe kiểm tra để huấn luyện.

## Kiểm tra dữ liệu trùng

Khi tạo tập dữ liệu, chương trình ghi mã SHA-256 của từng đoạn WAV và dấu nhận dạng âm thanh PCM của bản phối. Khi huấn luyện, chương trình kiểm tra lại từng đoạn và từ chối âm thanh trùng giữa train và validation. Cả best.pt và last.pt đều lưu dấu nhận dạng nhóm bài, bản thu và đoạn đã dùng để huấn luyện hoặc chọn mô hình.

Khi chấm, chương trình kết hợp danh sách trong checkpoint với manifest hiện có. Một adapter cũ thiếu danh sách vẫn có thể dùng để nhận diện nhưng không được tính điểm độc lập. Tệp trung gian của phép đo nằm riêng trong runs/evaluation/. Dữ liệu PCM trùng khớp sẽ bị phát hiện kể cả khi đã đổi tên hoặc sửa thông tin phụ. Cách này không đảm bảo phát hiện bản nén lại, dịch thời gian, cắt đoạn hay phối lại. Vẫn dùng chung mã nhóm cho tất cả bản ghi của một bài. Không có cách kiểm tra toàn bộ dữ liệu tiền huấn luyện của Whisper từ checkpoint cục bộ.

Để lập danh sách kiểm tra từ hai thư mục vi và en, chạy `python -m lyrics.holdout "NHAC BO SUNG/Kiem tra"`. Kiểm tra các mã nhóm trong test.jsonl, gán cùng mã với các bản phối tương ứng trong dữ liệu phát triển nếu có. Khi đã xác minh lời và không có bài trùng, chạy `python -m lyrics.benchmark "NHAC BO SUNG/Kiem tra/test.jsonl"`. Luôn lập lại danh sách khi thay đổi dữ liệu.

## Huấn luyện thử từ 5 WAV Việt và 5 WAV Anh

Cấu hình [batch] trong config.toml dùng Whisper small, GPU Apple Silicon cho encoder và decoder, CPU cho DTW và Demucs. Cần thêm python-docx khi đọc Word. Quy trình thử dùng thư mục Usuk và Việt, mỗi thư mục con có một WAV và một bản lời cùng tên dạng .lrs.docx. Phần nhập đọc các đoạn văn bản và loại nhãn cấu trúc nằm riêng giữa ngoặc vuông. Các tệp riêng được lưu dưới runs/batch10/ và không đẩy Git.

```sh
python -m lyrics.songbook "/duong/dan/thu-muc-10-bai" --separate
export PYTORCH_ENABLE_MPS_FALLBACK=1
python -m lyrics.batch alignment
python -m lyrics.pilot_data
python -m lyrics.selection
python -m lyrics.batch base
python -m lyrics.batch selected
python -m lyrics.pilot selected
```

Mỗi ngôn ngữ dành bài cuối theo thứ tự đường dẫn cho kiểm tra độc lập và bài áp cuối cho validation. Nếu bài validation bị loại và còn ít nhất hai bài phù hợp, chuyển bài train cuối cùng cùng ngôn ngữ sang validation. Kiểm tra songs.json trước khi huấn luyện. selection.json phản ánh phân chia cuối cùng. Không thêm bản phối khác của bài kiểm tra vào dữ liệu phát triển.

Chế độ thử chỉ dùng chữ từ Word làm nhãn và mốc từ nhận diện để cắt âm thanh. Chỉ chọn các câu có điểm khớp tối thiểu cùng mốc hai đầu, loại cặp sai khác nhiều. Nhãn này chưa được con người nghe duyệt. Dữ liệu thử tách biệt với manifest được duyệt bằng lệnh approve. Checkpoint được chọn theo WER trung bình trên các đoạn validation. selected-evaluation.json đo WER và CER trên bản thu kiểm tra nguyên bài. Không chấm thời gian từ lời Word thiếu mốc.

Lệnh `lyrics.selection` chạy hoặc tiếp tục hai lượt LoRA với lr và second_lr. Chọn WER thấp nhất trên validation, khi hòa ưu tiên lượt đầu rồi vòng sớm hơn. Xem validation.json và selected.pt. Lệnh `python -m lyrics.selection --backbone` thử riêng mô hình mặc định với second_lr, cùng tập phát triển, lưu trong backbone/. Khi đổi dữ liệu, dùng thư mục output mới ở phần [batch] để bảo toàn kết quả cũ. Đặt biến PYTORCH_ENABLE_MPS_FALLBACK trước các lệnh dùng MPS nếu máy cần chuyển một số phép tính sang CPU.

Để thử checkpoint small trên bản ghi mới, chạy `python -m lyrics infer "bai-hat.wav" --language vi --pilot`. Đổi vi thành en nếu hát tiếng Anh. Kết quả nằm trong runs/batch10/inference/. Lệnh này dùng selected.pt kể cả khi kết quả kém hơn mô hình gốc. Bỏ --pilot để dùng cấu hình thông thường.

Khi xuất phụ đề, timed.json lưu kết quả sau khi hiệu chỉnh mốc và xử lý lặp. Các dòng có quá nhiều từ lặp được giải mã lại theo cửa sổ ngắn. Phần [output_filter] rút gọn chuỗi cùng một chữ cái lặp ít nhất 16 lần xuống 3 lần, giữ nguyên mốc từ. comparison.json có thêm export_wer và export_cer. Điểm thí nghiệm trong selected-evaluation.json tính trước phần rút gọn ký tự để so sánh với kết quả gốc của cả hai lượt.

### So sánh LoRA trên Whisper medium

Dùng cùng manifest đã tạo. Chạy `python -m lyrics.selection --backbone` để chọn vòng theo validation rồi `python -m lyrics.pilot backbone` để so sánh hai phiên bản trên bản thu nguyên bài. Kết quả nằm trong runs/batch10/backbone/evaluation.json. Thử một bản ghi khác bằng `python -m lyrics infer "bai-hat.wav" --language vi --pilot-backbone`. Không kết hợp hai cờ thử nghiệm với nhau hoặc với --model. Mặc định vẫn dùng cấu hình trong config.toml.

### Duyệt lời Word và tự đánh dấu mốc

Mỗi thư mục của bản ghi nhập bằng songbook có trang review-document.html để nghe bản phối hoặc giọng tách với lời Word. Có thể tạo lại bằng `python -m lyrics.review runs/batch10/MA_BAN_GHI document`. Mọi mốc ban đầu đều để trống. Bật nhạc rồi bấm **Ghi mốc câu tiếp theo** khi bắt đầu từng câu. Xóa nội dung dòng thừa và bổ sung câu lặp còn thiếu. Kiểm tra mốc rồi bấm **Lưu LRC** trước khi đóng trang. LRC được tải về riêng và không thay đổi bản Word. Không đưa bài giữ riêng vào tập huấn luyện.

### Đối chiếu lại khi lời sai phiên bản

Sau infer hoặc batch alignment, chạy lệnh dưới đây cho một thư mục bản ghi. Thêm một cặp --candidate cho mỗi bài có thể có trong bản phối.

```sh
python -m lyrics.recheck runs/MA_BAN_GHI --candidate "Ca sĩ" "Tên bài" --online --align
```

Lệnh chỉ gửi nghệ sĩ và tên bài đến LRCLIB. Bỏ --online để đọc bộ nhớ đệm, thêm --refresh cùng --online để tra lại. Phần [recheck] trong config.toml đặt ngưỡng. Mỗi đoạn cần ít nhất 35 đơn vị nhận diện. Khi có khoảng trống từ 35 giây, chương trình so khớp cả bản và từng phần theo khoảng cách chỉnh sửa trên từ. Chỉ chia khi có ít nhất hai bài khác nhau, mọi phần đều đạt 0,55 và điểm gộp tăng tối thiểu 0,10. Đây là điểm tương đồng văn bản.

Kết quả tra nằm trong recheck/report.json. Bản nháp đạt ngưỡng nằm trong recheck/draft.txt. Tùy chọn --align căn từng phần trên giọng của bản ghi, bỏ mốc của bản tra cứu, giữ nguyên đoạn nhận diện chưa khớp, xuất phụ đề và trang review-recheck.html. Mở trang đó để nghe và sửa từng câu. Không dùng trực tiếp bản nháp làm nhãn đã duyệt hoặc đáp án đánh giá. Lệnh giữ nguyên Word, reference.txt, bộ train và kết quả blind.

### Chạy Medium + LoRA trong ứng dụng

Mở **HAY Editor Vocals.command** rồi vào **Nguồn & AI Lyrics**. Khi trọng số medium trong backbone/best.pt có mã SHA-256 trùng với báo cáo validation, danh sách mô hình có thêm **Medium + LoRA (thử nghiệm)**. Chọn ngôn ngữ, để trống ô lời chuẩn và bấm **Tạo lyrics từ audio**. Nếu cần căn bản lời có sẵn, chọn medium. Bản cài trong Applications giữ nguyên.

Lựa chọn mô hình được lưu trong dự án. Khi mở dự án trên máy thiếu checkpoint, ứng dụng cảnh báo và tạm chọn medium. Git chỉ lưu mã nguồn. Cần tự huấn luyện hoặc dùng trọng số cục bộ cùng validation.json tương ứng.

Có thể thử quy trình bằng Qt chạy ẩn sau khi đã cài thư viện giao diện và tạo checkpoint. Thay đường dẫn bằng một bản ghi có giọng hát. Kết quả thử được ghi vào thư mục tạm.

```sh
HAY_VOCALS="$PWD" PYTHONPATH="$PWD/editor" .venv/bin/python integration/check_lora.py "bai-hat.wav" --language vi
```

### Đo cách giải mã trên toàn bài validation

Sau khi thử backbone, chạy `python -m lyrics.decoder_eval`. Các giá trị beam lấy từ [validation_decode]. Chương trình chọn nhóm validation từ manifest sau cách ly, kiểm tra trùng với nhóm train và test cùng dấu nhận dạng bản thu. Xem runs/batch10/backbone/decoder-validation/scores.json để so sánh lỗi thay từ, chèn, bỏ sót, WER và CER. Khi thay riêng cấu hình xuất, chương trình dùng lại các lượt nhận diện hoàn tất.

Phần [output_filter] kiểm tra cụm tối đa 8 từ lặp liền ít nhất 5 lần, tổng tối thiểu 24 từ và nhanh hơn 7 từ nhận diện mỗi giây. Bộ lọc giữ lần đầu và cuối, kể cả khi câu lặp bị ngắt qua nhiều dòng. Có thể tăng ngưỡng phrase_min_rate với giọng rap nhanh. Dữ liệu thô vẫn còn trong asr.json.

### Thử mô hình mới trên tập phát triển

Các mục [trials.turbo] và [trials.large_v3] trong config.toml dùng cùng các bài phát triển của đợt huấn luyện. Từng thử nghiệm có thư mục riêng ở runs/batch10/trials/. Mô hình gốc được chấm trên toàn bộ các bài validation. Phiên bản LoRA chọn vòng tốt nhất trên các đoạn validation rồi chấm lại nguyên bài. Không đọc lời của bài kiểm tra trong các lệnh này.

```sh
export PYTORCH_ENABLE_MPS_FALLBACK=1
python -m lyrics.decoder_eval --trial turbo --pretrained
python -m lyrics.selection --trial turbo
python -m lyrics.decoder_eval --trial turbo
```

Thay turbo bằng large_v3 để thử Whisper Large V3. Xem base-validation/scores.json, validation.json và decoder-validation/scores.json. Thêm tên mới cho mỗi cấu hình huấn luyện khác để tránh xung đột với checkpoint đã lưu. Bài validation nhiều đoạn dễ nhận diện chưa chắc đại diện cho toàn bản phối, nên so sánh cả hai phép đo.

Trên GPU Apple, mục [metal] bật nạp theo vùng nhớ cho các trọng số chính thức đã có trong bộ nhớ đệm Whisper. Mã xác minh SHA-256 theo danh sách của phiên bản openai-whisper đã cài, dùng mmap và giữ phần lớn trọng số encoder ở độ chính xác của tệp. Decoder và các lớp chuẩn hóa dùng FP32. Tệp chưa có trong bộ nhớ đệm dùng bộ nạp thông thường ở lần đầu. Để tắt, đặt mapped_models = []. Cần kiểm tra lại khi nâng phiên bản Whisper do cấu trúc mô hình và thông tin đầu căn thời gian phụ thuộc vào thư viện.

```sh
python -m integration.check_mapped "trich-doan.wav" --model large-v3-turbo --language vi
```

Lệnh so sánh tuần tự hai cách nạp với cùng một đoạn ngắn có giọng. Chỉ số weights_mib là tổng số byte tham số. peak_rss là mức đỉnh tích lũy của tiến trình, không thể dùng hiệu hai lần đọc để suy ra lượng RAM tiết kiệm.

### Chốt lựa chọn trước khi chấm toàn bài

Sau khi có đủ kết quả gốc và LoRA của cùng một thử nghiệm, dùng các lệnh sau. Ví dụ này giả định đã chạy ba bước trên với --trial large_v3.

```sh
python -m lyrics.trial freeze large_v3
python -m lyrics.trial evaluate large_v3
python -m lyrics infer "thu-am-moi.wav" --language vi --trial large_v3
```

Bước freeze chỉ đọc lời validation. Chương trình kiểm tra dấu nhận dạng dữ liệu, cấu hình, điểm và tệp xuất trước khi so sánh tổng số lỗi nguyên bài. Khi bằng điểm, ưu tiên bản gốc rồi beam nhỏ hơn. choice.json giữ lựa chọn, tham số và số liệu cụ thể từng bài. Không ghi đè lựa chọn khác đã chốt. Lệnh evaluate đối chiếu danh sách bài phát triển và các bản thu giữ riêng, sau đó ghi báo cáo trong held-out/evaluation.json. Giữ nguyên các bài kiểm tra trong suốt thử nghiệm. Kết quả trên bài đã xem qua chỉ là phép đo lại.

Các lệnh benchmark và trial kiểm tra trực tiếp tệp TXT, LRC theo câu, LRC theo từ và SRT trước khi tính điểm. Để kiểm tra một thư mục khác, chạy `python -m lyrics.export_check "thu-muc-ket-qua" "mix.wav"`. Mỗi định dạng cần cùng số câu, cùng nội dung sau chuẩn hóa và mốc phù hợp với giới hạn làm tròn. Nếu đạt, export-check.json ghi số câu, số mốc từ và thời lượng. Kiểm tra cấu trúc không thể thay thế LRC do người nghe duyệt.

### Nhập từng cặp Word và nhạc

Các lệnh pair, run, align, watch và holdout nhận thêm .docx, .lrs.docx, .lrc.docx và .txt.docx cạnh tệp âm thanh. Ví dụ đặt `Bài hát.wav` và `Bài hát.lrs.docx` trong cùng thư mục. Tên tệp có thể khác kiểu viết hoa hoặc dạng tổ hợp dấu Unicode. Chương trình đọc văn bản theo đoạn và ngắt dòng, bỏ nhãn cấu trúc đặt riêng trong ngoặc vuông. Không trích bảng, hình hay lời trong ảnh. Với nhiều bản lời, ưu tiên mốc hợp lệ trong bước ghép. Khi tạo tập kiểm tra, thứ tự ưu tiên theo tên tệp là LRC, TXT và Word. Đặt một đáp án đúng trong thư mục kiểm tra. Lệnh infer luôn tách riêng, không nạp lời cùng tên.

Đã thêm python-docx và lxml vào requirements-mac.txt. Nếu đang dùng môi trường cũ, chạy lại `python -m pip install -r requirements-mac.txt`. Việc nhập từng bản không yêu cầu đủ mười bài. Lệnh songbook riêng vẫn phục vụ đợt có đúng năm WAV mỗi ngôn ngữ.

### Mở lựa chọn Large V3 trong HAY AI Editor

Mở lại **HAY Editor Vocals.command**, chọn **Nguồn & AI Lyrics** rồi chọn **large-v3 · beam 1 (thử nghiệm)**. Tùy chọn này dùng bản đã chốt trong trials/large_v3/choice.json. Để trống ô lời chuẩn. Máy có thể cần tải trọng số khi chưa có bộ nhớ đệm. Dự án lưu mã cấu hình thử nghiệm. Khi chuyển máy, cần cả choice.json và đúng trọng số nếu dùng LoRA. Trọng số và các tệp riêng không được đưa vào Git.

Có thể kiểm tra lựa chọn này ở Qt ẩn bằng lệnh `HAY_VOCALS="$PWD" PYTHONPATH="$PWD/editor" .venv/bin/python integration/check_lora.py "trich-doan.wav" --language vi --model trial:large_v3`.

## Nghe lại những đoạn lệch sau khi chấm

Sau khi chạy `python -m lyrics.trial evaluate large_v3`, chạy `python -m lyrics.differences large_v3`. Mở review-large_v3.html trong thư mục từng bản ghi. Chọn bản phối hoặc giọng đã tách rồi nhấn khoảng thời gian cần nghe. Các đoạn có nhiều phép sửa nhất đứng trước. Khi máy bỏ sót lời, trang phát khoảng trống giữa các từ lân cận. Có thể điều chỉnh phần âm thanh nghe thêm ở [review] trong config.toml. Trang này chỉ dùng để tìm lỗi sau khi chấm. Dùng review-document.html khi cần người nghe tạo mốc độc lập.

Nếu lời tham chiếu có mốc đầu câu, evaluate trả về hits và line_hits cho số lượng và tỷ lệ câu khớp trong dung sai. Các câu mất từ đầu vẫn nằm trong mẫu số. Trên các mốc đã ghép, median_absolute_seconds và p90_absolute_seconds đo sai số tuyệt đối trung vị và phân vị 90 theo hạng gần nhất. median_offset_seconds dương nghĩa là máy thường đặt mốc muộn hơn tham chiếu. Khi không ghép được mốc nào, ba chỉ số này để trống.

Thử nghiệm large_search dùng cùng mô hình Large V3, tăng tốc độ học LoRA từ 0,00002 lên 0,0001 và so sánh beam 1 với 3. Thay large_v3 bằng large_search trong ba lệnh huấn luyện và xác thực ở trên, sau đó chạy lệnh freeze. Mỗi lựa chọn đã chốt được lưu riêng.

## Chấm một bộ kiểm tra mới bằng cấu hình đã chốt

Đặt các bài mới đã nghe duyệt ở NHAC BO SUNG/Kiem tra/vi và NHAC BO SUNG/Kiem tra/en. Tạo danh sách rồi kiểm tra mã nhóm để những bản phối khác nhau của cùng một bài luôn có chung mã. Sau đó dùng tùy chọn --trial để chọn mô hình đã chốt.

```sh
python -m lyrics.holdout "NHAC BO SUNG/Kiem tra"
python -m lyrics.benchmark "NHAC BO SUNG/Kiem tra/test.jsonl" --trial large_v3
```

Lệnh này đối chiếu dữ liệu huấn luyện và xác thực, toàn bộ đợt 10 bài và các bản ghi đã có comparison.json ở thư mục runs. Chương trình kiểm tra mã nhóm, mã tệp và tín hiệu PCM, kể cả khi dùng mô hình gốc. Đổi tốc độ, phối lại hoặc nén lại có thể làm thay đổi PCM, nên vẫn cần kiểm tra nhóm bằng tay. Khi phát hiện trùng, chương trình dừng trước khi tính điểm.

Kết quả nằm ở runs/batch10/trials/large_v3/inference/benchmark.json. Các trường summary và by_language tách kết quả gộp khỏi kết quả theo ngôn ngữ. Chỉ các câu có mốc tham khảo mới tham gia điểm thời gian. Kết quả lưu mã băm của cấu hình đã chốt, danh sách và từng tệp lời. Các tệp này nằm trên máy.

## So sánh ngưỡng nghe lại

Sau khi chốt large_v3, chạy `python -m lyrics.trial freeze large_soft`. Lệnh dùng hai bài xác thực, cùng trọng số và cùng beam với large_v3. Tham số retry_relative_db ở [trials.large_soft] tăng từ 8 lên 12 dB để tìm thêm đoạn giọng nhỏ. Mức sàn tuyệt đối retry_db vẫn giữ nguyên. Các thay đổi chỉ ảnh hưởng tới những khoảng trống đủ dài sau lần nhận diện đầu tiên.

Kết quả so sánh nằm ở trials/large_soft/recovery-validation.json trong thư mục đợt huấn luyện. Chỉ khi giảm tổng số lỗi trên bài xác thực mới ghi choice.json cho cấu hình này. Nếu có choice.json, dùng `python -m lyrics.trial evaluate large_soft` để chấm lại hai bài đã giữ riêng. Chỉ dùng lại lượt nhận diện đầu khi tín hiệu giọng, trọng số và tham số nhận diện tương ứng khớp. Mỗi lần thay đổi cấu hình cần đặt tên thử nghiệm mới.

Lệnh batch trong quy trình ban đầu lưu riêng trạng thái nhận diện đầu và phiên bản bước nghe lại. Chạy lại lệnh sau khi bị ngắt để tiếp tục. Nếu thiếu một trong bốn định dạng đầu ra, chương trình xử lý lại từ kết quả nhận diện còn hợp lệ.

Hai thử nghiệm tiếp theo dùng cùng thủ tục với tên large_soft14 và large_pauses. Cả hai sử dụng ngưỡng tương đối 14 dB. Riêng large_pauses tách đoạn khi giọng nhỏ hơn mức sàn liên tục ít nhất 3 giây, giới hạn cả vùng âm thanh phụ trong từng cửa sổ. Dùng retry_break_seconds ở mục thử nghiệm để điều chỉnh. Bản Large V3 ban đầu vẫn có thể chọn trong giao diện. Nếu hai lượt huấn luyện chọn đúng cùng trọng số và tham số, giao diện chỉ hiện một lựa chọn.

Trong **HAY Editor Vocals.command** → **Nguồn & AI Lyrics**, tùy chọn **Giọng nhỏ · large-v3 · 14 dB · ngắt 3 s** tương ứng với large_pauses. Để trống ô lời chuẩn và chọn vi hoặc en. Có thể chạy trực tiếp bằng `python -m lyrics infer "bai-moi.wav" --language vi --trial large_pauses`. Thao tác này cần cấu hình đã chốt trên máy. Không thay đổi mô hình mặc định của ứng dụng.

## Tạo gói nghe ngoại tuyến

Chạy `python -m lyrics.listen runs/nghe.zip --trial large_pauses` sau khi chấm bài giữ riêng. Nếu đã chạy lyrics.differences, gói có thêm trang nghe từng đoạn lệch. Để đóng gói kết quả nhận diện riêng, chạy `python -m lyrics.listen runs/bai-moi.zip runs/MA_BAN_THU` với thư mục chứa mix.wav, vocals.wav và blind. Dùng tên ZIP mới cho mỗi lần tạo. Giải nén toàn bộ và mở Nghe-thu/index.html. ZIP chứa âm thanh và lời riêng tư, chỉ lưu trên máy.

## So sánh nhận diện theo ngôn ngữ

Thử nghiệm large_overlap bổ sung lượt nghe dài 28 giây, bắt đầu cách nhau 14 giây. Mỗi đoạn chứa 65% giọng đã tách và 35% bản phối theo biên độ. Chỉ thêm hoặc thay một từ khi có ít nhất hai cửa sổ đồng ý trong giới hạn thời gian, với đủ năng lượng trên kênh giọng. Đặt các giá trị ở [trials.large_overlap.overlap]. Khi đã có large_pauses, chạy `python -m lyrics.trial freeze large_overlap`. Mỗi cửa sổ đã hoàn tất được lưu riêng để có thể chạy tiếp sau gián đoạn.

Dùng `python -m lyrics.specialist train vi` hoặc `python -m lyrics.specialist train en` để huấn luyện hai bộ LoRA trong thư mục riêng, chỉ lấy các đoạn cùng ngôn ngữ từ manifest phát triển. Thay train bằng base hoặc lora để đo nguyên bài xác thực. Kết quả thuộc thư mục specialists trong đợt huấn luyện. Không đưa bài kiểm tra vào manifest này.

## Kiểm tra dữ liệu tham chiếu

Danh sách mới do lyrics.holdout tạo lưu SHA-256 của cả âm thanh và lời. Nếu tạo danh sách bị gián đoạn hoặc thất bại, .test.jsonl.pending chặn việc dùng nhầm danh sách cũ. Sửa cặp tệp rồi chạy lại lệnh chuẩn bị. Trong benchmark.json, input_integrity bằng pinned khi mọi cặp có mã băm từ đầu, unpinned với danh sách cũ chưa có mã băm, hoặc mixed khi có cả hai. Hệ thống kiểm tra lại toàn bộ tệp trước khi công bố điểm.

Tệp LRC có thể khai báo offset tính bằng mili giây. Số dương hiển thị sớm hơn. Mốc sai định dạng hoặc bị đẩy về thời điểm âm cần kiểm tra lại. Nếu lời tìm được khác lời cục bộ, xem conflicts trong pair.json. Cờ source conflict yêu cầu nghe duyệt trước khi dùng dữ liệu làm đáp án.

### Kiểm tra tính năng tự chọn bộ nhận diện

Sau khi nhập và tách giọng cho cả đợt, chạy `python -m lyrics.language_check`. Lệnh này sử dụng giọng tách và gợi ý từ tên tệp như khi chạy --engine auto. Sau khi đã dự đoán, chương trình mới so với ngôn ngữ trong danh sách bài. Tệp language-check.json trong thư mục đợt ghi từng lần lấy mẫu và số bài chọn đúng. Không dùng phép đo này để suy ra độ chính xác của lời hoặc thời gian.

Khi tạo lại các đoạn huấn luyện, nếu giọng tách hoặc ngôn ngữ đã thay đổi sau khi căn lời, hãy chạy lại `python -m lyrics.batch alignment` trước khi tạo manifest. Chương trình sẽ từ chối dùng mốc căn của bản cũ.
