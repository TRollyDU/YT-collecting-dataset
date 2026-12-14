# YT Collecting Dataset

Công cụ Windows thu thập ảnh **hươu/nai** và **ngựa** từ video được phép sử dụng. MegaDetector tìm con vật, SpeciesNet dự đoán loài. Tool lưu ảnh cắt vuông và bản PNG RGB 32×32 cùng tên gốc để đối chiếu.

Xem [Hướng dẫn thu hoạch ảnh](HUONG_DAN_THU_HOACH.md) để chọn ảnh cho bốn lớp, chuẩn hóa ảnh 32×32, kiểm tra nhãn và đóng gói dữ liệu. Khi đối chiếu, lưu ý tool có thể dịch tâm hoặc giảm kích thước khung cắt khi thiếu biên. Hướng dẫn gốc yêu cầu khung cắt đặt tại tâm con vật với cạnh bằng 2,5 lần cạnh dài của khung bao.

## Cài đặt

Dùng PowerShell trên Windows, Git, [uv](https://docs.astral.sh/uv/) và Python 3.12. Cài Node.js nếu sử dụng phần tải YouTube. Worker tự tạm dừng khi ổ lưu dữ liệu còn dưới 20 GiB.

```powershell
git clone https://github.com/TRollyDU/YT-collecting-dataset.git
cd YT-collecting-dataset
uv venv tool\.venv --python 3.12
uv pip install --python tool\.venv\Scripts\python.exe -r tool\requirements.txt
.\tool\start.ps1
```

Mở [giao diện trên máy](http://127.0.0.1:8501). Lần chạy AI đầu cần kết nối mạng để tải trọng số SpeciesNet nếu chưa có trong cache. Mặc định nhận diện bằng CPU. Có thể [đo tốc độ và bật ONNX DirectML](tool/README.md#đo-tốc-độ-megadetector) trên GPU tương thích. Qwen và Colab là tùy chọn.

## Chạy thử với video có sẵn

1. Vào **Nguồn**, nhập ID video, ngày đăng, căn cứ sử dụng và đường dẫn tuyệt đối đến file gốc. Có thể nhập CSV theo mẫu trong [hướng dẫn chi tiết](tool/README.md).
2. Vào **Xử lý**, chọn **Chạy / tiếp tục tạo cặp ảnh**. Xem kết quả trong **Duyệt mẫu** và giữ những ảnh phù hợp.
3. Đối chiếu hai thư mục bên dưới. Kiểm tra nhãn trước khi dùng để huấn luyện.

| Đường dẫn | Nội dung |
|---|---|
| `dataset/crop/{deer,horse}/*_crop.png` | Ảnh cắt quanh con vật |
| `dataset/resize/{deer,horse}/*_resize.png` | Ảnh RGB 32×32, Lanczos |
| `dataset/pairs.jsonl` | Nhãn, nguồn, thời điểm, khung bao và điểm nhận diện |
| `dataset/Youtube/` | SQLite, hàng đợi và video tạm trên máy |

## Xử lý tự động

Dùng **URL YouTube** để tìm theo giấy phép, quản lý lô và xác nhận quyền sử dụng. YouTube Data API key chỉ cần cho các chức năng tra cứu. Không đưa khóa hoặc thông tin xác thực vào Git. Chỉ tải khi có đủ quyền theo [quy định YouTube API](https://developers.google.com/youtube/terms/developer-policies).

Mở hai cửa sổ PowerShell tại thư mục repo và chạy mỗi lệnh trong một cửa sổ. Dùng chế độ này riêng với chế độ duyệt tay vì chúng dùng chung khóa xử lý.

```powershell
.\tool\.venv\Scripts\python.exe -u -X utf8 tool\youtube_worker.py
.\tool\.venv\Scripts\python.exe -u -X utf8 tool\authorized.py
```

- Hàng tải YouTube lọc tiêu đề game, bỏ livestream, giới hạn 720p và 20 phút. Tool tải trước một video và dọn bản tạm sau xử lý.
- Worker quét cách 4 giây, lọc theo độ rõ, khung bao, pHash và SSIM. Mọi ảnh khác biệt đạt ngưỡng đều được lưu tự động. Nhãn có thể sai.
- Worker cũng tìm bản video được cấp phép trên Wikimedia Commons. Xem [cách quản lý nguồn, tạm dừng và kiểm tra ảnh](tool/README.md).

## Kiểm thử

Chạy từng script riêng trong thư mục `tool`. Các bài thử dùng dữ liệu tạm và mô phỏng dịch vụ bên ngoài.

```powershell
cd tool
.\.venv\Scripts\python.exe test_pairs.py
.\.venv\Scripts\python.exe test_authorized.py
.\.venv\Scripts\python.exe test_tool.py
```

Mã nguồn dùng [giấy phép MIT](LICENSE). Video, ảnh, mô hình và dịch vụ bên thứ ba có điều khoản riêng.
