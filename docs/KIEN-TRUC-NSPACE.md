# Kiến trúc AI Copilot Dự toán — triển khai trên nspace (AWS)

> Trạng thái: **bản thiết kế, chưa triển khai**. Instance: `pb-hgpnkhyubvkisdgx` (app origin `https://pb-hgpnkhyubvkisdgx.app.nspace.is/`).
> Nhánh làm việc: `nspace`.

## 1. Quyết định chính

| Hạng mục | Quyết định | Lý do |
|---|---|---|
| Triển khai | Toàn bộ trên nspace App Builder | Yêu cầu của mentor |
| Dữ liệu, đăng nhập, file | PocketBase của instance (collections, auth, file) | Có sẵn trên nspace |
| Logic phía server | Hàm JavaScript của nspace (`pb_deploy_function`) | Chạy trên nspace, không cần Python |
| Giao diện | Static frontend (HTML/JS) deploy bằng `pb_deploy_frontend` | Có sẵn |
| Mô hình AI | Portal nspace (`portal.nspace.is/v1/chat/completions`) qua `/__auth/portal-token` hoặc trong hàm server | Không dùng API key riêng |
| Tìm kiếm văn bản / RAG | `rag.nspace.is` (kho tri thức nspace) — **hoặc** bảng PocketBase + tìm kiếm từ khoá (phương án dự phòng) | Kho văn bản chính thống đã có trên nspace |
| Hạ tầng AWS | Chỉ dùng khi nspace không đáp ứng (ví dụ lưu bản vẽ DWG/IFC lớn, S3) | Thứ tự ưu tiên: nspace trước |
| Ngôn ngữ mã nguồn | JavaScript (hàm server + frontend) | Ràng buộc runtime của nspace |

**Ràng buộc quan trọng đã xác nhận từ tài liệu nspace (qua RAG):**
- Hàm server là JavaScript, **không phải Node**: chỉ có `fetch`, `secrets`, `pb`, `log`, `crypto`, `push`. Không có `require`, `process`, timer. Trạng thái không lưu giữa các lần gọi → lưu trong collection.
- Trình duyệt **không** được giữ khoá API. Mọi khoá lưu bằng `pb_set_secret`, hàm đọc qua `secrets.get('ten')`.
- Gọi dữ liệu từ trình duyệt cần `Authorization: Bearer <pocketbaseToken>` (cookie không đủ).
- Gửi email **không được phép** cho tài khoản này (`mailAuthorized=false`). Thông báo văn bản thay đổi chỉ hiển thị trong app.
- Cần **admin nspace duyệt** để dùng `/__auth/portal-token` (gọi Portal AI) trên instance này. Chưa xác minh được là đã được duyệt.

## 2. Thay thế API key bằng cơ chế nspace

| Nhu cầu | Cơ chế nspace | Trạng thái |
|---|---|---|
| Gọi LLM (Gemini/Claude…) | Portal AI qua portal-token (chọn model được phép) | Cần admin duyệt instance |
| Gọi RAG văn bản | `rag.nspace.is` qua hàm server hoặc portal token | Đã đọc được tài liệu; tìm kiếm thử chạy được (có trừ credit) |
| Đăng nhập người dùng | Magic link + mã 8 số (`pb_enable_nspace_auth`) | Công cụ chưa nạp được (xem §5) |
| Khoá dịch vụ bên thứ ba (nếu còn) | `pb_set_secret` + `secrets.get` trong hàm | Chỉ dùng khi bắt buộc |

## 3. Kiến trúc đề xuất

```
Trình duyệt (static frontend, nspace)
  ├─ Đăng nhập: magic link + mã 8 số  (/__auth/*)
  ├─ Dữ liệu: /api/collections/... + Bearer pocketbaseToken
  ├─ Chat / dự toán: gọi /__fn/<ten-ham>  (authMode: user)
  └─ Lược đồ văn bản: component vẽ đồ thị (Cytoscape.js)

Hàm server nspace (/__fn/*)  — "Legal Knowledge API" + agent
  ├─ search          → rag.nspace.is hoặc collection văn bản
  ├─ verify_citation → kiểm tra trích dẫn có tồn tại / còn hiệu lực
  ├─ graph           → đọc collection quan hệ văn bản
  ├─ norms           → tra cứu định mức (collection)
  ├─ ask_llm         → Portal AI (model cho phép)
  └─ takeoff_calc    → tính khối lượng × định mức × đơn giá (không dùng LLM)

PocketBase (dữ liệu nspace)
  van_ban, dieu_khoan, phien_ban, quan_he, dinh_muc, cau_hoi_kiem_thu,
  du_an, khoi_luong, du_toan, trich_dan_kiem_chung, ban_ve (file)
```

Nguyên tắc giữ nguyên từ README: grounding bắt buộc, Citation Guard, tách LLM khỏi tính toán, hiệu lực theo thời điểm (`as_of`), người duyệt quan hệ trước khi ghi vào đồ thị.

## 4. Phân chia theo module

- **Module 1 (Kho tri thức & lược đồ):** collection văn bản, quan hệ, định mức; hàm `search`, `verify_citation`, `graph`, `norms`; màn hình duyệt quan hệ; quy trình nạp văn bản mới.
- **Module 2 (Chat & dự toán):** giao diện chat, hàm `ask_llm` (router + legal research + citation guard), bóc tách khối lượng từ PDF bản vẽ, `takeoff_calc`, xuất Excel có cột căn cứ.
- **Dùng chung:** `shared/schemas` (JSON schema hợp đồng API), `shared/mock_data`.

## 5. Các điểm còn thiếu / chặn

1. **Xác thực App Builder (blocker):** công cụ `coworkai-app-builder__*` đang yêu cầu mã một lần gửi về email. Sau khi bạn nhập mã trong app NSpace Cowork, phiên sẽ tự tiếp tục. Đến lúc đó tôi mới gọi được `pb_enable_nspace_auth`, `pb_create_collection`, `pb_deploy_function`, `pb_deploy_frontend`.
2. **Admin duyệt portal-token** cho instance `pb-hgpnkhyubvkisdgx` — cần hỏi nspace nếu muốn gọi AI từ trình duyệt/hàm.
3. **Mô hình AI** nào được phép trên Portal — cần danh sách từ nspace.
4. **Tài liệu văn bản** trong `docs/`: có 7 văn bản dạng DOCX/PDF. Kho `chinhphu.vn` trên nspace đã có TT 38/2026 (số hiệu, ngày ban hành 26/06/2026 đã xác nhận). Cần quyết định dùng bản nào làm nguồn chuẩn (DOCX có cấu trúc tốt hơn cho phân tách điều/khoản; PDF dùng để đối chiếu).
5. **Bản vẽ DWG/IFC** lớn: nspace có giới hạn file trong PocketBase; cần xác định có dùng S3 AWS cho file bản vẽ không.
6. **Email**: không có. Cảnh báo văn bản mới chỉ trong app.

## 6. Lộ trình gợi ý (theo README, rút gọn)

1. Tuần 1 — Đăng nhập + schema collection + seed 1 văn bản (TT 38/2026) đã kiểm chứng.
2. Tuần 2 — Hàm `search`, `verify_citation`, `graph` trên dữ liệu thật; bộ 20 câu hỏi kiểm thử đầu tiên.
3. Tuần 3 — Chat có trích dẫn (`ask_llm` + Citation Guard).
4. Tuần 4–6 — Parse các văn bản còn lại, quan hệ + màn hình duyệt, lược đồ.
5. Tuần 7+ — Bóc tách bản vẽ (1 loại hạng mục: BTCT), `takeoff_calc`, xuất Excel, đánh giá.

## 7. Kiểm chứng đã làm

- Kiểm tra instance: đang chạy, PocketBase 0.39.10, chưa bật auth, chưa có collection, chưa có hàm.
- Kiểm tra endpoint: `/__auth/portal-token` trả 401 trên cả hai domain (có route, cần phiên đăng nhập; chưa xác nhận đã được duyệt).
- Tìm kiếm RAG: trả về văn bản TT 38/2026 đúng số hiệu và ngày ban hành.
- Nhánh `nspace` đã tạo từ `main`.
