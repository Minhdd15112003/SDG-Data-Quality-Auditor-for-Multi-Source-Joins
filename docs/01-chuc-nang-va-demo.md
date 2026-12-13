# Chức năng, demo và cách đối chiếu

Tài liệu này liệt kê từng chức năng của nguyên mẫu, nơi cài đặt, và cách một đoạn demo
tương ứng với chức năng nào. Số liệu demo lấy từ snapshot đang commit; nếu tải lại dữ liệu
thì con số có thể thay đổi, nhưng luồng và loại cảnh báo giữ nguyên.

## 1. Danh sách chức năng

| Mã | Chức năng | Màn hình | Cài đặt chính |
| --- | --- | --- | --- |
| F1 | Nạp cặp mẫu có sẵn hoặc hai file CSV; chặn dữ liệu cá nhân; hiện số hàng, SHA-256 | 1. Nạp dữ liệu | `app.screen_load`, `load.load_sample_pair`, `load.scan_upload`, `privacy.scan_dataframe` |
| F2 | Gợi ý / xác nhận ánh xạ cột, kiểu mã địa phương, đơn vị, khoảng năm | 2. Ánh xạ cột và đơn vị | `app.screen_mapping`, `load.suggest_mapping`, `ai.suggest_mapping` |
| F3 | Chuẩn hóa hai bảng về cùng schema, đổi M49/ISO2/ISO3 → ISO3, parse số/năm/chiều | nền | `load.frame_from_mapping`, `normalize.normalize_frame`, `keys.normalize_code` |
| F4 | Phát hiện lỗi khóa: không ánh xạ, mã–tên lệch, sai định dạng, trùng khóa | 3. Kết quả | `rules.key_alerts`, `rules.duplicate_alerts`, `keys.iso3_from_name` |
| F5 | Phát hiện lỗi kỳ: thiếu năm ở một nguồn, cả hai nguồn đều thiếu | 3. Kết quả | `rules.period_alerts` |
| F6 | Phát hiện lỗi đơn vị: khai báo khác nhau, nghi sai bậc 10/100/1000, % ngoài 0–100 | 3. Kết quả | `rules.unit_alerts`, `rules.value_alerts` |
| F7 | Phát hiện lệch giá trị vượt ngưỡng và lỗi schema/cột | 3. Kết quả | `rules.value_alerts`, `rules.schema_alerts` |
| F8 | Ghép ngoài, chống nhân dòng khi trùng khóa, gắn `quality_flag` + lý do, tính dòng mất nếu inner join | 3. Kết quả | `merge.outer_join`, `merge.deduplicate`, `rules.apply_quality_flags` |
| F9 | Duyệt kết quả: lọc, xem hàng gốc hai nguồn, lý do đầy đủ do quy tắc sinh, bằng chứng, bảng xếp hạng, AI tùy chọn | 3. Kết quả | `app.screen_results`, `rules.explain_alert_rule` |
| F10 | Danh sách cần duyệt: bắt buộc người duyệt; quyết định Xác nhận/Bỏ qua/Cần kiểm tra; xuất CSV | 4. Duyệt | `app.screen_review`, `privacy.safe_export`, `audit.log_event` |
| F11 | Đánh giá Responsible AI: tiêm lỗi có đáp án, precision/recall, công bằng, chống chịu, riêng tư, an toàn, giải thích, audit | 5. Đánh giá | `inject.inject_pair`, `evaluate.run_all`, `scripts/run_eval.py` |
| F12 | Quản trị: snapshot + manifest, nhật ký append-only, cache AI có metadata, phiên bản quy tắc | nền + 5 | `scripts/fetch_data.py`, `audit.log_event`, `ai` cache, `config/rules.yaml` |

Mỗi cảnh báo mang đủ: `alert_id, rule_id, severity, iso3, year, source_file, source_row,
raw_rows, evidence, rule_version`. Giao diện hiển thị tên tiếng Việt (`labels_vi`), còn mã
quy tắc vẫn giữ trong dữ liệu để truy vết.

## 2. Từng chức năng làm gì

### F1 – Nạp dữ liệu (màn 1)

- Hai chế độ: chọn `pair1`/`pair2` (đọc CSV trong `data/raw/` kèm manifest) hoặc tải hai file CSV.
- File tải lên bị quét email, số điện thoại, số định danh, ngày sinh, tên người **trước khi** parse.
  Phát hiện là từ chối, không gọi AI, không gửi dữ liệu ra ngoài.
- Giới hạn 20 MB (`rules.yaml → max_file_mb`), từ chối file rỗng hoặc encoding lạ.
- Hiển thị số hàng, SHA-256 rút gọn, kết quả quét riêng tư. SHA dùng để đối chiếu với manifest.

### F2 – Ánh xạ cột và đơn vị (màn 2)

- Bảy vai trò: `entity_code, entity_name, year, value, indicator, dimensions, unit`;
  ba vai trò bắt buộc: `entity_code, year, value`.
- Gợi ý mặc định bằng danh sách từ đồng nghĩa (`src/load.py → SYNONYMS`), kể cả tên cột đổi
  thành `gia_tri` vẫn nhận ra vai trò `value`.
- Nút "Gợi ý ánh xạ bằng AI" chỉ điền gợi ý; cột gợi ý phải tồn tại trong file, người dùng vẫn
  phải xác nhận bằng checkbox.
- Chọn kiểu mã (`auto/m49/iso3/iso2`), đơn vị khai báo, khoảng năm so sánh.
- Thiếu cột bắt buộc hoặc chưa xác nhận → `SCHEMA_COLUMN` (BLOCK) và chặn so sánh.

### F3 – Chuẩn hóa

- Schema chung: `source_id, source_file, source_row, entity_code_raw, entity_name_raw, iso3,
  year, indicator, dimensions, value_raw, value, unit`.
- `source_row` là số dòng trong CSV gốc; không sửa giá trị gốc, chỉ thêm cột chuẩn hóa.
- M49 được đệm 3 chữ số rồi đổi ISO3 (`4`, `004` → `AFG`); mã vùng/tổng hợp không đổi được
  sẽ thành `iso3 = None` và bị loại khỏi phép ghép.
- Khóa ghép: `(iso3, year, indicator, dimensions)`.

### F4–F7 – Bộ quy tắc (10 quy tắc, `config/rules.yaml` v1.0.0)

| Tên hiển thị | Mã | Mức | Nhóm đánh giá |
| --- | --- | --- | --- |
| Thiếu cột hoặc chưa xác nhận ánh xạ | `SCHEMA_COLUMN` | BLOCK | schema |
| Mã địa phương không ánh xạ | `KEY_UNMAPPED` | BLOCK | key |
| Mã và tên địa phương lệch nhau | `KEY_NAME_MISMATCH` | REVIEW | key |
| Mã địa phương sai định dạng | `KEY_FORMAT` | INFO | format |
| Trùng khóa trong một nguồn | `KEY_DUPLICATE` | BLOCK | duplicate |
| Thiếu năm ở một nguồn | `PERIOD_MISSING_ONE` | REVIEW | period |
| Cả hai nguồn đều thiếu năm | `PERIOD_GAP_BOTH` | REVIEW | period |
| Đơn vị khai báo khác nhau | `UNIT_DECLARED_MISMATCH` | BLOCK | unit |
| Nghi sai bậc đơn vị | `UNIT_SCALE_SUSPECT` | BLOCK | unit |
| Giá trị hai nguồn lệch nhau | `VALUE_DIFF` | REVIEW | unit |

Ngưỡng thật: lệch % quá **1 điểm %**; lệch tương đối quá **5%**; hệ số nghi đổi bậc
**100 / 0.01 / 1000 / 0.001 / 1 000 000** với dung sai tương đối 5%; % hợp lệ trong **0–100**.
`UNIT_DECLARED_MISMATCH` chặn toàn bộ quy tắc giá trị của chỉ tiêu đó.

### F8 – Ghép và gắn cờ

- Outer join để không mất dòng âm thầm; trùng khóa được khử trước khi ghép (giữ dòng đầu,
  toàn bộ hàng gốc nằm trong `raw_rows`/`evidence`).
- `quality_flag`: `BLOCK` > `REVIEW` > `INFO` > `MISSING` > `OK`; kèm `quality_reason`.
- Thống kê `inner_loss_total` cho biết nếu dùng inner join sẽ mất bao nhiêu dòng.

### F9 – Xem kết quả (màn 3)

- Thẻ tổng quan: số cảnh báo, BLOCK/REVIEW, số khóa ghép được, số dòng mất khi inner join,
  cảnh báo nếu so sánh giá trị đang bị chặn.
- Bảng cảnh báo có cột **Loại lỗi** (tên tiếng Việt) và **Lý do** rút gọn.
- Mở một cảnh báo: khối "Vì sao cảnh báo này?" + "Hướng xử lý" do `explain_alert_rule` sinh
  từ chính `evidence`; bên phải là số liệu hai nguồn; below là hàng gốc hai nguồn cạnh nhau;
  bằng chứng và ngưỡng nằm trong expander.
- Nút AI chỉ viết lại thành đoạn văn dài hơn, không cần để hiểu lý do.
- Bảng xếp hạng loại `BLOCK`/`MISSING`, expander "Lý do các địa phương bị loại".

### F10 – Duyệt (màn 4)

- Bắt buộc tên người duyệt; "Bỏ qua" bắt buộc lý do.
- Quyết định: Xác nhận lỗi / Bỏ qua / Cần kiểm tra thêm; lưu thời điểm UTC.
- Ghi audit `review` (alert_id, decision, reviewer).
- Xuất danh sách duyệt và bảng ghép `merged_quality.csv` qua `privacy.safe_export`:
  chỉ cột cho phép, vô hiệu hóa công thức `= + - @`.

### F11 – Đánh giá Responsible AI (màn 5)

- Nút chạy `evaluate.run_all()`: tiêm lỗi seed 1–3 (hiệu chỉnh) và seed 101–105 (đánh giá),
  chấm điểm, ghi `reports/rai_report.md`, `reports/metrics.json`.
- Bảng: precision/recall theo nhóm, công bằng top/bottom, 7 ca chống chịu, 3 ca riêng tư,
  an toàn 223/223, giải thích 178/178, audit append-only.
- Chi tiết cách đo ở `docs/04-responsible-ai.md`.

### F12 – Quản trị

- `data/raw/manifest.json`: URL, tham số, thời điểm tải, SHA-256, số hàng, số địa phương,
  danh sách năm, mã không ánh xạ, giá trị thực tế của các chiều phân tổ.
- `data/audit.sqlite3`: bảng chỉ ghi thêm; trigger chặn `UPDATE`/`DELETE`.
- Cache AI: khóa theo hash đầu vào, lưu model, thời điểm, phiên bản prompt.
- `rules.yaml` có `version`; đổi ngưỡng phải tăng version.

## 3. Đoạn demo ứng với chức năng nào

Câu mô tả demo:

> Tải hai bảng CSV → phát hiện lỗi khi ghép → hiện hàng gốc, loại lỗi và danh sách cần duyệt.
> Demo ca hai bảng dùng đơn vị khác nhau.

| Phần của câu | Chức năng | Thao tác trên giao diện | Kết quả thấy được |
| --- | --- | --- | --- |
| "Tải hai bảng CSV" | F1, F2, F3 | Màn 1 chọn `pair2` → "Nạp cặp mẫu" (hoặc tải hai CSV); màn 2 xác nhận ánh xạ | 4.424 hàng A, 2.387 hàng B, SHA rút gọn, quét riêng tư ĐẠT |
| "phát hiện lỗi khi ghép" | F4–F8 | Màn 2 bấm "Chạy kiểm tra chất lượng" | 64 cảnh báo: 12 BLOCK, 52 REVIEW; 1.905 khóa ghép được; 506 dòng mất nếu inner join |
| "hiện hàng gốc" | F9 | Màn 3 chọn một cảnh báo | Bảng hàng gốc hai nguồn cạnh nhau, kèm `source_file` + `source_row` |
| "loại lỗi" | F9 (nhãn từ F12) | Bảng cảnh báo và tiêu đề chi tiết | Cột "Loại lỗi" = tên tiếng Việt của quy tắc; caption ghi mã quy tắc |
| "danh sách cần duyệt" | F10 | Màn 4 nhập người duyệt, chọn quyết định, ghi | Bảng đã duyệt + 2 nút xuất CSV |
| "hai bảng dùng đơn vị khác nhau" | F6 + F8 + F9 | `pair2`: A = `PER_100_POP`, B = `COUNT` | `UNIT_DECLARED_MISMATCH` (BLOCK), banner "So sánh giá trị đang bị chặn: 17.6.1", không có `VALUE_DIFF` cho chỉ tiêu này |

## 4. Kịch bản demo 3 phút (pair2)

```text
Màn 1: chọn pair2 → Nạp cặp mẫu
  → A: un_it_net_bbnd.csv 4.424 hàng; B: wb_it_net_bbnd.csv 2.387 hàng
  → SHA A 15e76afabb98…, SHA B dc7b45fa9d8b…; quét riêng tư ĐẠT

Màn 2: đơn vị A = PER_100_POP, B = COUNT
  → tích "Tôi đã kiểm tra và xác nhận…" → Chạy kiểm tra chất lượng
  → 64 cảnh báo (12 BLOCK, 52 REVIEW)

Màn 3: lọc "Đơn vị khai báo khác nhau"
  → lý do: "Chỉ tiêu '17.6.1' được khai báo đơn vị A = PER_100_POP, B = COUNT."
  → hướng xử lý: chọn đúng đơn vị / quy đổi trước khi so sánh
  → chọn một cảnh báo "Thiếu năm ở một nguồn" để xem hai hàng gốc

Màn 4: nhập "Nguyen Van A" → chọn "Xác nhận lỗi" → Ghi quyết định
  → tải review_queue.csv và merged_quality.csv

Màn 5: xem metrics.json đã sinh, hoặc bấm chạy lại bộ tiêm lỗi
```

Phân bố cảnh báo thật của pair2 trên snapshot hiện tại:

| Loại lỗi | Số cảnh báo |
| --- | --- |
| Cả hai nguồn đều thiếu năm | 46 |
| Mã địa phương không ánh xạ | 11 |
| Thiếu năm ở một nguồn | 6 |
| Đơn vị khai báo khác nhau | 1 |

Sở dĩ nhiều `PERIOD_GAP_BOTH`: dữ liệu UN của series này chỉ có 2000–2024 và không liên tục
cho mọi quốc gia; đây là khoảng trống thật, không phải lỗi ghép.

## 5. Sơ đồ luồng chức năng

```mermaid
flowchart LR
    A[Nguồn A: UN SDG CSV] --> L[F1 Nạp + quét riêng tư]
    B[Nguồn B: World Bank CSV] --> L
    L --> M[F2 Ánh xạ cột, mã, đơn vị, năm]
    M --> N[F3 Chuẩn hóa schema chung]
    N --> K[F4 Lỗi khóa]
    N --> P[F5 Lỗi kỳ]
    N --> U[F6 Lỗi đơn vị]
    K --> J[F8 Outer join + chống nhân dòng]
    P --> J
    U --> J
    J --> V[F7 Lệch giá trị + schema]
    V --> Q[Gắn quality_flag]
    Q --> R[F9 Xem hàng gốc, loại lỗi, lý do]
    R --> S[F10 Danh sách cần duyệt + xuất CSV]
    R --> E[F11 Đánh giá Responsible AI]
    N --> E
    S --> T[F12 Audit + manifest + phiên bản]
```

```mermaid
sequenceDiagram
    actor U as Người dùng
    participant S1 as Màn 1
    participant S2 as Màn 2
    participant R as rules.detect_all
    participant S3 as Màn 3
    participant S4 as Màn 4
    U->>S1: chọn pair2 / tải 2 CSV
    S1->>S1: quét PII, tính SHA
    S1-->>U: số hàng, SHA, riêng tư ĐẠT
    U->>S2: xác nhận ánh xạ + đơn vị + khoảng năm
    S2->>R: detect_all(A, B, rules)
    R-->>S2: alerts, merged, stats
    S2-->>U: 64 cảnh báo, so sánh bị chặn do đơn vị
    U->>S3: lọc, mở cảnh báo
    S3-->>U: lý do, hướng xử lý, 2 hàng gốc
    U->>S4: nhập người duyệt, chọn quyết định
    S4-->>U: bảng đã duyệt + CSV xuất
```

## 6. Cách kiểm chứng không cần bấm giao diện

```powershell
# 4 snapshot khớp manifest (SHA-256, số hàng)
python scripts/fetch_data.py --check

# Toàn bộ test quy tắc, tiêm lỗi, AI, fetch
python -m pytest -q

# Sinh lại metrics + báo cáo Responsible AI
python scripts/run_eval.py
```

Kết quả mong đợi hiện tại: `--check` 4/4 OK; `pytest` 28 passed; báo cáo ghi 6 nhóm lỗi,
công bằng top/bottom, 223/223 an toàn, 178/178 giải thích.
