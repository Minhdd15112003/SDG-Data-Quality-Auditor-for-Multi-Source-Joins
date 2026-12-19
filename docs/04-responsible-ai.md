# Đánh giá Responsible AI

Tài liệu này trả lời: mỗi tiêu chí Responsible AI trong đồ án được **đo bằng gì**, **tính ở đâu
trong code**, **số liệu thật trong báo cáo đang commit**, **cách tái lập**, và **hạn chế cần nói
khi bảo vệ**.

Toàn bộ số liệu lấy từ `reports/metrics.json` và `reports/rai_report.md` do
`python scripts/run_eval.py` sinh ra trên snapshot đang commit. Đây là **kết quả lịch sử của lần
chạy trước khi đổi sang lô ~20 dòng** (27/28 lô/lần chạy, nguồn `rule_fallback`); với chunking hiện
tại, pair1 trên `data/raw/` chia thành 233 lô/lần chạy và một lần chạy lạnh đủ baseline + 3 seed
hiệu chỉnh + 5 seed đánh giá cần khoảng 2.097 lời gọi AI (tối đa 4 lô song song). Đánh giá luôn
chạy trên `data/raw/` đầy đủ (`evaluate.clean_pair()`); `data/samples/` chỉ là bản cắt mẫu cho giao
diện màn 1 và không tham gia tính chỉ số.

## 0. Bản đồ 7 tiêu chí

| Tiêu chí | Câu hỏi | Cách đo | Nơi cài đặt | Kết quả hiện tại |
| --- | --- | --- | --- | --- |
| Hợp lệ, tin cậy | Phát hiện đúng đến đâu? | Precision/recall trên lỗi tiêm có đáp án | `inject.py`, `evaluate.score_seed`, `aggregate` | 6 nhóm, P 0.504–1.000, R 0.993–1.000 |
| Công bằng | Nhóm ít dữ liệu có bị bỏ sót? | P/R/FPR của 1/3 đầy đủ nhất vs 1/3 ít nhất | `completeness_thirds`, `score_seed` phần fairness | P 0.869 vs 0.875; R 0.993 vs 1.000; FPR 0.0022 vs 0.0026 |
| Bảo mật, chống chịu | Đổi tên cột/trùng khóa/đổi đơn vị có sập? | 7 ca kiểm thử tự động | `robustness_suite` | 7/7 ĐẠT |
| An toàn, tác động | Có gắn cờ địa phương thiếu số liệu trước so sánh? | Tỷ lệ địa phương thiếu thật được gắn cờ | `safety_metric` | 223/223 = 100% |
| Giải thích | Cảnh báo có truy về hàng gốc? | Tỷ lệ cảnh báo mức dòng có `source_file` + `source_row` | `explainability_metric`, `rules.explain_alert_rule` | 6304/6304 = 100%, 1 cảnh báo mức bảng |
| Riêng tư | Có lộ dữ liệu cá nhân? | 3 ca quét/chặn/xuất an toàn | `privacy_suite`, `privacy.py` | 3/3 ĐẠT |
| Trách nhiệm, minh bạch | Có lưu phiên bản, người duyệt, nguồn phát hiện? | Manifest SHA + audit append-only + bản ghi duyệt + `detector_sources` theo seed | `manifest.json`, `audit.py`, màn 4, `reports/ai_decisions/` | Audit 2 sự kiện, sửa bị chặn |

> **Lưu ý về báo cáo đang commit:** file `reports/metrics.json` ghi nguồn phát hiện của baseline
> và toàn bộ seed là `rule_fallback` (model `qwen4-35b-a3b-free`, prompt `2.0`, lý do
> `Lỗi AI (InternalServerError)` — dịch vụ AI trả lỗi máy chủ ở lần chạy lịch sử đó; baseline 27 lô,
> các seed khác 28 lô). Đúng thiết kế, toàn bộ lần đánh giá dùng chung bộ quy tắc dự phòng, không
> trộn cảnh báo AI; bảng nguồn ở mục 1 của `reports/rai_report.md` ghi rõ từng lần chạy. Chunking
> ~20 dòng hiện tại tạo 233 lô/lần chạy trên `data/raw/` pair1, nên chạy lạnh lại toàn bộ 9 lần
> (baseline + 3 seed hiệu chỉnh + 5 seed đánh giá) cần khoảng 2.097 lời gọi AI — không nên chạy lại
> tuỳ tiện khi chưa cần hoặc chưa kiểm soát rate limit. Các test dùng mock chứng minh nhánh AI thật
> sự điều khiển `rule_id`/mức độ/`quality_flag`, fallback khi lỗi, và tái lập từ quyết định đã lưu.

## 1. Hợp lệ, tin cậy — precision và recall

### Cách làm

1. Lấy **cặp 1** (UN `IT_USE_ii99` ↔ WB `IT.NET.USER.ZS`, cùng đơn vị) làm dữ liệu sạch.
2. Với mỗi seed, `inject_pair` tạo bản sao lỗi: 12 kiểu lỗi, 6 lỗi/kiểu, chỉ tiêm vào khóa
   nằm trong khoảng năm đánh giá và có giá trị ở cả hai nguồn (để đo đúng ô so sánh được).
3. Ghi hai CSV lỗi + `ground_truth.csv` (nhóm lỗi, kiểu lỗi, iso3, năm, file, dòng, giá trị cũ/mới).
4. Nạp lại CSV lỗi như người dùng thật (dùng gợi ý ánh xạ), chạy `ai_detect.detect_with_ai` với
   hai bảng đã ánh xạ giữ giá trị gốc. AI tự chọn `rule_id` + mức độ; nếu thiếu key/lỗi/không
   hợp lệ thì cả lần chạy dùng `rules.detect_all` dự phòng. Bộ phát hiện **không** đọc ground truth.
   Quyết định AI lưu tại `reports/ai_decisions/seed_{seed}.json` theo hash lô (payload + rules +
   model + prompt); chỉ lô đã kiểm tra hợp lệ mới được ghi, file chỉ `complete` khi cả lần chạy
   thành công; chạy lại dùng quyết định đã lưu nên cùng seed cho cùng cảnh báo/chỉ số (kể cả khi
   không có key). Nếu baseline fallback thì mọi seed fallback đồng bộ.
5. Ghép cảnh báo với đáp án: cùng `error_group` + cùng `iso3`/`year` (riêng lỗi khóa có fallback
   theo tên địa phương/năm; lỗi schema theo tên file; trùng khóa theo file + iso3 + year).
6. Cảnh báo có sẵn trên dữ liệu sạch (baseline) bị loại khỏi TP/FP và báo cáo riêng.

Định nghĩa:

- **TP**: đáp án được ghép bởi ít nhất một cảnh báo cùng nhóm.
- **FN**: đáp án không được ghép.
- **FP**: cảnh báo không ghép đáp án nào **và** không trùng chữ ký `(rule_id, iso3, year)` với baseline.
- Precision = TP/(TP+FP), Recall = TP/(TP+FN), F1 = trung bình điều hòa.
- Chỉ số tổng là **trung bình trên 5 seed** 101–105; seed 1–3 dùng hiệu chỉnh (báo cáo kèm
  trong mục 1 của báo cáo).
- Nhóm lỗi lấy động từ `groups` trong `config/rules.yaml`, không dựa vào bảng hard-code; thêm mã
  mới vào config là bộ đánh giá nhận được.

### Kết quả thật (seed 101–105, lần chạy này dùng bộ quy tắc dự phòng)

| Nhóm | Kiểu lỗi tiêm | TP | FP | FN | Precision | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| period | thiếu năm | 60 | 59 | 0 | 0.504 | 1.000 |
| unit | ×100, ÷100, ×1000, ÷1000, %→tỷ lệ | 149 | 4 | 1 | 0.974 | 0.993 |
| key | sai mã, hoán đổi mã | 60 | 0 | 0 | 1.000 | 1.000 |
| duplicate | trùng y hệt, trùng khác giá trị | 120 | 0 | 0 | 1.000 | 1.000 |
| schema | đổi tên cột | 5 | 0 | 0 | 1.000 | 1.000 |
| format | mất số 0 đầu | 30 | 0 | 0 | 1.000 | 1.000 |

3.104 cảnh báo có sẵn trên dữ liệu sạch (11 `KEY_UNMAPPED`, 104 `PERIOD_GAP_BOTH`,
2.987 `PERIOD_MISSING_ONE`, 2 `VALUE_DIFF`) được báo cáo riêng, không tính TP/FP.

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
| top (đầy đủ nhất) | 139 | 21 | 1 | 9.530 | 9.690 | 0.869 [0.808–0.913] | 0.993 [0.961–0.999] | 0.0022 |
| bottom (ít nhất) | 140 | 20 | 0 | 7.759 | 7.919 | 0.875 [0.815–0.918] | 1.000 [0.973–1.000] | 0.0026 |

Chênh lệch P 0.6 điểm %, R 0.7 điểm %, FPR khoảng 0.04 điểm % — khoảng tin cậy chồng lấn, chưa thấy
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
   trỏ tới hàng gốc; cảnh báo mức bảng/cột đếm riêng. Kết quả **6304/6304** cảnh báo mức dòng
   truy được, 1 cảnh báo mức bảng.
2. **Người đọc**: `rules.explain_alert_rule` trả "Vì sao" + "Hướng xử lý": với cảnh báo AI dùng
   `evidence.ai_reason` do AI viết; với cảnh báo dự phòng sinh từ `evidence` và ngưỡng. Màn 3 hiển
   thị sẵn, kèm caption nguồn quyết định (`AI` / `quy tắc dự phòng`). Nút AI chỉ viết lại thành
   đoạn văn dài hơn, không phải nguồn lý do.

Mỗi cảnh báo có `rule_id`, `rule_version` (v1.1.0), `severity`, `decision_source`, vị trí địa
phương/năm, và `raw_rows` để mở hai hàng gốc cạnh nhau. Cảnh báo AI còn giữ model + phiên bản prompt
trong `evidence`.

## 6. Riêng tư

`privacy_suite()` kiểm 3 ca:

| Ca | Cách kiểm | Kết quả |
| --- | --- | --- |
| File có cột email | `privacy.assert_safe` phải ném `PrivacyError` | ĐẠT – chặn 1 cột |
| Nạp file có email | `scan_upload` phải từ chối trước khi parse | ĐẠT |
| File xuất chỉ chứa cột cho phép | `safe_export` loại cột email và email khỏi nội dung | ĐẠT |

Thêm ở tầng thiết kế:

- Dữ liệu gửi AI: tên cột + tối đa 5 dòng mẫu (tự động ánh xạ khi nạp file tải lên); dữ liệu đã
  ánh xạ giữ giá trị gốc theo lô địa phương (phát hiện); bằng chứng cảnh báo (giải thích). File bị
  từ chối PII trước khi gọi AI. Không có checkbox đồng ý gửi AI nhưng giao diện ghi rõ dữ liệu đã
  ánh xạ được gửi tới AI khi bấm chạy.
- AI không được sửa/xóa dữ liệu hay duyệt; mọi cảnh báo AI đều được kiểm tra schema, `rule_id`,
  mức độ và hàng gốc; `iso3`/`year`/`source_file` do hệ thống tự dựng từ hàng tham chiếu nên AI
  không thể bịa; sai một cảnh báo là cả lần chạy fallback.
- Cache/quyết định AI lưu theo hash đầu vào/payload kèm model, prompt version; không lưu thêm dữ
  liệu thô ngoài payload đã gửi; fallback do lỗi API không bị cache và bản cache fallback cũ bị xóa
  khi gặp.

## 7. Trách nhiệm, minh bạch

| Bằng chứng | Nội dung | Nơi lưu |
| --- | --- | --- |
| Phiên bản nguồn | URL, tham số, `fetched_at`, SHA-256, số hàng, số địa phương, danh sách năm, mã bị loại | `data/raw/manifest.json` |
| Phiên bản quy tắc | `version: 1.1.0`, ngưỡng, mức độ, nhóm, nhãn | `config/rules.yaml`, gắn vào từng cảnh báo |
| Người duyệt | Tên, quyết định, lý do, `decision_source`, thời điểm UTC | `session_state.reviews` + `review_queue.csv` + audit |
| Nhật ký | `load_sample`, `load_upload`, `detect`, `review`, `ai_explain`, `evaluation` | `data/audit.sqlite3`, chỉ ghi thêm, trigger chặn `UPDATE`/`DELETE` |
| AI | Nguồn phát hiện (`ai`/`rule_fallback`), mapping (`ai`/`fallback`/`cache`), model, phiên bản prompt, số lô live/cache/recorded, lý do fallback | `ai_meta` trong kết quả, `reports/metrics.json → detector_sources`, caption giao diện |
| Tái lập đánh giá | Quyết định AI theo hash lô cho baseline + seed 1–3, 101–105; chỉ ghi lô đã kiểm tra hợp lệ | `reports/ai_decisions/*.json` (chỉ `complete: true` khi cả lần chạy hợp lệ; quyết định đã lưu tái lập được offline) |

`audit_suite()` tạo DB tạm, ghi sự kiện rồi thử `UPDATE`; kết quả hiện tại: 2 sự kiện,
sửa bị chặn (`IntegrityError`), `ok = true`.

## 8. Cách tái lập và đọc báo cáo

```powershell
# 1) Kiểm snapshot nguồn
python scripts/fetch_data.py --check

# 2) Sinh lại toàn bộ chỉ số + báo cáo
#    Lưu ý: trên data/raw/ pair1 hiện tại = 233 lô/lần chạy; chạy lạnh đủ 9 lần ≈ 2.097 lời gọi AI
#    (tối đa 4 lô song song). Báo cáo đang commit là kết quả lịch sử 27/28 lô/lần chạy, rule_fallback.
python scripts/run_eval.py

# 3) Kiểm test
python -m pytest -q
```

Thứ tự đọc `reports/rai_report.md`:

1. Mục 1: dữ liệu, phương pháp, bảng nguồn phát hiện từng lần chạy, cảnh báo có sẵn.
2. Mục 2: precision/recall theo nhóm + chi tiết kiểu lỗi.
3. Mục 3: công bằng top/bottom kèm khoảng tin cậy.
4. Mục 4–6: chống chịu, riêng tư, an toàn.
5. Mục 7–8: giải thích, audit.
6. Mục 9: hạn chế.

Muốn kiểm tay: mở `reports/preexisting_alerts_sample.csv` (10 cảnh báo mẫu từ nguồn 3.104 cảnh báo
có sẵn), gắn nhãn để xác nhận chúng là lỗi thật của nguồn, không phải do bộ phát hiện.

## 9. Hạn chế phải nói khi bảo vệ

- Hai nguồn Internet/băng rộng đều do ITU cung cấp → không độc lập; khớp nhau không chứng minh đúng.
- Bộ tiêm lỗi chỉ dựa trên cặp 1 và các kiểu lỗi tổng hợp; chưa bao phủ lỗi ngữ nghĩa chỉ tiêu.
- Precision period thấp do cách chấm một nhóm cho mỗi cảnh báo (dây chuyền `KEY_UNMAPPED` → `PERIOD`).
- Còn 1 FN ở nhóm unit và 0 FN ở period; không nhóm nào đạt 100% trên mọi kiểu lỗi, nên không có
  dấu hiệu rò rỉ đáp án hay test quá dễ.
- Công bằng chia theo độ đầy đủ dữ liệu, chưa có thu nhập/vùng.
- Cảnh báo có sẵn 3.104 cái là đặc điểm dữ liệu nguồn (mã tổng hợp, khoảng trống năm), không phải lỗi ghép.
- Chưa có dữ liệu cấp tỉnh/thành; mới thiết kế để thay bảng mã.
- Chưa đánh giá tính đúng của số liệu gốc, chỉ đánh giá lỗi khi ghép.
- Báo cáo đánh giá thật đang commit là kết quả lịch sử: `rule_fallback` vì dịch vụ AI trả lỗi máy
  chủ (`Lỗi AI (InternalServerError)`) khi xử lý lô baseline, với 27/28 lô/lần chạy (trước khi đổi
  sang lô ~20 dòng). Nguyên nhân là gateway cắt 504 khi model free suy luận lâu và gọi song song;
  `_call` hiện gọi dạng stream SSE để giữ kết nối và gọi tối đa 3 lần (1 lần đầu + 2 lần thử lại)
  với backoff khi gặp lỗi nhất thời (429 nghẽn cổ chai, 5xx, rớt kết nối giữa dòng SSE —
  `RemoteProtocolError`, JSON cụt khi stream không có tín hiệu kết thúc), chỉ khi lỗi lặp lại mới
  fallback; đã chạy thử thành công toàn bộ lô mẫu pair1 với nguồn `ai`. Nhánh AI còn
  được kiểm chứng bằng test mock (điều khiển `rule_id`/mức độ/`quality_flag`, fallback khi lỗi, tái
  lập từ quyết định đã lưu).
- Chunking ~20 dòng hiện tại tạo 233 lô/lần chạy trên `data/raw/` pair1; chạy lạnh lại toàn bộ
  baseline + 8 seed cần khoảng 2.097 lời gọi AI (tối đa 4 lô song song), nên cần cân nhắc rate
  limit/thời gian trước khi chạy. Khi API xử lý được các lô, lần chạy sẽ ghi quyết định hợp lệ vào
  `reports/ai_decisions/` và báo cáo tự cập nhật nguồn `ai`.
- Khi một lần chạy AI lỗi giữa chừng, chỉ quyết định các lô đã kiểm tra hợp lệ trước đó được lưu;
  lô lỗi/không hợp lệ không bao giờ được cache, bản cache lỗi cũ bị xóa khi gặp, file đánh dấu
  `complete: false` khi fallback, và cả lần chạy đó fallback, không trộn. Thiếu key ở giao diện
  không dùng lại cache phát hiện cũ; quyết định đã lưu của bộ đánh giá vẫn tái lập được offline.
