# Hướng dẫn thu hoạch ảnh (gửi bạn)

Mục tiêu: ảnh **thật** của 4 lớp **cat, dog, deer, horse**, đã đưa về **32x32** đúng cách mình đang làm, để gộp vào bộ dữ liệu chung. Cuộc thi LSI Design Contest 2027, Class 1 Level 3: CNN nhỏ phân loại ảnh 32x32 trên FPGA XC7S25.

## 1. Thu ảnh gì

- Chỉ ảnh chụp thật (máy ảnh, điện thoại, camera bẫy rõ nét), chủ thể chính là con vật đúng nhãn, nhìn thấy rõ.
- Nhận: mọi giống, tư thế, kích cỡ, con non (chó con, mèo con, nai con, ngựa con).
- **Không nhận:** tranh vẽ, hoạt hình, clip-art, đồ chơi, thú nhồi bông, tượng, mô hình, sản phẩm/áo/bao bì in hình thú, poster/bìa sách có chữ, ảnh chỉ có người, phong cảnh hoặc căn phòng trống không có con vật, khung camera bẫy tối/trống.
- Dễ nhầm:
  - **deer**: hươu, nai, hươu con. Không lấy tuần lộc trang trí Giáng sinh, bò, dê, cừu, linh dương.
  - **horse**: ngựa thật. Không lấy lừa, ngựa vằn, ngựa gỗ, tượng ngựa, ảnh chỉ có người cưỡi mà không thấy ngựa.
  - **dog**: chó nhà. Không lấy sói, cáo, chó rừng.
  - **cat**: mèo nhà và mèo rừng cỡ nhỏ trông giống mèo nhà (wildcat). Không lấy sư tử, hổ, báo, linh miêu cỡ lớn, và mọi loài khác.
  - Nguyên tắc chung: chỉ giữ đúng 4 nhãn trên, loại hết con vật khác (sói, cáo, bò, dê, cừu, lừa, ngựa vằn, linh dương...).
- Không cần giới hạn hay cân bằng số lượng giữa các nhãn. Mình cân bằng lúc huấn luyện. Nên ưu tiên ảnh con vật chiếm phần lớn khung hình, vì sau khi thu về 32x32 con vật nhỏ sẽ không còn nhìn ra.
- Tránh nguồn đã bị lẫn nhiều rác: ảnh tìm trên web theo từ khoá thường lẫn 10–30% sai nhãn. Tập ảnh có gán nhãn do người kiểm (iNaturalist research-grade, Kaggle/HuggingFace/Zenodo có nhãn, Wikimedia Commons theo category) sạch hơn.
- Chỉ lấy nguồn công khai hoặc cho phép dùng nghiên cứu. Ghi lại URL và giấy phép.

## 2. Tiền xử lý về 32x32 (phải đúng thứ tự này)

1. Xoay theo EXIF.
2. Nếu ảnh có alpha, dán lên nền trắng, rồi đổi sang RGB.
3. Bỏ ảnh có cạnh ngắn < 24 px.
4. Cắt vuông ở giữa (cạnh = cạnh ngắn), rồi thu nhỏ về 32x32 bằng Lanczos có khử răng cưa.
5. Bỏ ảnh trống hoặc một màu: độ lệch chuẩn của pixel < 3.
6. Lưu PNG 32x32 RGB, không nén lossy.

Mã mẫu (Pillow + numpy):

```python
from PIL import Image, ImageOps
import numpy as np

def to32(path):
    im = ImageOps.exif_transpose(Image.open(path))
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, (255, 255, 255, 255)), im)
    im = im.convert("RGB")
    if min(im.size) < 24:
        return None
    w, h = im.size; s = min(w, h)
    box = ((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s)
    im = im.resize((32, 32), Image.LANCZOS, box=box, reducing_gap=2.0)
    return None if np.asarray(im).std() < 3 else im
```

Nếu nguồn có sẵn khung bao (bounding box) quanh con vật: cắt hình vuông cạnh bằng **2,5 lần cạnh dài của khung**, tâm ở tâm khung, rồi thu về 32x32 như trên. Cách này giữ lại chút bối cảnh xung quanh.

## 3. Cách đặt thư mục và tên

```
<TenNguon>/<label>/<ten_file>.png
```

- `label` viết thường đúng 4 giá trị: `cat`, `dog`, `deer`, `horse`.
- Mỗi nguồn là một thư mục riêng, tên nguồn không dấu, không khoảng trắng (ví dụ `Kaggle_ten-tap`, `Wikimedia_deer`).
- Tên file không trùng trong cùng thư mục.
- Mỗi nguồn kèm `README.txt` ghi URL, giấy phép, cách thu, số ảnh mỗi nhãn.

## 4. Kiểm tra trước khi gửi

- Mỗi nguồn và mỗi nhãn, lấy ngẫu nhiên khoảng 128 ảnh, ghép thành một tấm lưới (16x8) rồi nhìn bằng mắt. **Chỉ gửi nếu ≥ 95% đúng nhãn.** Nếu lẫn nhiều thì bỏ cả nguồn đó.
- Nếu có GPU thì lọc thêm bằng CLIP zero-shot (ví dụ OpenCLIP ViT-L-14), loại ảnh mà xác suất "ảnh thật của con vật" thấp so với "đồ chơi, tranh, phong cảnh trống, người". Nếu không có thì bỏ qua, mình sẽ lọc lại khi nhận.
- **Không gửi ảnh thuộc tập kiểm thử** của các bộ chuẩn: CIFAR-10 test, STL-10 test, ImageNet val, CIFAR-10.1/10.2. Cũng không gửi ảnh nào có nguồn từ ban tổ chức cuộc thi.

## 5. Gửi cho mình

- Nén thành `.tar` hoặc `.zip` chứa các thư mục nguồn ở mục 3. **Chỉ gửi ảnh 32x32**, không gửi ảnh gốc.
- Kèm một file `manifest.txt` gồm: tên nguồn, số ảnh mỗi nhãn, md5 của file nén.

## 6. Mình sẽ làm gì sau khi nhận

Trùng lặp với bộ hiện có (dedup 32x32), lọc CLIP chặt, lấy mẫu kiểm bằng mắt rồi mới đưa vào `32x32/`. Ảnh nào không qua sẽ bị xoá, không giữ lại.

## 7. Bộ hiện có (để khỏi thu trùng)

Hiện có khoảng 6,9 triệu ảnh chó, 3,4 triệu mèo, 2,9 triệu ngựa và 1,5 triệu hươu. Các nguồn lớn đã có: LSUN (cat/dog/horse), iNaturalist, GBIF, YFCC100M, DataComp1B, RedCaps, COYO, LAION, CC12M, ImageNet-1k/21k, OpenImages V7, COCO, Wikimedia Commons, Flickr, nhiều tập Kaggle và HuggingFace về thú nuôi. Danh sách đầy đủ nằm ở `_meta/final/counts_src.txt`; hỏi mình nếu cần xem nguồn cụ thể có chưa.

Ưu tiên đáng thu thêm: ảnh **hươu/nai** thật rõ nét (nhãn yếu nhất, sạch nhất còn ít), rồi ngựa và mèo từ nguồn mới, có người kiểm nhãn.
