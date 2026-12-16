# VSLG AI Crawler — Multi-Platform Chinese Vertical Video Harvester (No Watermark)

Hệ thống AI tự động tìm kiếm song song, giải mã luồng CDN gốc **không dính logo/watermark nền tảng**, kiểm định khung hình dọc **`9:16` đăng TikTok** và phân loại đặt tên tiếng Việt tự động trên **10 nền tảng mạng xã hội & video Trung Quốc**:
**Douyin (`抖音`) • Bilibili Vertical Shorts (`哔哩哔哩竖屏`) • Xiaohongshu / RedNote (`小红书`) • Weibo Video (`微博视频`) • Baidu Haokan (`百度好看视频`) • Kuaishou (`快手`) • Ixigua (`西瓜视频`) • Zhihu Zvideo (`知乎视频`) • AcFun (`A站`) • Weishi (`微视`)**.

---

## 1. Kiến trúc thư mục (chuẩn `D:\project` & `D:\data`)

- **Mã nguồn (Git Repo):** `D:\project\vslg-ai-crawler\`
  - `vslg_ai_crawler/mega_vertical_cn_crawler.py`: Động cơ tải quy mô công nghiệp (175+ từ khóa tiếng Trung, lọc 100% khung dọc `9:16`, chặn 100% YouTube, hỗ trợ nạp file link đã đăng nhập `--urls-file` / `--seeds-only`).
  - `vslg_ai_crawler/g1_g2_nologin_crawler.py`: Động cơ quét **không cần đăng nhập** cho Nhóm 1 (`Baidu Haokan` kiểm tra trước `vodVideoHW`, `Weibo H5 API`) & Nhóm 2 (từ khóa Xưởng OEM `1688源头厂家 / 代加工` & sản phẩm TMĐT `淘宝 / 拼多多 / 京东`).
  - `vslg_ai_crawler/downloader.py`: Trích xuất luồng `.mp4` gốc không logo (hỗ trợ cả `xsec_token` Xiaohongshu, `curl_cffi` Chrome TLS cho Bilibili, Douyin, Haokan, Weibo...).
  - `vslg_ai_crawler/analyzer.py`: Phân tích ngữ nghĩa & Gemini Vision (`contact sheet 4x4`), tự động đặt tên file tiếng Việt theo cảnh.
  - `vslg_ai_crawler/dedup.py`: Khử trùng lặp 3 tầng (`MD5` + mã `vid` gốc Douyin + lịch sử `platform_id`).
  - `vslg_ai_crawler/cli.py`: Giao diện CLI đa chế độ.
- **Dữ liệu & Lịch sử chống trùng (`DATA_ROOT`):** `D:\data\vslg-ai-crawler\`
  - `crawl_history.json`: Cơ sở dữ liệu hơn 1.170+ video đã tải (đảm bảo các lần chạy sau không bao giờ tải trùng).
  - `contact_sheets\`: Ảnh tổng hợp khung hình phục vụ kiểm định trực quan.
- **Kho lưu trữ đầu ra trên Google Drive:**
  - Kho khung dọc `9:16` TikTok: `G:\My Drive\1. VỆ SINH LỒNG GIẶT - SAIZA\3. Voice Viral - VSLG\02_ChienDich_VSLG_KhungDoc_TikTok_DaNenTang_TQ`
  - Kho riêng Cảnh 1 (Hook nhúng lồng giặt): `G:\My Drive\1. VỆ SINH LỒNG GIẶT - SAIZA\3. Voice Viral - VSLG\01_ChienDich_Hook_NhungLongGiat_NoWatermark`

---

## 2. Hướng dẫn sử dụng nhanh

### A. Quét mở rộng hàng loạt video khung dọc `9:16` TikTok (0% YouTube)
Nhấp đúp `run_vertical_tiktok_crawler.bat` hoặc chạy PowerShell:
```powershell
python -u "D:\project\vslg-ai-crawler\vslg_ai_crawler\mega_vertical_cn_crawler.py" --max-new 300 --page-start 4
```

### B. Tải nhanh từ danh sách link Douyin / Xiaohongshu (`xsec_token`) thu thập sẵn
```powershell
python -u "D:\project\vslg-ai-crawler\vslg_ai_crawler\mega_vertical_cn_crawler.py" --seeds-only --urls-file "D:\data\vslg-ai-crawler\urls.txt" --max-new 400
```

### C. Chạy chế độ Không Cần Đăng Nhập chuyên biệt (Baidu Haokan `vodVideoHW`, Weibo H5 & Xưởng OEM / TMĐT)
```powershell
python -u "D:\project\vslg-ai-crawler\vslg_ai_crawler\g1_g2_nologin_crawler.py" --max-new 150 --page-start 1
```
