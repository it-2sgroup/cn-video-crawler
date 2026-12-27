# cn-video-crawler

Khung crawl video từ mạng xã hội Trung Quốc: tìm link, tải bản không logo, lọc khung hình, chống trùng, ghi bảng kê CSV.

Repo không chứa chủ đề nào. Muốn crawl gì thì nói bằng dòng lệnh hoặc bằng một file chủ đề trong `D:\data\cn-video-crawler\topics\`.

## Chạy

```powershell
cd D:\project\cn-video-crawler
```

Crawl nhanh bằng từ khóa:

```powershell
python -m cn_video_crawler crawl --query "咖啡拉花教程" --query "手冲咖啡" --prefix CaPhe --max-new 50
```

Crawl theo chủ đề đã lưu:

```powershell
python -m cn_video_crawler crawl --topic <ten_chu_de> --max-new 200
```

Chạy nhiều đợt, tự mở rộng từ khóa, tới khi thư mục có đủ 500 video:

```powershell
python -m cn_video_crawler auto --topic <ten_chu_de> --target 500
```

Chỉ tải các link có sẵn:

```powershell
python -m cn_video_crawler crawl --urls-file links.txt --seeds-only --prefix TenBoLink
```

Lệnh khác: `topics` liệt kê chủ đề đã lưu; `crawl --help` và `auto --help` liệt kê mọi tham số.

## Tạo chủ đề

Chép `topic.example.json` thành `D:\data\cn-video-crawler\topics\<ten>.json` rồi điền. Chỉ `name` và `queries` là bắt buộc. Gõ sai tên trường thì chương trình báo lỗi, không bỏ qua.

- **Lọc tiêu đề:** có `must_contain_core` thì tiêu đề phải chứa một trong các từ đó. Không có thì tiêu đề được so gần đúng với từ khóa đã tìm.
- **Khung hình:** mặc định chỉ lấy video dọc (cao/rộng từ 1,12). Đặt `"vertical_only": false` hoặc `--allow-horizontal` để lấy cả video ngang.
- **Nền tảng mặc định:** Douyin, Bilibili, Zhihu, Xiaohongshu, Weibo, Ixigua, AcFun, Haokan. Kuaishou, Weishi, TikTok phải ghi rõ trong `platforms`. Không hỗ trợ YouTube.

## Kiến trúc

Lớp trong không gọi lớp ngoài; test kiểm tra điều này.

| Lớp | Việc |
|---|---|
| `cli.py` | Đổi yêu cầu của người dùng thành `Topic` |
| `app/` | `crawl` chạy một đợt, `auto` chạy tới khi đủ, `keywords` mở rộng từ khóa |
| `sources/` | Tìm link: Bilibili API, Yahoo, Baidu và 360 |
| `downloaders/` | Tải theo từng nền tảng |
| `storage/` | Lịch sử chống trùng, link hỏng, bảng kê CSV, khóa chạy |
| `infra/` | HTTP, ffmpeg, hệ điều hành |
| `domain/` | `Topic`, bộ lọc, cách đặt tên file |
| `platforms.py`, `settings.py` | Danh mục nền tảng; đường dẫn và nhịp độ chạy |

- **Thêm nền tảng:** một dòng trong `platforms.py`; nếu Kedou không tải được thì thêm một hàm và đăng ký trong `downloaders/__init__.py`.
- **Thêm bộ tìm:** một lớp kế thừa `Source`, đăng ký trong `sources/__init__.py`.

## Dữ liệu

Nằm ở `D:\data\cn-video-crawler\` (đổi bằng biến `CN_CRAWLER_DATA`):

- `topics\`: file chủ đề
- `outputs\<chủ đề>\`: video và bảng kê CSV
- `crawl_history.json`: lịch sử chống trùng chung cho mọi chủ đề, có bản `.bak`
- `skip_candidates.jsonl`: link hỏng, đợt sau bỏ qua; xóa file này nếu muốn thử lại tất cả
- `runs\`: log từng lần chạy

## Cài đặt và test

Cần Python 3.12, `ffmpeg` và `ffprobe` trong PATH.

```powershell
pip install -r requirements.txt
```

```powershell
python -X utf8 -m unittest discover -s tests -t .
```
