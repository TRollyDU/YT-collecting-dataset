# LSI · Thu ảnh hươu và ngựa

## Tải URL đã được phép và tự lưu cặp ảnh

**URL YouTube → Bổ sung kết quả tìm kiếm mới vào lô** thêm các ID chưa có và quét mô tả để tìm file gốc. Lô hiện tại đã được tạo. Kết quả mới từ tìm kiếm nền chỉ được thêm khi bấm nút này. Mục **Tải hàng loạt theo quyền đã có** nhận một xác nhận chung cho nhóm Creative Commons hoặc toàn bộ lô tại thời điểm bấm. Những URL thêm sau đó không kế thừa xác nhận. Không cần dán từng URL.

Các trạng thái `checking`, `review_link` và `needs_source` lần lượt cho biết đang tra cứu, có link tham khảo hoặc chưa có nguồn tải. Video gốc Wikimedia được đối chiếu độc lập theo ID trang. Bảng riêng hiển thị các bản gốc được dẫn trong mô tả video YouTube đăng giai đoạn 2023–2026, kể cả bản gốc có ngày sớm hơn. Xem trường `credited_by` trong thông tin nguồn của cặp ảnh. Trạng thái `done` chỉ xác nhận xử lý xong, số ảnh giữ lại có thể bằng 0.

Trong mục **URL YouTube**, bấm **Kiểm tra giấy phép và tìm thêm Creative Commons** để kiểm tra các ID đã tìm theo từng nhóm 50. Tool đọc khóa từ YOUTUBE_API_KEY hoặc tệp mã hóa Windows DPAPI tại %LOCALAPPDATA%\LSI-YouTube.dpapi. Ô nhập khóa chỉ thay thế khóa đã lưu cho phiên chạy. Hạn mức có thể khiến tác vụ phải chờ. Tra cứu CC không tự thêm URL vào hàng tải.

Để thay khóa đã lưu, chạy trong Windows PowerShell bằng tài khoản sử dụng tool rồi khởi động lại tiến trình tra cứu.

    Read-Host 'YouTube API key' -AsSecureString | ConvertFrom-SecureString | Set-Content -Encoding ASCII -LiteralPath "$env:LOCALAPPDATA\LSI-YouTube.dpapi"

Dán URL hoặc ID mỗi dòng một video, nhập căn cứ quyền tải và tái sử dụng rồi xác nhận. Chỉ dùng khi có chấp thuận tải theo [quy định của YouTube API](https://developers.google.com/youtube/terms/developer-policies). File gốc và link trực tiếp do chủ video cung cấp đi qua mục **Nguồn**.

Sau khi khởi động lại máy, chạy hai lệnh bên dưới ở hai cửa sổ PowerShell từ D:\LSI để bật lại hàng đợi và bộ xử lý. Chỉ chạy một bản mỗi lệnh.

    .\tool\.venv\Scripts\python.exe -u -X utf8 tool\youtube_worker.py
    .\tool\.venv\Scripts\python.exe -u -X utf8 tool\authorized.py

Khi một video đang được xử lý, tool tải trước tối đa một video tiếp theo. Khi chờ, hai tiến trình kiểm tra hàng đợi sau 5 giây. Tiêu đề khớp từ khóa game được bỏ qua và ghi lý do game title trong yt_allowed. Mỗi video dài tối đa 20 phút, 720p (1280×720 hoặc 720×1280), 4 GiB. Hàng tải YouTube ưu tiên Shorts có tiêu đề chứa deer hoặc horse, bỏ qua livestream, bản phát lại và video thiếu thời lượng. Sau khi xử lý, bản tải tạm được xóa. Ảnh tự gán nhãn trong dataset\crop và dataset\resize cần được kiểm tra mẫu. Xem trạng thái ở mục URL YouTube. Dừng hàng đợi bằng mục Xử lý, nút tạm dừng. Nếu tiến trình xử lý đã thoát, cần chạy lại sau khi bỏ tạm dừng.

## Giao diện

Mở PowerShell trong D:\LSI và chạy

    .\tool\start.ps1

Vào http://127.0.0.1:8501. Mặc định không chạy Ollama, SpeciesNet hoặc Qwen. Máy chỉ đọc video, chọn cảnh và ghi ảnh.

## Hai thư mục ảnh đối sánh

Trong Xử lý, chọn **Chạy / tiếp tục tạo cặp ảnh** hoặc chạy `tool\.venv\Scripts\python tool\pairs.py` tại D:\LSI. Đọc video đã tải trong Commons có metadata và các tệp cục bộ đã nhập qua giao diện. MegaDetector dùng bộ xử lý đã chọn qua thử nghiệm, có dự phòng PyTorch CPU. SpeciesNet phân loại trên CPU. Không gọi Qwen. Nhãn là dự đoán, chưa kiểm duyệt. Nguồn Commons phải trùng lớp dự đoán.

- Quét cách 4 giây từ đầu đến hết video. Không giới hạn số ảnh đạt chuẩn mỗi video. Các ảnh phải cách nhau ít nhất 3 giây, khác nhau theo pHash và SSIM của cả khung lẫn vùng trung tâm. Chấp nhận nhiều con cùng loài và ưu tiên chủ thể lớn, rõ. Bỏ cảnh phát hiện đồng thời cả hươu và ngựa. MegaDetector từ 0,70 và SpeciesNet từ 0,90. Giữ khung vuông 2,5× khi có thể, dịch khung vào trong hoặc giảm còn tối thiểu 1,2× khi thiếu biên. Loại khung bao chạm mép. Xem hệ số thực trong trường scale của pairs.jsonl.
- Mở **Duyệt mẫu** để kiểm tra rõ đầu và thân, đúng loài, ảnh nhỏ vẫn nhận ra được. Ảnh chờ nằm trong SQLite, không thuộc dữ liệu chính. Khi duyệt, dataset/crop và dataset/resize chứa cùng cấu trúc deer, horse. Hậu tố là _crop.png và _resize.png. Thời điểm gốc trong pairs.jsonl tính bằng giây.
- Sau mỗi lượt chạy, `tool\.venv\Scripts\python tool\verify_pairs.py` kiểm tra pixel, tên và kích thước của toàn bộ cặp, cập nhật preview.jpg (100 cặp đầu) và thông tin tác giả, giấy phép trong credits.txt. Khi sử dụng lại cần giữ thông tin nguồn và tuân thủ giấy phép tương ứng.

## Chỉ lấy ảnh

1. Trong **Xử lý**, nhập đường dẫn tuyệt đối của video đã được phép dùng, bấm **Thêm file để cắt**. Hoặc nhập CSV ở **Nguồn**. Danh sách tìm kiếm YouTube chỉ chứa thông tin video.
2. Bấm **Chạy / tiếp tục**. Kết quả ở D:\LSI\dataset\Youtube\unverified. PNG là ảnh vuông cắt giữa 32×32, JPG cùng tên giữ bối cảnh với cạnh dài tối đa 768 px. Tên gồm thời điểm tính bằng micro giây và tiền tố SHA-256. Tối đa 50 ảnh mỗi video. Khi tiếp tục, video dở được đọc từ đầu, ảnh cùng tên được giữ nguyên.
3. Lấy ảnh trực tiếp trong thư mục. Chưa gán nhãn, chưa căn theo con vật, có thể có ảnh trống hoặc cắt mất chủ thể. Mục Xuất chỉ dành cho lô có nhãn đã duyệt.

## Kiểm tra tùy chọn trên Colab

- Mở LSI_Colab.ipynb trên https://colab.research.google.com/ và chọn GPU T4 miễn phí nếu khả dụng. Chạy ô đầu để chọn một vài JPG được phép đưa lên Google. Bỏ qua ô đầu và chạy ô thứ hai trong phiên mới để thử [ảnh ngựa Darknet](https://github.com/pjreddie/darknet/blob/master/data/horses.jpg). Ô cuối tải results.json.
- Từ PowerShell trong tool, chạy .\colab.ps1 với Ubuntu-24.04 WSL. Đăng nhập Google theo hướng dẫn của CLI. Chỉ thử ảnh ngựa công khai trên máy ảo T4. Không tự gửi dataset hoặc API key. Kiểm tra hạn mức miễn phí trước khi chạy.
- Qwen3-VL 2B chỉ dự đoán nhãn cho JPG toàn cảnh. Kết quả không tự đưa vào dataset đã duyệt.

## Chế độ AI cũ, chỉ khi chủ động bật

Khởi động với .\start.ps1 local-ai rồi dùng collector.py local-ai 100 cho các nguồn có giấy phép và ngày đăng. Lệnh run luôn chỉ cắt ảnh. Phần kiểm duyệt dưới đây chỉ áp dụng với chế độ cũ.

## Quy trình

1. **Nguồn** — nhập khóa YouTube Data API v3 hoặc đặt biến môi trường YOUTUBE_API_KEY rồi tìm 1 trang hoặc 10 trang tự động. Lịch tự động duyệt theo tháng và từ khóa, lưu trang kế tiếp. Khi hết hạn mức, tác vụ tự động thử lại sau một giờ. Dữ liệu tìm kiếm tạm được dọn khi mở app hoặc tìm tiếp sau 29 ngày. Tải CSV danh sách nguồn.
2. **Nhập** — chỉ nhập nguồn đã có phép sử dụng. Xác nhận ID 11 ký tự, ngày đăng gốc theo UTC, giấy phép và đường dẫn tệp gốc hoặc HTTPS trực tiếp từ người cấp quyền. Điền bằng chứng độc lập, không giữ các dòng chưa đủ điều kiện. Không nhập link xem YouTube, link chuyển hướng hoặc link không tin cậy. Đường dẫn lưu trong SQLite cục bộ, tránh chia sẻ tệp này. Có thể bỏ qua tìm kiếm và nhập trực tiếp CSV UTF-8. Tên cột cố định.

       id,day,license,path
       abcdef12345,2025-10-03,Creator permission ref 23,D:\Videos\clip.mp4

3. **Xử lý** — thử trước 100 video, chọn nguồn cân đối bằng CSV. Nhấn Cập nhật xem trạng thái. Mỗi khung được lấy cách 2 giây hoặc ở cảnh mới. Tối đa 50 ảnh mỗi video. MegaDetector từ 0,60, SpeciesNet từ 0,90 (biến LSI_CONF). Chỉ lấy nhãn khớp Qwen và qua kiểm tra độ rõ. Giữ hươu/nai, hoẵng, wapiti, loại moose và tuần lộc. Dùng FFmpeg qua PyAV. Nếu không đủ biên cho crop 2,5×, ảnh sẽ bị loại. Tạm dừng có hiệu lực khi xong lượt AI hoặc khối tải đang chạy. Link trực tiếp tải lại khi tiếp tục, phần giải mã tiếp tục từ timestamp. Xử lý giữ nguyên file do người dùng cấp.
4. **Duyệt mẫu** — khi đạt 10.000 ứng viên đầu mỗi lớp, sau đó mỗi 50.000, worker dừng để duyệt. Có thể chốt lô nhỏ khi kết thúc hoặc khi thử. Kiểm tra cảnh cắt gần, cắt chuẩn và ảnh 32×32, đánh dấu mọi ảnh sai, khó phân biệt, nhân tạo hoặc bị cắt mất phần quan trọng. Hai ảnh lớn là bản xem trước tạo từ JPEG 256 px. PNG được tạo trực tiếp từ ảnh gốc. Xác nhận từng trang. Lô dưới 500 ảnh kiểm toàn bộ và không chấp nhận lỗi. Lô lớn lấy ngẫu nhiên 500 ảnh, tối đa một lỗi. Đây là kiểm định mẫu, không đảm bảo mọi ảnh. Ảnh lỗi và lô trượt bị chặn xuất. Nếu trượt, kiểm tra nguyên nhân và hiệu chỉnh trước khi tiếp tục với nguồn mới. Lô bị loại vẫn lưu để đối chiếu trùng. Bấm chạy tiếp sau duyệt.
5. **Xuất** — mỗi lượt xuất toàn bộ lô đạt vào thư mục mới trong dataset\Youtube\exports. Kiểm tra nhật ký đến khi hiện đường dẫn và quality_report.csv. Mỗi TAR chứa tối đa 10.000 PNG, thư mục YouTube_YYYY/deer hoặc horse và README. File Parquet cùng tên lưu metadata, cột info là JSON, bbox chuẩn hóa x,y,w,h từ góc trái trên. Không gộp hai lần xuất đầy đủ. Cần chừa dung lượng cho bản xuất. Không xóa state.sqlite vì chứa ảnh và tiến độ.

## Dòng lệnh

Sau khi bật dịch vụ AI, chạy trong D:\LSI\tool

    .venv\Scripts\python collector.py discover 10
    .venv\Scripts\python collector.py import sources.csv
    .venv\Scripts\python collector.py hashes old_sha256.txt
    .venv\Scripts\python collector.py run 100
    .venv\Scripts\python collector.py pause
    .venv\Scripts\python collector.py run -1
    .venv\Scripts\python collector.py export
    .venv\Scripts\python test_tool.py

- Chỉ mục cũ tùy chọn, mỗi dòng một SHA-256 hex của đúng 3072 byte RGB 32×32 theo thứ tự hàng, không phải hash file PNG. Nên nhập trước khi chạy. counts_src.txt không chứa hash. Lọc gần trùng trong dữ liệu mới dùng pHash và SSIM, có thể lọt bản cắt khác. Khi chia train/validation, nhóm theo src và giữ các bản đăng lại cùng tập.
- Xem [hướng dẫn cài đặt](../README.md) để tạo môi trường Python. Chỉ chế độ Qwen cũ cần Ollama Windows portable trong ollama và qwen3-vl:8b trong models. Không đăng công khai khóa, dữ liệu hoặc model.


## Đo tốc độ MegaDetector

Chạy trong thư mục tool. Lệnh đầu xuất trọng số MegaDetector hiện có. Lệnh sau so sánh 9 khung hình ngang và dọc sau một lượt làm nóng. Chuẩn bị hai video mẫu được phép dùng trong dataset/Commons, đặt tên 131219648.webm và 141254251.webm theo cấu hình thử nghiệm. Chọn clip dài ít nhất 6 giây có chuyển động và chứa hươu hoặc ngựa. Các tệp này không đi kèm mã nguồn.

    .\.venv\Scripts\python.exe detector_runtime.py export
    .\.venv\Scripts\python.exe detector_runtime.py

Khi khởi động, tool đọc detector_bench.json. Chỉ chuyển sang ONNX nếu nhanh hơn PyTorch ít nhất 10% và cùng số phát hiện trên ngưỡng 0,60, cùng lớp, sai lệch điểm và tọa độ chuẩn hóa dưới 0,01. Thời gian đo chỉ gồm bước phát hiện, chưa gồm phân loại SpeciesNet, tải và đọc video.
