# CN Video Crawler — Multi-Platform Chinese Video AI Harvester (No Watermark, Any Topic)

Công cụ AI đa năng dùng chung cho **mọi chủ đề / sản phẩm / chiến dịch video**, tự động tìm kiếm song song, giải mã luồng CDN gốc **không dính logo/watermark nền tảng**, lọc chuẩn khung hình dọc **`9:16` đăng TikTok** và xuất bảng kê Excel CSV trên **10 nền tảng mạng xã hội & cổng video Trung Quốc**:
**Douyin (`抖音`) • Bilibili Shorts (`哔哩哔哩竖屏`) • Xiaohongshu / RedNote (`小红书`) • Weibo Video (`微博视频`) • Baidu Haokan (`百度好看视频`) • Kuaishou (`快手`) • Ixigua (`西瓜视频`) • Zhihu Zvideo (`知乎视频`) • AcFun (`A站`) • Weishi (`微视`)**.

---

## 1. Cấu trúc chuẩn (`D:\project` & `D:\data`)

- **Mã nguồn (Git Repo):** `D:\project\cn-video-crawler\`
  - `cn_video_crawler/vertical_crawler.py`: Động cơ chính quét & tải hàng loạt video dọc `9:16` không logo cho **bất kỳ chủ đề nào** (hỗ trợ `--preset`, `--query`, `--keywords-file`, `--must-contain`, `--prefix`, `--output-dir`, `--urls-file`).
  - `cn_video_crawler/nologin_portal_crawler.py`: Động cơ quét cổng công khai không cần đăng nhập (`Baidu Haokan` lọc trước `vodVideoHW`, `Weibo H5 API`, `Bilibili Shorts`).
  - `cn_video_crawler/downloader.py`, `discovery.py`, `analyzer.py`, `dedup.py`, `config.py`, `cli.py`.
  - `cn_video_crawler/yahoo_search.py`: tìm Yahoo bằng Chrome cố định, đọc cả bố cục máy tính và mobile, tự nghỉ khi bị từ chối.
  - `cn_video_crawler/skip_cache.py`: nhớ link hỏng để không thử lại.
  - `tests/`: chạy bằng `python -X utf8 -m unittest discover -s tests`.
  - `presets/template_topic.json`: Mẫu cấu hình JSON để tạo nhanh chiến dịch cho bất kỳ sản phẩm/ngành hàng mới nào.
- **Dữ liệu & Lịch sử chống trùng (`$DATA_ROOT\cn-video-crawler`):** `D:\data\cn-video-crawler\`
  - `skip_candidates.jsonl`: link đã thử và hỏng (video ngang, bài ảnh, lạc đề...), đợt sau tự bỏ qua. Xóa file này nếu muốn thử lại tất cả.
  - `crawl_history.json.bak`: bản sao lịch sử, tự dùng khi file chính bị hỏng.
  - `crawl_history.json`: Cơ sở dữ liệu lịch sử toàn cục (`MD5` + `vid` + `platform_id`) tránh tải trùng lặp giữa các đợt.
  - `outputs\<ten_chien_dich>\`: Nơi lưu video mặc định cho các chủ đề mới nếu không truyền `--output-dir` riêng. Preset `vslg` tích hợp sẵn cũng lưu ở đây (`outputs\vslg_9x16`), không ghi lên Google Drive; muốn lưu nơi khác thì truyền `--output-dir`.

---

## 2. Cách crawl cho bất kỳ chủ đề / sản phẩm mới nào

### Cách 1: Chạy trực tiếp bằng từ khóa trên dòng lệnh (nhanh nhất, không cần sửa code)
Ví dụ crawl 200 video dọc `9:16` chủ đề **xịt tẩy dầu mỡ nhà bếp**:
```powershell
python -u "D:\project\cn-video-crawler\cn_video_crawler\vertical_crawler.py" `
  --query "厨房重油污净" `
  --query "油烟机清洗剂测评" `
  --query "沉浸式清洁厨房" `
  --must-contain "油污,油烟机,厨房,灶台" `
  --prefix "TayDauMo" `
  --output-dir "D:\data\cn-video-crawler\outputs\tay_dau_mo_9x16" `
  --max-new 200
```

### Cách 2: Tạo file cấu hình Preset JSON cho từng ngành hàng (`presets/<ten_nganh>.json`)
Sao chép `presets/template_topic.json` thành `presets/my_product.json`, điền danh sách từ khóa tiếng Trung rồi chạy:
```powershell
python -u "D:\project\cn-video-crawler\cn_video_crawler\vertical_crawler.py" --preset my_product --max-new 300
```

### Cách 3: Tải hàng loạt từ file danh sách link Douyin / Xiaohongshu (`xsec_token`) thu thập sẵn
```powershell
python -u "D:\project\cn-video-crawler\cn_video_crawler\vertical_crawler.py" `
  --seeds-only `
  --urls-file "D:\data\cn-video-crawler\urls.txt" `
  --prefix "SanPhamMoi" `
  --output-dir "D:\data\cn-video-crawler\outputs\san_pham_moi" `
  --max-new 400
```

### Cách 4: Chạy tiếp chiến dịch Vệ Sinh Lồng Giặt (`preset vslg` tích hợp sẵn)
```powershell
python -u "D:\project\cn-video-crawler\cn_video_crawler\vertical_crawler.py" --preset vslg --max-new 300 --page-start 4
```
