# AGENTS.md — Quy tắc làm việc trong repo `cn-video-crawler`

Tuân thủ bản đồ chung tại `D:\project\AGENTS.md`. Cách chạy và kiến trúc: xem `README.md`.

1. **Repo chỉ là khung.** Không đưa từ khóa, tên sản phẩm, thương hiệu, nhãn hay đường dẫn riêng của một chủ đề vào code. Người dùng yêu cầu crawl gì thì dùng tham số dòng lệnh hoặc tạo `D:\data\cn-video-crawler\topics\<ten>.json` từ `topic.example.json`.
2. **Không viết script riêng cho một chiến dịch.** Thiếu tính năng thì thêm trường tùy chọn vào `Topic` để mọi chủ đề dùng được.
3. **Tách code và data.** Video, ảnh, log, lịch sử, chủ đề nằm ở `D:\data\cn-video-crawler\`. Chạy thử thì đặt `CN_CRAWLER_DATA` sang thư mục tạm để không đụng lịch sử thật.
4. **Giữ chiều phụ thuộc giữa các lớp** như bảng trong README.
5. **Mặc định chỉ lấy video dọc và không dùng YouTube.** Video ngang chỉ khi người dùng yêu cầu.
6. **Trước khi commit** chạy `python -X utf8 -m unittest discover -s tests -t .`. `tests/test_repo_clean.py` chặn từ khóa gắn cứng, đường dẫn ổ đĩa, dữ liệu trong repo và phụ thuộc sai lớp; đừng nới danh sách ngoại lệ để cho qua.
