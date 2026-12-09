# Nhắc: build lại Docker

Ngày 2026-11-20 đã chạy `docker system prune -a` để dọn ổ C, nên **2 image của dự án đã bị xóa**:

- `ai-copilot-du-toan-xay-dung-legal-api`
- `ai-copilot-du-toan-xay-dung-graph-view`

**Không mất gì quan trọng:**
- Mã nguồn còn nguyên (ổ E không bị đụng tới).
- Volume `ai-copilot-du-toan-xay-dung_legal-state` còn nguyên, chứa `corpus.json` (732 KB, lưu ngày 16/11).

## Cần làm trước khi chạy dự án lần tới

Mở Docker Desktop, rồi chạy:

```
cd E:\laragon\www\ai-copilot-du-toan-xay-dung
docker compose up -d --build
```

Kiểm tra:
- Legal API: http://localhost:8000
- Graph view: http://localhost:3000

Lần build đầu sẽ lâu hơn bình thường vì phải tải lại các image gốc.

## Lưu ý

- Từ giờ đừng chạy `docker system prune -a` khi Docker đang tắt hết. Lệnh đó xóa image của **mọi** dự án không có container đang chạy.
- Nếu chỉ muốn dọn cache build an toàn thì dùng `docker builder prune`.
- LifeHub cũng bị xóa image (`lifehub-api`, `lifehub-app`). Volume `lifehub_pgdata` vẫn còn, chỉ cần vào thư mục LifeHub chạy `docker compose up -d --build`.

Build xong, chạy thử thấy ổn thì xóa file này.
