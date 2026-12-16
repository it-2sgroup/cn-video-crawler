# AGENTS.md — Quy tắc làm việc trong repo `cn-video-crawler`

Tuân thủ bản đồ chung tại `D:\project\AGENTS.md`:

1. **Tách biệt Code và Data:**
   - Mã nguồn nằm tại `D:\project\cn-video-crawler\`. Không lưu video `.mp4`, ảnh chụp `contact_sheets`, hay thư mục `staging*` bên trong `D:\project\cn-video-crawler\`.
   - Toàn bộ dữ liệu runtime (`crawl_history.json`, `contact_sheets\`, `outputs\`, `staging*\`) nằm tại `D:\data\cn-video-crawler\` (đọc qua biến môi trường `CN_CRAWLER_DATA` hoặc `$DATA_ROOT\cn-video-crawler` trong `cn_video_crawler/config.py`).
2. **Hỗ trợ đa ngành hàng / đa chủ đề video:**
   - Mọi chủ đề/sản phẩm mới có thể truyền trực tiếp qua CLI (`--query`, `--keywords-file`, `--must-contain`, `--exclude`, `--prefix`, `--output-dir`) hoặc tạo file cấu hình JSON trong `presets/<ten_chu_de>.json` rồi gọi `--preset <ten_chu_de>`.
3. **Bộ lọc khung dọc TikTok (`vertical_crawler.py` & `nologin_portal_crawler.py`):**
   - Mặc định chặn 100% YouTube và chỉ giữ video khung dọc `height > width` (`height / width >= 1.12`, tính cả cờ xoay `rotate 90°/270°`); có thể mở cả video ngang nếu truyền `--allow-horizontal`.
