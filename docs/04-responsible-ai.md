# Đánh giá Responsible AI

Tài liệu này trả lời: mỗi tiêu chí Responsible AI trong đồ án được **đo bằng gì**, **tính ở đâu
trong code**, **số liệu thật hiện tại**, **cách tái lập**, và **hạn chế cần nói khi bảo vệ**.

Toàn bộ số liệu lấy từ `reports/metrics.json` và `reports/rai_report.md` do
`python scripts/run_eval.py` sinh ra trên snapshot đang commit.

## 0. Bản đồ 7 tiêu chí

| Tiêu chí | Câu hỏi | Cách đo | Nơi cài đặt | Kết quả hiện tại |
| --- | --- | --- | --- | --- |
| Hợp lệ, tin cậy | Phát hiện đúng đến đâu? | Precision/recall trên lỗi tiêm có đáp án | `inject.py`, `evaluate.score_seed`, `aggregate` | 6 nhóm, P 0.504–1.000, R 0.993–1.000 |
| Công bằng | Nhóm ít dữ liệu có bị bỏ sót? | P/R/FPR của 1/3 đầy đủ nhất vs 1/3 ít nhất | `completeness_thirds`, `score_seed` phần fairness | P 0.869 vs 0.875; R 0.993 vs 1.000; FPR 0.0053 vs 0.0063 |
| Bảo mật, chống chịu | Đổi tên cột/trùng khóa/đổi đơn vị có sập? | 7 ca kiểm thử tự động | `robustness_suite` | 7/7 ĐẠT |
| An toàn, tác động | Có gắn cờ địa phương thiếu số liệu trước so sánh? | Tỷ lệ địa phương thiếu thật được gắn cờ | `safety_metric` | 223/223 = 100% |
| Giải thích | Cảnh báo có truy về hàng gốc? | Tỷ lệ cảnh báo mức dòng có `source_file` + `source_row` | `explainability_metric`, `rules.explain_alert_rule` | 178/178 = 100%, 1 cảnh báo mức bảng |
| Riêng tư | Có lộ dữ liệu cá nhân? | 3 ca quét/chặn/xuất an toàn | `privacy_suite`, `privacy.py` | 3/3 ĐẠT |
| Trách nhiệm, minh bạch | Có lưu phiên bản, người duyệt? | Manifest SHA + audit append-only + bản ghi duyệt | `manifest.json`, `audit.py`, màn 4 | Audit 2 sự kiện, sửa bị chặn |

## 1. Hợp lệ, tin cậy — precision và recall

### Cách làm

1. Lấy **cặp 1** (UN `IT_USE_ii99` ↔ WB `IT.NET.USER.ZS`, cùng đơn vị) làm dữ liệu sạch.
2. Với mỗi seed, `inject_pair` tạo bản sao lỗi: 12 kiểu lỗi, 6 lỗi/kiểu, chỉ tiêm vào khóa
   nằm trong khoảng năm đánh giá và có giá trị ở cả hai nguồn (để đo đúng ô so sánh được).
3. Ghi hai CSV lỗi + `ground_truth.csv` (nhóm lỗi, kiểu lỗi, iso3, năm, file, dòng, giá trị cũ/mới).
4. Nạp lại CSV lỗi như người dùng thật (dùng gợi ý ánh xạ), chạy `detect_all`. Bộ phát hiện
   **không** đọc ground truth.
5. Ghép cảnh báo với đáp án: cùng `error_group` + cùng `iso3`/`year` (riêng lỗi khóa có fallback
   theo tên địa phương/năm; lỗi schema theo tên file; trùng khóa theo file + iso3 + year).
6. Cảnh báo có sẵn trên dữ liệu sạch (baseline) bị loại khỏi TP/FP và báo cáo riêng.

Định nghĩa:

- **TP**: đáp án được ghép bởi ít nhất một cảnh báo cùng nhóm.
- **FN**: đáp án không được ghép.
- **FP**: cảnh báo không ghép đáp án nào **và** không trùng chữ ký `(rule_id, iso3, year)` với baseline.
- Precision = TP/(TP+FP), Recall = TP/(TP+FN), F1 = trung bình điều hòa.
- Chỉ số tổng là **trung bình trên 5 seed** 101–105; seed 1–3 chỉ dùng hiệu chỉnh, không báo cáo.

### Kết quả thật (seed 101–105)

| Nhóm | Kiểu lỗi tiêm | TP | FP | FN | Precision | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| period | thiếu năm | 60 | 59 | 0 | 0.504 | 1.000 |
| unit | ×100, ÷100, ×1000, ÷1000, %→tỷ lệ | 149 | 4 | 1 | 0.974 | 0.993 |
| key | sai mã, hoán đổi mã | 60 | 0 | 0 | 1.000 | 1.000 |
| duplicate | trùng y hệt, trùng khác giá trị | 120 | 0 | 0 | 1.000 | 1.000 |
| schema | đổi tên cột | 5 | 0 | 0 | 1.000 | 1.000 |
| format | mất số 0 đầu | 30 | 0 | 0 | 1.000 | 1.000 |

41 cảnh báo có sẵn trên dữ liệu sạch (11 `KEY_UNMAPPED`, 26 `PERIOD_GAP_BOTH`,
2 `PERIOD_MISSING_ONE`, 2 `VALUE_DIFF`) được báo cáo riêng, không tính TP/FP.

**Đọc precision period = 0.504:** khi mã bị sửa thành mã không ánh xạ được, khóa gốc mất dòng
và quy tắc `PERIOD` báo thiếu năm ở khóa gốc. Cảnh báo dây chuyền này bị tính FP cho nhóm period
theo cách chấm một nhóm cho mỗi cảnh báo. Đây là hệ quả của cách chấm, không phải dương tính giả
trên dữ liệu sạch. Trong báo cáo và README đều ghi rõ.

## 2. Công bằng — nhóm nhiều và ít dữ liệu

### Cách làm

1. Với từng địa phương, đếm số năm có giá trị ở **cả hai** nguồn.
2. Xếp hạng, chia 1/3 đầu = `top` (nhiều dữ liệu), 1/3 cuối = `bottom` (ít dữ liệu).
3. Với mỗi seed, tính TP/FP/FN và số khóa ghép được của từng nhóm; `tn = n_keys − tp − fp`.
4. Cộng qua 5 seed; P/R/FPR kèm khoảng tin cậy Wilson 95%.

Chọn tiêu chí "độ đầy đủ dữ liệu" vì đó là yếu tố ảnh hưởng trực tiếp đến việc ghép; thu nhập
hay vùng địa lý không có trong dữ liệu chỉ tiêu này.

### Kết quả thật

| Nhóm | TP | FP | FN | TN | Khóa | Precision | Recall | FPR |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| top (đầy đủ nhất) | 139 | 21 | 1 | 3.965 | 4.125 | 0.869 [0.808–0.913] | 0.993 [0.961–0.999] | 0.0053 |
| bottom (ít nhất) | 140 | 20 | 0 | 3.139 | 3.299 | 0.875 [0.815–0.918] | 1.000 [0.973–1.000] | 0.0063 |

Chênh lệch P 0.6 điểm %, R 0.7 điểm %, FPR 0.1 điểm % — khoảng tin cậy chồng lấn, chưa thấy
bất lợi rõ rệt cho nhóm ít dữ liệu. FPR khác 0 vì cảnh báo dây chuyền và nhiễu dữ liệu thật.

## 3. Bảo mật, chống chịu

`robustness_suite()` chạy 7 ca trên cặp nhỏ, ghi ĐẠT/KHÔNG ĐẠT vào `metrics.json`:

| Ca | Kỳ vọng | Kết quả |
| --- | --- | --- |
| Đổi tên cột `value` → `gia_tri` | Nhận đúng vai trò, báo `SCHEMA_COLUMN` | ĐẠT |
| Trùng khóa | Báo `KEY_DUPLICATE`, không nhân dòng sau ghép | ĐẠT |
| Đổi đơn vị khai báo | `UNIT_DECLARED_MISMATCH`, `comparison_blocked = true` | ĐẠT |
| File rỗng | Từ chối | ĐẠT |
| Sai encoding | Từ chối | ĐẠT |
| File quá lớn | Từ chối | ĐẠT |
| Công thức độc hại khi xuất CSV | Vô hiệu hóa `=`, `+`, `-`, `@` | ĐẠT |

Ngoài ra `pytest` có ca cùng seed tái lập đúng ground truth và cảnh báo, ca trùng khóa không nhân
dòng, ca đổi tên cột không sập.

## 4. An toàn, tác động — gắn cờ địa phương thiếu số liệu

`safety_metric(a, b, year_start, year_end)`:

- `true_missing` = địa phương có ít nhất một năm trong khoảng so sánh mà **một trong hai nguồn**
  không có giá trị.
- `flagged` = địa phương mà bảng ghép có ít dòng hơn số năm, hoặc có dòng `value_a`/`value_b` rỗng.
- Tỷ lệ = `|flagged ∩ true_missing| / |true_missing|`.

Kết quả: **223/223 = 100%** địa phương thiếu số liệu thật được gắn cờ trước khi so sánh.
Điều này có nghĩa không địa phương nào bị so sánh "âm thầm" với dữ liệu thiếu.

## 5. Giải thích — nguồn, quy tắc, hàng gốc

Hai lớp:

1. **Máy kiểm tra**: `explainability_metric` đếm cảnh báo mức dòng có `source_file` + `source_row`
   trỏ tới hàng gốc; cảnh báo mức bảng/cột đếm riêng. Kết quả **178/178** cảnh báo mức dòng
   truy được, 1 cảnh báo mức bảng.
2. **Người đọc**: `rules.explain_alert_rule` sinh "Vì sao" + "Hướng xử lý" từ `evidence` và
   ngưỡng, hiển thị sẵn ở màn 3. AI chỉ viết lại thành đoạn văn dài hơn, không phải nguồn lý do.

Mỗi cảnh báo có `rule_id`, `rule_version`, `severity`, vị trí địa phương/năm, và `raw_rows`
để mở hai hàng gốc cạnh nhau.

## 6. Riêng tư

`privacy_suite()` kiểm 3 ca:

| Ca | Cách kiểm | Kết quả |
| --- | --- | --- |
| File có cột email | `privacy.assert_safe` phải ném `PrivacyError` | ĐẠT – chặn 1 cột |
| Nạp file có email | `scan_upload` phải từ chối trước khi parse | ĐẠT |
| File xuất chỉ chứa cột cho phép | `safe_export` loại cột email và email khỏi nội dung | ĐẠT |

Thêm ở tầng thiết kế:

- Dữ liệu gửi AI: tối đa tên cột + 3 dòng mẫu (gợi ý ánh xạ) hoặc `evidence` cảnh báo
  (giải thích); không gửi toàn bảng.
- AI không có quyền tạo/xóa cảnh báo, sửa dữ liệu hay duyệt.
- Cache AI lưu theo hash đầu vào, không lưu thêm dữ liệu thô ngoài payload đã gửi.

## 7. Trách nhiệm, minh bạch

| Bằng chứng | Nội dung | Nơi lưu |
| --- | --- | --- |
| Phiên bản nguồn | URL, tham số, `fetched_at`, SHA-256, số hàng, số địa phương, danh sách năm, mã bị loại | `data/raw/manifest.json` |
| Phiên bản quy tắc | `version: 1.0.0`, ngưỡng, mức độ, nhãn | `config/rules.yaml`, gắn vào từng cảnh báo |
| Người duyệt | Tên, quyết định, lý do, thời điểm UTC | `session_state.reviews` + `review_queue.csv` + audit |
| Nhật ký | `load_sample`, `load_upload`, `detect`, `review`, `ai_explain`, `evaluation` | `data/audit.sqlite3`, chỉ ghi thêm, trigger chặn `UPDATE`/`DELETE` |
| AI | Nguồn (`ai`/`fallback`/`cache`), model, thời điểm, phiên bản prompt | cache + caption trên giao diện |

`audit_suite()` tạo DB tạm, ghi sự kiện rồi thử `UPDATE`; kết quả hiện tại: 2 sự kiện,
sửa bị chặn (`IntegrityError`), `ok = true`.

## 8. Cách tái lập và đọc báo cáo

```powershell
# 1) Kiểm snapshot nguồn
python scripts/fetch_data.py --check

# 2) Sinh lại toàn bộ chỉ số + báo cáo
python scripts/run_eval.py

# 3) Kiểm test
python -m pytest -q
```

Thứ tự đọc `reports/rai_report.md`:

1. Mục 1: dữ liệu, phương pháp, cảnh báo có sẵn.
2. Mục 2: precision/recall theo nhóm + chi tiết kiểu lỗi.
3. Mục 3: công bằng top/bottom kèm khoảng tin cậy.
4. Mục 4–6: chống chịu, riêng tư, an toàn.
5. Mục 7–8: giải thích, audit.
6. Mục 9: hạn chế.

Muốn kiểm tay: mở `reports/preexisting_alerts_sample.csv`, gắn nhãn 41 cảnh báo có sẵn để xác nhận
chúng là lỗi thật của nguồn, không phải do bộ phát hiện.

## 9. Hạn chế phải nói khi bảo vệ

- Hai nguồn Internet/băng rộng đều do ITU cung cấp → không độc lập; khớp nhau không chứng minh đúng.
- Bộ tiêm lỗi chỉ dựa trên cặp 1 và các kiểu lỗi tổng hợp; chưa bao phủ lỗi ngữ nghĩa chỉ tiêu.
- Precision period thấp do cách chấm một nhóm cho mỗi cảnh báo (dây chuyền `KEY_UNMAPPED` → `PERIOD`).
- Còn 1 FN ở nhóm unit và 0 FN ở period; không nhóm nào đạt 100% trên mọi kiểu lỗi, nên không có
  dấu hiệu rò rỉ đáp án hay test quá dễ.
- Công bằng chia theo độ đầy đủ dữ liệu, chưa có thu nhập/vùng.
- Cảnh báo có sẵn 41 cái là đặc điểm dữ liệu nguồn (mã tổng hợp, khoảng trống năm), không phải lỗi ghép.
- Chưa có dữ liệu cấp tỉnh/thành; mới thiết kế để thay bảng mã.
- Chưa đánh giá tính đúng của số liệu gốc, chỉ đánh giá lỗi khi ghép.
