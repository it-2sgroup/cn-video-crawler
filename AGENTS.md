# AGENTS.md — Quy tắc làm việc trong repo `vslg-ai-crawler`

Tuân thủ bản đồ chung tại `D:\project\AGENTS.md`:

1. **Tách biệt Code và Data:**
   - Toàn bộ mã nguồn nằm tại `D:\project\vslg-ai-crawler\`. Không lưu video `.mp4`, ảnh chụp `contact_sheets`, hay thư mục `staging*` bên trong `D:\project\vslg-ai-crawler\`.
   - Toàn bộ dữ liệu runtime (`crawl_history.json`, `contact_sheets\`, `staging*\`) nằm tại `D:\data\vslg-ai-crawler\` (đọc qua biến môi trường `VSLG_DATA` hoặc `$DATA_ROOT\vslg-ai-crawler` trong `vslg_ai_crawler/config.py`).
2. **Đích lưu video trên Google Drive:**
   - Tuyệt đối không ghi đè hoặc đưa file vào các thư mục gốc sẵn có của người dùng trong `G:\My Drive\1. VỆ SINH LỒNG GIẶT - SAIZA\`.
   - Chỉ ghi vào các thư mục chiến dịch riêng dưới `3. Voice Viral - VSLG\` (`00_AI_Crawled_NoWatermark`, `01_ChienDich_Hook_NhungLongGiat_NoWatermark`, `02_ChienDich_VSLG_KhungDoc_TikTok_DaNenTang_TQ`) và luôn tải/probe trên ổ cứng cục bộ `D:\data\vslg-ai-crawler\staging*` trước khi `shutil.move` sang `G:\My Drive`.
3. **Bộ lọc chiến dịch khung dọc TikTok (`mega_vertical_cn_crawler.py` & `g1_g2_nologin_crawler.py`):**
   - Chặn cứng 100% YouTube (`0% YouTube`).
   - Kiểm tra 100% khung hình dọc qua `ffprobe` tính cả cờ xoay `rotate 90°/270°` (`height > width`, `height / width >= 1.12`).
