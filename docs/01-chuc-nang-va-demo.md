# Chức năng, demo và cách đối chiếu

Tài liệu này liệt kê từng chức năng của nguyên mẫu, nơi cài đặt, và cách một đoạn demo
tương ứng với chức năng nào. Số liệu demo lấy từ snapshot đang commit; nếu tải lại dữ liệu
thì con số có thể thay đổi, nhưng luồng và loại cảnh báo giữ nguyên.

## 1. Danh sách chức năng

| Mã | Chức năng | Màn hình | Cài đặt chính |
| --- | --- | --- | --- |
| F1 | Nạp cặp mẫu (pair2 demo chính khác đơn vị, pair1 cùng đơn vị) hoặc hai file CSV; chặn dữ liệu cá nhân; hiện số hàng, SHA-256 | 1. Nạp dữ liệu | `app.screen_load`, `load.load_sample_pair`, `load.scan_upload`, `privacy.scan_dataframe` |
| F2 | Tự gợi ý / xác nhận ánh xạ cột, kiểu mã địa phương, đơn vị, so sánh đơn vị A/B (không bắt buộc cột cố định) | 2. Ánh xạ & đơn vị | `app.screen_mapping`, `app._auto_map_loaded`, `load.suggest_mapping`, `ai.suggest_mapping`, `ui.compare_units` |
| F3 | Chuẩn hóa hai bảng về cùng schema, đổi M49/ISO2/ISO3 → ISO3, parse số/năm/chiều | nền | `load.frame_from_mapping`, `normalize.normalize_frame`, `keys.normalize_code` |
| F4 | AI phát hiện lỗi từ dữ liệu thô, tự chọn `rule_id` + mức độ; kiểm tra và fallback toàn lần chạy | 3. Kết quả | `ai_detect.detect_with_ai`, `ai_detect._validate_alerts` |
| F5 | Lỗi khóa: không ánh xạ, mã–tên lệch, sai định dạng, trùng khóa (AI hoặc quy tắc dự phòng) | 3. Kết quả | `rules.key_alerts`, `rules.duplicate_alerts`, `keys.iso3_from_name` |
| F6 | Lỗi kỳ: thiếu năm ở một nguồn, cả hai nguồn đều thiếu | 3. Kết quả | `rules.period_alerts` |
| F7 | Lỗi đơn vị/giá trị/schema: khai báo khác nhau, sai bậc, % ngoài 0–100, lệch lớn, thiếu cột | 3. Kết quả | `rules.unit_alerts`, `rules.value_alerts`, `rules.schema_alerts` |
| F8 | Ghép ngoài, chống nhân dòng khi trùng khóa, gắn `quality_flag` + lý do, tính dòng mất nếu inner join | 3. Kết quả | `merge.outer_join`, `merge.deduplicate`, `rules.apply_quality_flags` |
| F9 | Duyệt kết quả: lọc, xem hàng gốc hai nguồn, lý do AI/quy tắc, bằng chứng, bảng xếp hạng, AI tùy chọn | 3. Kết quả | `app.screen_results`, `rules.explain_alert_rule` |
| F10 | Danh sách cần duyệt: bắt buộc người duyệt; quyết định Xác nhận/Bỏ qua/Cần kiểm tra; xuất CSV | 4. Duyệt cảnh báo | `app.screen_review`, `privacy.safe_export`, `audit.log_event` |
| F11 | Đánh giá Responsible AI: tiêm lỗi có đáp án, precision/recall, công bằng, chống chịu, riêng tư, an toàn, giải thích, audit, nguồn phát hiện từng seed | 5. Đánh giá | `inject.inject_pair`, `evaluate.run_all`, `scripts/run_eval.py` |
| F12 | Quản trị: snapshot + manifest, nhật ký append-only, cache AI, quyết định AI theo seed, phiên bản quy tắc | nền + 5 | `scripts/fetch_data.py`, `audit.log_event`, `ai` cache, `reports/ai_decisions/`, `config/rules.yaml` |

Mỗi cảnh báo mang đủ: `alert_id, rule_id, severity, iso3, year, source_file, source_row,
raw_rows, evidence, rule_version, decision_source`. Giao diện hiển thị tên tiếng Việt (`labels_vi`),
còn mã quy tắc vẫn giữ trong dữ liệu để truy vết.

## 2. Từng chức năng làm gì

### F1 – Nạp dữ liệu (màn 1)

- Hai chế độ: `Dùng dữ liệu mẫu` hoặc `Tải file của tôi`. Chế độ mẫu hiện hai thẻ: **Demo chính · Hai nguồn khác đơn vị** (`pair2`, nút `Nạp demo khác đơn vị`) và **Demo bổ sung · Hai nguồn cùng đơn vị** (`pair1`, nút `Nạp cặp cùng đơn vị`). Hai cặp đọc CSV mẫu trong `data/samples/` kèm `data/samples/manifest.json`; mẫu UI được cắt từ `data/raw/` bằng `scripts/build_samples.py`: giữ trọn mọi năm của các quốc gia có mặt ở cả hai nguồn, trải nhiều châu lục, trần 50 dòng/file (pair1: 50/44 dòng, BLR/TLS/SDN/CUW) và 100 dòng/file (pair2: 100/55 dòng, NGA/ARG/IND/UKR/PLW). `data/raw/` đầy đủ vẫn dùng cho đánh giá Responsible AI.
- File tải lên bị quét email, số điện thoại, số định danh, ngày sinh, tên người **trước khi** parse.
  Phát hiện là từ chối, không gọi AI, không gửi dữ liệu ra ngoài.
- Giới hạn 20 MB (`rules.yaml → max_file_mb`), từ chối file rỗng hoặc encoding lạ. CSV luôn có hàng
  tiêu đề; header lạ vẫn nạp bình thường, không bắt buộc cột cố định.
- Ngay sau khi nạp, hệ thống tự gợi ý ánh xạ: cặp mẫu dùng từ đồng nghĩa + kiểu mã trong meta;
  file tải lên gọi AI với header + tối đa 5 dòng mẫu. Nếu AI lỗi/không có key thì giữ gợi ý mặc
  định (có thể rỗng) để người dùng sửa tay ở màn 2, không chặn nạp.
- Hiển thị hai thẻ nguồn A/B: số hàng, SHA-256 rút gọn, kết quả quét riêng tư. SHA dùng để đối
  chiếu với manifest. Nút `Tiếp: Kiểm tra ánh xạ →` sang màn 2 (không tự chuyển màn).
- Ghi chú rõ: ánh xạ gửi header + 5 dòng mẫu; phát hiện gửi dữ liệu đã ánh xạ tới AI, không có
  checkbox đồng ý gửi AI riêng.

### F2 – Ánh xạ & đơn vị (màn 2)

- Bảy selectbox ánh xạ có **nhãn vai trò tiếng Việt** (Mã địa phương, Tên địa phương, Năm, Giá trị,
  Cột chỉ tiêu, Cột chiều phân tổ, Cột đơn vị; khóa nội bộ `entity_code, entity_name, year, value,
  indicator, dimensions, unit`); trong mỗi dropdown là tên cột thật trong file CSV (kể cả cặp mẫu:
  `geoAreaCode`, `countryiso3code`, `value`, …).
- Hộp so sánh đơn vị A/B ngay dưới hai thẻ: cùng đơn vị / khác đơn vị (nêu rõ A = …, B = …, cảnh
  báo sẽ chặn so sánh giá trị) / chưa đủ đơn vị.
- Gợi ý mặc định ban đầu do bước tự ánh xạ điền sẵn; từ đồng nghĩa vẫn nhận `gia_tri` là `value`.
  Người dùng có thể sửa bất kỳ selectbox nào. Cặp mẫu giữ trống `indicator`/`dimensions` để dùng
  chỉ tiêu chung của cặp và khóa ghép không lệch.
- Nút "Gợi ý ánh xạ bằng AI" gọi lại AI và điền gợi ý; cột gợi ý phải tồn tại trong file. Nút này
  không thay thế checkbox xác nhận ánh xạ của người dùng.
- Chọn kiểu mã do AI/mặc định gợi ý (`auto/m49/iso3/iso2`), đơn vị khai báo. Kiểm tra chạy trên
  toàn bộ năm có trong file, không lọc theo khoảng năm.
- Thiếu vai trò cốt lõi vẫn chạy được: hệ thống sinh `SCHEMA_COLUMN` (mức bảng/cột,
  `iso3=None, year=None`) thay vì chặn upload. Chưa tích xác nhận ánh xạ thì nút chạy bị khóa.
- Không có checkbox đồng ý gửi dữ liệu cho AI; giao diện nêu rõ dữ liệu đã ánh xạ được gửi tới
  AI khi bấm chạy.

### F3 – Chuẩn hóa

- Schema chung: `source_id, source_file, source_row, entity_code_raw, entity_name_raw, iso3,
  year, indicator, dimensions, value_raw, value, unit`.
- `source_row` là số dòng trong CSV gốc; không sửa giá trị gốc, chỉ thêm cột chuẩn hóa.
- M49 được đệm 3 chữ số rồi đổi ISO3 (`4`, `004` → `AFG`); mã vùng/tổng hợp không đổi được
  sẽ thành `iso3 = None` và bị loại khỏi phép ghép.
- Khóa ghép: `(iso3, year, indicator, dimensions)`.

### F4–F7 – Phát hiện: AI quyết định, quy tắc dự phòng (10 quy tắc, `config/rules.yaml` v1.1.0)

- `ai_detect.detect_with_ai` chia dữ liệu đã ánh xạ (giữ nguyên giá trị gốc) thành lô theo địa
  phương (tối đa 10 địa phương / ~20 dòng A+B mỗi lô, đủ hai nguồn và mọi năm trong khoảng so sánh;
  địa phương nhiều hơn 20 dòng nằm trọn trong lô riêng), gửi kèm danh mục quy tắc + ngưỡng + bảng
  tham chiếu mã/tên quốc gia chỉ của các địa phương trong lô; các lô được gửi song song tối đa 4
  (`CHUNK_MAX_WORKERS=4`) và tổng hợp theo đúng thứ tự lô. Khi chạy trên giao diện, thanh tiến
  trình cập nhật `Đã xử lý X/Y lô · Z/W dòng` sau mỗi lô (kể cả lô lấy từ cache/quyết định đã lưu).
- AI trả về danh sách cảnh báo tự chọn `rule_id` trong danh mục cấu hình và mức độ
  `BLOCK/REVIEW/INFO`. Mỗi cảnh báo chỉ gồm các trường AI phải quyết định: `rule_id`, `severity`,
  `side` (cho cảnh báo mức bảng), `rows`, `reason` — `iso3`/`year`/`source_file` do hệ thống tự dựng
  từ `rows` và `schema_issues`. Hệ thống kiểm tra schema JSON nghiêm ngặt, `rule_id` thuộc danh mục,
  mức độ hợp lệ, `rows` trỏ đúng `source_row` và `side` của lô. Mức độ AI chọn điều khiển `quality_flag`, chặn
  so sánh và loại khỏi bảng xếp hạng.
- Nếu thiếu key, API lỗi/timeout/429/JSON hỏng/cắt cụt, hoặc **bất kỳ** cảnh báo nào không hợp lệ
  (kể cả ở lô sau) thì toàn bộ lần chạy dùng bộ quy tắc dự phòng, gắn `decision_source =
  rule_fallback` và lý do trong `ai_meta.reason`; không trộn cảnh báo AI với quy tắc. Thiếu key ở
  giao diện không dùng lại cache phát hiện cũ (quyết định đã lưu của bộ đánh giá vẫn tái lập được
  offline). Phản hồi AI lỗi/không hợp lệ không được ghi vào cache; bản cache lỗi cũ bị xóa khi gặp.
  Thanh tiến trình giữ trạng thái tương ứng: hết lô, hoặc số lô đã xử lý trước khi chuyển dự phòng.
- Bản thân bộ quy tắc dự phòng vẫn giữ 10 quy tắc dưới đây; AI và quy tắc dùng chung danh mục này.
- Quyết định AI của lần đánh giá được lưu theo hash lô tại `reports/ai_decisions/` để chạy lại cho
  cùng cảnh báo/chỉ số.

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

- Thẻ tổng quan: nguồn phát hiện (AI kèm model/prompt/lô hoặc quy tắc dự phòng kèm lý do), số
  cảnh báo, BLOCK · Chặn, REVIEW · Cần duyệt, số khóa ghép được, số dòng mất khi inner join.
- Nếu so sánh đang bị chặn: callout nổi bật nêu đơn vị A/B (`PER_100_POP` vs `COUNT`) và nút
  `Xem cảnh báo đơn vị`; cảnh báo `UNIT_DECLARED_MISMATCH` (hoặc mục đầu) được mở sẵn.
- Hàng nút lọc theo nhóm lỗi kèm số lượng: **Tất cả**, **Thiếu kỳ**, **Đơn vị & giá trị**, **Sai
  khóa**, **Cấu trúc bảng**; expander "Bộ lọc nâng cao" gồm loại lỗi chi tiết, mức độ, ISO3, năm.
- Bố cục hai cột: trái là bảng cảnh báo chọn từng dòng (Mức, Loại lỗi, Phạm vi, Lý do ngắn, sắp
  xếp BLOCK trước); phải là thẻ chi tiết:
  - nhãn mức độ + nguồn quyết định, tên loại lỗi tiếng Việt, phạm vi, `alert_id`, mã quy tắc;
  - "Vì sao cảnh báo này?" + "Nên làm gì?" lấy từ `explain_alert_rule` (cảnh báo AI dùng
    `evidence.ai_reason`);
  - **Hàng gốc hai nguồn** dạng hai thẻ A/B: file + dòng CSV, mã/tên gốc, năm, giá trị gốc, đơn vị;
    nguồn không có hàng được ghi rõ; cảnh báo đơn vị hiện đơn vị khai báo A/B;
  - **Số liệu đối chiếu** hai nguồn, chênh lệch nếu `VALUE_DIFF`, `quality_flag`;
  - nút `Duyệt cảnh báo này →` (sang màn 4 với cảnh báo chọn sẵn), nút AI viết lại giải thích,
    expander "Bằng chứng kỹ thuật & ngưỡng".
- Expander cuối trang "Bảng xếp hạng sau khi loại dòng lỗi" (`BLOCK`/`MISSING`, gồm cả `BLOCK` do
  AI chọn) kèm bảng lý do bị loại.

### F10 – Duyệt cảnh báo (màn 4)

- Tiến độ `Đã duyệt X/Y`, tên người duyệt nhập một lần đầu màn; lọc danh sách `Chưa duyệt` /
  `Đã duyệt` / `Tất cả` kèm số lượng.
- Bố cục hai cột: trái là danh sách chọn từng dòng (Trạng thái, Mức, Loại lỗi, Phạm vi); phải là
  thẻ cảnh báo đang chọn với lý do, hàng gốc hai nguồn và form quyết định. Cảnh báo được chọn sẵn
  khi bấm `Duyệt cảnh báo này →` ở màn 3.
- Bắt buộc tên người duyệt; "Bỏ qua" bắt buộc lý do.
- Quyết định: Xác nhận lỗi / Bỏ qua / Cần kiểm tra thêm; lưu thời điểm UTC. Ghi xong tự chọn cảnh
  báo chưa duyệt kế tiếp nếu đang lọc `Chưa duyệt`.
- Ghi audit `review` (alert_id, decision, reviewer).
- Nạp dữ liệu mới hoặc chạy kiểm tra mới đặt lại danh sách duyệt, bộ lọc và cảnh báo đang chọn.
- Xuất danh sách duyệt và bảng ghép `merged_quality.csv` qua `privacy.safe_export`:
  chỉ cột cho phép, vô hiệu hóa công thức `= + - @`.

### F11 – Đánh giá Responsible AI (màn 5)

- Nút chạy `evaluate.run_all()`: tiêm lỗi seed 1–3 (hiệu chỉnh) và seed 101–105 (đánh giá),
  chấm điểm bằng cùng bộ phát hiện AI/quy tắc dự phòng, ghi `reports/rai_report.md`,
  `reports/metrics.json`; báo cáo có bảng nguồn phát hiện theo từng lần chạy (model, prompt,
  live/cache/recorded, lý do fallback) và không bịa chỉ số.
- Bảng: precision/recall theo nhóm, công bằng top/bottom, 7 ca chống chịu, 3 ca riêng tư,
  an toàn, giải thích, audit append-only.
- Chi tiết cách đo ở `docs/04-responsible-ai.md`.

### F12 – Quản trị

- `data/raw/manifest.json`: URL, tham số, thời điểm tải, SHA-256, số hàng, số địa phương,
  danh sách năm, mã không ánh xạ, giá trị thực tế của các chiều phân tổ.
- `data/samples/manifest.json`: quốc gia được chọn, trần dòng mỗi file, nguồn gốc `sample_of` và
  SHA-256/số hàng/số địa phương/danh sách năm của 4 CSV mẫu UI (`pair1` 50/44 dòng, `pair2`
  100/55 dòng); chỉ chép các trường mô tả mẫu, **không** chép thống kê raw (`rows_fetched`,
  `dimension_values`, …) vào manifest mẫu và không lặp `sides` trong `pairs`; sinh lại bằng
  `python scripts/build_samples.py`.
- `data/audit.sqlite3`: bảng chỉ ghi thêm; trigger chặn `UPDATE`/`DELETE`.
- Cache AI: khóa theo hash đầu vào, lưu model, thời điểm, phiên bản prompt; ghi atomic có khóa, chỉ
  lưu phản hồi AI thành công; fallback do lỗi API không bị cache và bản cache fallback cũ bị xóa
  khi gặp. Gọi AI dạng stream để tránh 504 khi model suy luận lâu.
- `data/ai_decisions/` khi chạy UI; `reports/ai_decisions/` lưu quyết định AI theo seed/chunk cho
  đánh giá tái lập được (chỉ lưu lô hợp lệ, `complete` khi cả lần chạy thành công). `rules.yaml` có
  `version`; đổi ngưỡng/mức/nhóm phải tăng version.

## 3. Đoạn demo ứng với chức năng nào

Câu mô tả demo:

> Tải hai bảng CSV → phát hiện lỗi khi ghép → hiện hàng gốc, loại lỗi và danh sách cần duyệt.
> Demo ca hai bảng dùng đơn vị khác nhau.

| Phần của câu | Chức năng | Thao tác trên giao diện | Kết quả thấy được |
| --- | --- | --- | --- |
| "Tải hai bảng CSV" | F1, F2, F3 | Màn 1 bấm `Nạp demo khác đơn vị` (pair2) hoặc tải hai CSV → `Tiếp: Kiểm tra ánh xạ →`; màn 2 kiểm tra ánh xạ tự động rồi tích xác nhận | 100 hàng A, 55 hàng B, SHA rút gọn, quét riêng tư ĐẠT, ánh xạ tự điền sẵn, callout đơn vị A/B |
| "phát hiện lỗi khi ghép" | F4–F8 | Màn 2 bấm "Chạy kiểm tra chất lượng" rồi `Xem kết quả →` | 66 cảnh báo: 1 BLOCK, 65 REVIEW; 43 khóa ghép được; 69 dòng mất nếu inner join; tiến trình 5 lô/155 dòng |
| "hiện hàng gốc" | F9 | Màn 3 chọn một cảnh báo | Thẻ hàng gốc hai nguồn A/B, kèm `source_file` + `source_row` |
| "loại lỗi" | F9 (nhãn từ F12) | Bảng cảnh báo và tiêu đề chi tiết | Cột "Loại lỗi" = tên tiếng Việt của quy tắc; caption ghi mã quy tắc; lọc theo nhóm lỗi |
| "danh sách cần duyệt" | F10 | Màn 3 bấm `Duyệt cảnh báo này →` (hoặc mở màn 4), nhập người duyệt, chọn quyết định, ghi | Tiến độ, bảng đã duyệt + 2 nút xuất CSV |
| "hai bảng dùng đơn vị khác nhau" | F6 + F8 + F9 | `pair2`: A = `PER_100_POP`, B = `COUNT` | Callout ở màn 2; màn 3 banner "Chưa thể so sánh giá trị 17.6.1 vì hai nguồn dùng đơn vị khác nhau", `UNIT_DECLARED_MISMATCH` (BLOCK) mở sẵn, không có `VALUE_DIFF` cho chỉ tiêu này |

## 4. Kịch bản demo 3 phút (pair2)

```text
Màn 1: bấm "Nạp demo khác đơn vị" (thẻ Demo chính · Hai nguồn khác đơn vị)
  → A: un_it_net_bbnd.csv 100 hàng; B: wb_it_net_bbnd.csv 55 hàng
  → SHA A b02f7556583f…, SHA B a6fd56a4d62c…; quét riêng tư ĐẠT
  → bấm "Tiếp: Kiểm tra ánh xạ →"

Màn 2: đơn vị A = PER_100_POP, B = COUNT
  → callout: "Đơn vị hai nguồn khác nhau: A = PER_100_POP, B = COUNT"
  → tích "Tôi đã kiểm tra và xác nhận…" → Chạy kiểm tra chất lượng
  → thanh tiến trình: Đã xử lý 5/5 lô · 155/155 dòng (4/5 lô nếu AI lỗi giữa chừng)
  → 66 cảnh báo (1 BLOCK, 65 REVIEW) → bấm "Xem kết quả →"

Màn 3: banner chặn so sánh, cảnh báo "Đơn vị khai báo khác nhau" mở sẵn
  → lý do: "Chỉ tiêu '17.6.1' được khai báo đơn vị A = PER_100_POP, B = COUNT."
  → nên làm gì: chọn đúng đơn vị / quy đổi trước khi so sánh
  → bấm nhóm "Thiếu kỳ", chọn một cảnh báo "Thiếu năm ở một nguồn" để xem hai hàng gốc
  → bấm "Duyệt cảnh báo này →"

Màn 4: nhập "Nguyen Van A" → chọn "Xác nhận lỗi" → Ghi quyết định
  → tải review_queue.csv và merged_quality.csv

Màn 5 (Nâng cao): xem metrics.json đã sinh, hoặc bấm chạy lại bộ tiêm lỗi
```

Phân bố cảnh báo thật của pair2 trên snapshot hiện tại:

| Loại lỗi | Số cảnh báo |
| --- | --- |
| Cả hai nguồn đều thiếu năm | 8 |
| Mã địa phương không ánh xạ | 0 |
| Thiếu năm ở một nguồn | 57 |
| Đơn vị khai báo khác nhau | 1 |

Các cảnh báo `PERIOD_GAP_BOTH`/`PERIOD_MISSING_ONE`: dữ liệu UN của series này chỉ có 2000–2024
và không liên tục cho mọi quốc gia; đây là khoảng trống thật, không phải lỗi ghép.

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
    participant R as ai_detect.detect_with_ai
    participant S3 as Màn 3
    participant S4 as Màn 4
    U->>S1: chọn pair2 / tải 2 CSV
    S1->>S1: quét PII, tính SHA
    S1->>S1: tự gợi ý ánh xạ (AI hoặc từ đồng nghĩa)
    S1-->>U: số hàng, SHA, riêng tư ĐẠT, ánh xạ ban đầu
    U->>S2: kiểm tra/sửa ánh xạ + đơn vị, tích xác nhận
    S2->>R: detect_with_ai(A, B, rules, raw A/B)
    R-->>S2: alerts (AI hoặc rule_fallback), merged, stats
    S2-->>U: cảnh báo, nguồn phát hiện, so sánh bị chặn do đơn vị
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

Kết quả mong đợi hiện tại: `--check` 4/4 OK; `pytest` 65 passed; báo cáo ghi 6 nhóm lỗi,
công bằng top/bottom, an toàn 223/223, giải thích 6304/6304 và nguồn phát hiện theo từng seed.
Lưu ý: `reports/` đang commit là kết quả lịch sử (27/28 lô/lần chạy, `rule_fallback`); chunking
~20 dòng hiện tại tạo 233 lô/lần chạy trên `data/raw/` pair1, tức khoảng 2.097 lời gọi AI cho một
lần chạy lại lạnh đầy đủ (baseline + 3 seed hiệu chỉnh + 5 seed đánh giá).
