# Hướng dẫn chuẩn bị dữ liệu và kiểm thử

Tài liệu cho người kiểm thử (tester) chạy trên bản web đã deploy. Không cần cài Python,
không cần đọc code. Số liệu "kết quả mong đợi" lấy từ snapshot đang commit
(`data/raw/manifest.json`), có thể lệch nếu dữ liệu nguồn được tải lại.

## 1. Trước khi bắt đầu

| Điều kiện | Giá trị |
| --- | --- |
| Trình duyệt | Chrome / Edge / Firefox bản mới (CSS `:has()` cho màn Tài liệu) |
| Định dạng file | CSV, UTF-8 (có BOM cũng được), hoặc CP1252 |
| Dung lượng | tối đa **20 MB** mỗi file |
| Số file | đúng 2 file: nguồn A và nguồn B |
| Mạng | cần khi mở lần đầu; cặp mẫu không cần mạng; AI cần mạng khi có key (không có key vẫn chạy fallback) |
| Dữ liệu | **chỉ dùng dữ liệu công khai hoặc tự tạo**, không dùng dữ liệu cá nhân thật |

Hai cách nạp:

1. **Cặp mẫu có sẵn** (`pair1`, `pair2`) — dùng để kiểm tra hồi quy, số liệu cố định. Giao diện
   đọc 4 CSV mẫu trong `data/samples/` kèm `data/samples/manifest.json` (cắt từ `data/raw/`:
   pair1 50 dòng A/44 dòng B, 4 quốc gia BLR/TLS/SDN/CUW; pair2 100 dòng A/55 dòng B, 5 quốc gia
   NGA/ARG/IND/UKR/PLW; giữ trọn mọi năm, trải nhiều châu lục). `data/raw/` đầy đủ vẫn dùng cho
   đánh giá Responsible AI.
2. **Tải hai file CSV** — dùng để kiểm tra bộ quy tắc với dữ liệu tự tạo.

## 2. Dữ liệu đầu vào hợp lệ

Mỗi file là một bảng quan sát: mỗi dòng = một địa phương × một năm × một chỉ tiêu.

### 2.1 Cột

| Vai trò | Cột cốt lõi | Tên cột được tự nhận (không phân biệt hoa thường, `_`/khoảng trắng) |
| --- | --- | --- |
| `entity_code` | **có** | `entity_code`, `code`, `iso3`, `country_code`, `ma`, `geoareacode`, `countryiso3code` |
| `year` | **có** | `year`, `nam`, `time`, `date`, `period`, `timeperiodstart` |
| `value` | **có** | `value`, `gia_tri`, `giatri`, `val`, `so_lieu`, `obs_value` |
| `entity_name` | không | `entity_name`, `name`, `country`, `country_name`, `ten`, `geoareaname` |
| `indicator` | không | `indicator`, `chi_tieu`, `series`, `indicator_code` |
| `dimensions` | không | `dimensions`, `dimension`, `phan_to` |
| `unit` | không | `unit`, `don_vi`, `units` |

- **Không bắt buộc cột nào.** CSV chỉ cần có hàng tiêu đề; header lạ vẫn nạp. Vai trò cột cốt lõi
  (`entity_code`, `year`, `value`) không hiện trên giao diện; nếu thiếu, ứng dụng **vẫn chạy** và sinh
  cảnh báo mức bảng/cột `SCHEMA_COLUMN` (`iso3=None, year=None`), không chặn upload.
- Cột lạ vẫn được giữ trong file gốc, chỉ không dùng để ghép.
- Ngay sau khi nạp, ứng dụng tự gợi ý ánh xạ (file tải lên: AI xem header + tối đa 5 dòng mẫu; lỗi
  AI thì giữ mặc định/rỗng). Người dùng vẫn kiểm tra/sửa tay ở màn 2.
- Nếu cột giá trị bị đổi tên (ví dụ `gia_tri`), hệ thống tự gợi ý đúng vai trò `value`.
  Nếu tên cột hoàn toàn xa lạ (`so_01`), tester chọn tay ở màn 2 (hoặc bấm gợi ý AI lại).
- Khi bấm chạy, dữ liệu đã ánh xạ được gửi tới AI để phát hiện lỗi; **không có checkbox đồng ý
  gửi AI riêng**, nhưng bắt buộc tích xác nhận ánh xạ.

### 2.2 Giá trị

| Trường | Cách hiểu |
| --- | --- |
| Mã địa phương | Chọn kiểu mã ở màn 2: `auto`, `m49`, `iso3`, `iso2`. `auto`: toàn số ≤ 3 chữ số → M49; 3 chữ → ISO3; 2 chữ → ISO2 |
| M49 | `4`, `004` đều thành `AFG`; số 0 đầu bị thiếu chỉ là cảnh báo định dạng (INFO) |
| Tên địa phương | Dùng để đối chiếu mã; hiểu tên tiếng Anh và một số biến thể (`Viet Nam`, `Korea Rep`, …) |
| Năm | Số nguyên 1000–3000; `2020.0` đọc được; `2020a` là không hợp lệ |
| Giá trị | Số; `1 234.5` (bỏ khoảng trắng), `12,5` hiểu là 12.5, `1,234.5` hiểu là 1234.5; ô trống = thiếu số liệu |
| Đơn vị | Gõ tự do; nên dùng `PERCENT`, `PER_100_POP`, `COUNT`. Để trống → `UNIT_UNKNOWN` |
| dimensions | Chuỗi phân tổ; để trống = mức tổng. Chỉ ghép khi chuỗi giống nhau sau chuẩn hóa |

**Điều kiện để so sánh giá trị:** cùng `iso3`, cùng `year`, cùng `indicator`,
cùng `dimensions`, và **đơn vị khai báo của hai nguồn phải giống nhau**.

Ba quan sát "không có lỗi" cần nhớ:

- Dòng có năm hoặc giá trị rỗng **không được ghép** và không tự sinh cảnh báo riêng.
  Hệ quả: đừng dùng dòng rỗng để test cảnh báo; hãy dùng số liệu thật.
- Một năm chỉ có ở một nguồn và ô giá trị rỗng vẫn bị coi là **thiếu năm**.
- Cùng một giá trị ở hai nguồn → không cảnh báo (đây là ca bẫy `trap_*` khi đánh giá).

### 2.3 Dữ liệu bị từ chối ngay

| Trường hợp | Phản hồi |
| --- | --- |
| Cột hoặc ô chứa email | Từ chối file, liệt kê cột, không parse, không gọi AI |
| Cột tên chứa `phone`, `điện thoại`, `mobile`, `hotline`… và có số | Từ chối |
| Cột `cccd`, `cmnd`, `passport`, `national id` có 9/12 chữ số | Từ chối |
| Cột `dob`, `ngày sinh`, `birth` | Từ chối |
| Cột `ho_ten`, `full_name`, `first_name`, `contact_name` | Từ chối |
| File rỗng / sai encoding / quá 20 MB | Báo lỗi tương ứng, không nạp |

Tên cột an toàn: `entity_code`, `entity_name`, `year`, `value`, `unit`, `indicator`,
`dimensions`.

## 3. Bộ dữ liệu nhỏ để gây từng lỗi

Dùng chung header, mỗi bảng 1–3 dòng, cùng `indicator` giả định `X`:

```csv
entity_code,entity_name,year,value,unit,indicator
AFG,Afghanistan,2020,20,PERCENT,X
```

Chép bảng dưới vào A.csv / B.csv rồi chọn "Tải hai file CSV". Cột `year` để trong
khoảng so sánh mặc định 2015–2025.

| Muốn thấy | A.csv | B.csv | Cảnh báo mong đợi |
| --- | --- | --- | --- |
| Lệch giá trị | `AFG,Afghanistan,2020,20,PERCENT,X` | `AFG,Afghanistan,2020,25,PERCENT,X` | `VALUE_DIFF` (REVIEW), lệch 5 điểm % > 1 |
| Nghi sai bậc | `...,2020,20,...` | `...,2020,0.2,...` | `UNIT_SCALE_SUSPECT` (BLOCK), tỷ số 100 |
| % ngoài 0–100 | `...,2020,250,PERCENT,X` | `...,2020,2.5,PERCENT,X` | `UNIT_SCALE_SUSPECT` (BLOCK), lý do `percent_out_of_range` |
| Khác đơn vị khai báo | `...,2020,20,PER_100_POP,X` | `...,2020,20,COUNT,X` | `UNIT_DECLARED_MISMATCH` (BLOCK), banner chặn so sánh, **không** có `VALUE_DIFF` |
| Thiếu năm ở một nguồn | 3 dòng 2019/2020/2021 | chỉ 2019 và 2021 | `PERIOD_MISSING_ONE` (REVIEW) cho năm 2020 |
| Cả hai đều thiếu năm | 2019, 2021 | 2019, 2021 | `PERIOD_GAP_BOTH` (REVIEW) cho năm 2020 |
| Mã không ánh xạ | `999,Unknown,2020,10,PERCENT,X` | `AFG,Afghanistan,2020,10,PERCENT,X` | `KEY_UNMAPPED` (BLOCK) trên A |
| Mã và tên lệch | `AFG,Pakistan,2020,10,PERCENT,X` | `AFG,Afghanistan,2020,10,PERCENT,X` | `KEY_NAME_MISMATCH` (REVIEW) |
| Mã sai định dạng | `afg,Afghanistan,2020,10,PERCENT,X` | `AFG,Afghanistan,2020,10,PERCENT,X` | `KEY_FORMAT` (INFO), ghi chú "sai hoa thường" |
| Mất số 0 đầu M49 | `4,Afghanistan,2020,10,PERCENT,X` | `AFG,Afghanistan,2020,10,PERCENT,X` | Ghép được, `KEY_FORMAT` (INFO) "mất số 0 đầu" |
| Trùng khóa | hai dòng giống nhau `AFG,Afghanistan,2020,10,PERCENT,X` | một dòng | `KEY_DUPLICATE` (BLOCK); bảng ghép vẫn 1 dòng, không nhân đôi |
| Đổi tên cột `value` | header `gia_tri` thay `value` | bình thường | Không cần chọn tay: gợi ý ánh xạ nhận `gia_tri`; không sinh cảnh báo nếu đã xác nhận |
| Thiếu cột cốt lõi | bỏ hẳn cột `year` | bình thường | Vẫn chạy; màn 2 cảnh báo thiếu vai trò, màn 3 sinh `SCHEMA_COLUMN` (BLOCK) mức bảng/cột `iso3=None, year=None` |
| Header hoàn toàn lạ | `cot_a,cot_b` | bình thường | Vẫn nạp; thiếu 3 vai trò cốt lõi → 6 cảnh báo `SCHEMA_COLUMN` (3 vai trò × 2 nguồn), không crash |

Lưu ý: với AI đang bật, AI có thể tự thêm/đổi loại cảnh báo và mức độ so với bảng trên (ví dụ
chọn `REVIEW` thay vì `BLOCK`) vì AI là bộ quyết định phát hiện. Khi AI lỗi/không có key, toàn bộ
lần chạy dùng bộ quy tắc dự phòng và cho kết quả như bảng trên. Màn 3 luôn ghi rõ nguồn phát hiện
(`AI` hay `quy tắc dự phòng` + lý do fallback).

Nếu muốn mọi cảnh báo im lặng (dữ liệu sạch), dùng hai bảng giống nhau hoàn toàn trong
cùng khoảng năm, cùng đơn vị, cùng giá trị.

## 4. Dự án bắt được bao nhiêu loại lỗi

### 4.1 Trên giao diện: 10 quy tắc

| Nhóm | Quy tắc | Mức | Điều kiện kích hoạt |
| --- | --- | --- | --- |
| Cột | `SCHEMA_COLUMN` | BLOCK | thiếu cột cốt lõi, cột đổi tên chưa xác nhận, hoặc AI báo thiếu cột (mức bảng/cột) |
| Khóa | `KEY_UNMAPPED` | BLOCK | mã không đổi được sang ISO3 |
| Khóa | `KEY_NAME_MISMATCH` | REVIEW | mã và tên trỏ về hai quốc gia khác nhau |
| Khóa | `KEY_FORMAT` | INFO | mã chuẩn hóa được nhưng sai dạng (hoa thường, khoảng trắng, mất số 0) |
| Khóa | `KEY_DUPLICATE` | BLOCK | > 1 dòng cùng `(iso3, year, indicator, dimensions)` trong một nguồn |
| Kỳ | `PERIOD_MISSING_ONE` | REVIEW | năm có ở nguồn này, thiếu ở nguồn kia |
| Kỳ | `PERIOD_GAP_BOTH` | REVIEW | cả hai đều thiếu một năm nằm giữa các năm đã có |
| Đơn vị | `UNIT_DECLARED_MISMATCH` | BLOCK | đơn vị hai nguồn khác nhau, hoặc có `UNIT_UNKNOWN` |
| Đơn vị | `UNIT_SCALE_SUSPECT` | BLOCK | tỷ số A/B gần 100, 0.01, 1000, 0.001, 1 000 000 (±5%) hoặc % ngoài 0–100 |
| Giá trị | `VALUE_DIFF` | REVIEW | % lệch > 1 điểm %; đơn vị khác lệch tương đối > 5% |

Ngưỡng nằm trong `config/rules.yaml` (version 1.1.0):
`value_diff_pct_points: 1.0`, `value_diff_relative: 0.05`,
`scale_factors: [100, 0.01, 1000, 0.001, 1000000]`, `scale_rel_tolerance: 0.05`,
`percent_min/max: 0/100`. Cùng danh mục 10 mã này được gửi cho AI làm `rule_id` hợp lệ; AI tự chọn
mức độ `BLOCK/REVIEW/INFO`, còn mức trong config là mức mặc định của bộ quy tắc dự phòng.

### 4.2 Trong bộ đánh giá: 12 kiểu lỗi + 3 ca bẫy

12 kiểu tiêm có đáp án (`src/inject.py → ERROR_GROUPS`), nhóm trong ngoặc:

- `missing_year` (period)
- `multiply_100`, `divide_100`, `multiply_1000`, `divide_1000`, `percent_to_rate` (unit)
- `wrong_code`, `swap_codes` (key)
- `duplicate_exact`, `duplicate_diff` (duplicate)
- `renamed_column` (schema)
- `leading_zero` (format)

3 ca bẫy cố tình **không** phải lỗi, để đo dương tính giả:

- `trap_low_percent`: hai nguồn cùng 0.5% — giá trị nhỏ nhưng giống nhau.
- `trap_real_spike`: hai nguồn cùng tăng gấp đôi — biến động thật, không phải lỗi.
- `trap_rounding`: một nguồn lệch 0.4 điểm % — dưới ngưỡng 1 điểm %.

Ngoài ra có 6 nhóm dùng để chấm điểm: `period`, `unit`, `key`, `duplicate`, `schema`,
`format`.

### 4.3 Ngoài cảnh báo dữ liệu

- 5 nhóm dữ liệu cá nhân bị chặn: email, số điện thoại, số định danh, ngày sinh, tên người.
- 4 lỗi nạp file: rỗng, sai encoding, quá 20 MB, thiếu file.
- 7 ca chống chịu trong báo cáo Responsible AI (đổi tên cột, trùng khóa, đổi đơn vị,
  file rỗng, sai encoding, quá lớn, công thức CSV độc hại).

**Tóm lại:** giao diện hiển thị đủ 10 loại cảnh báo (kể cả `SCHEMA_COLUMN` mức bảng/cột, không còn
chặn sớm vì thiếu cột), bộ đánh giá kiểm 12 kiểu lỗi + 3 bẫy thuộc 6 nhóm, cộng 5 nhóm PII và các
lỗi nạp file.

## 5. Kết quả mong đợi trên bản deploy

Nạp cặp mẫu bằng nút `Nạp demo khác đơn vị` / `Nạp cặp cùng đơn vị` (kiểm tra trên toàn bộ năm có trong file, không lọc khoảng năm):

| Chỉ số | pair1 (`17.8.1`, cùng đơn vị) | pair2 (`17.6.1`, khác đơn vị) |
| --- | --- | --- |
| Hàng hiển thị ở màn 1 | 50 (A) / 44 (B) | 100 (A) / 55 (B) |
| Tổng cảnh báo | 41 | 66 |
| BLOCK / REVIEW | 0 / 41 | 1 / 65 |
| `KEY_UNMAPPED` | 0 | 0 |
| `PERIOD_MISSING_ONE` | 28 | 57 |
| `PERIOD_GAP_BOTH` | 12 | 8 |
| `VALUE_DIFF` | 1 | 0 |
| `UNIT_DECLARED_MISMATCH` | 0 | 1 |
| Khóa ghép được (cả hai) | 22 | 43 |
| Dòng mất nếu inner join | 50 | 69 |
| So sánh giá trị bị chặn | Không | Có (`17.6.1`) |

Số trên là kết quả bộ quy tắc dự phòng trên 4 CSV mẫu UI (cùng bộ quy tắc với lần chạy đánh giá
hiện tại trong `reports/metrics.json`). Nếu AI đang hoạt động và xử lý được lô, AI có thể phát hiện khác về số
lượng/loại/mức độ; màn 3 sẽ ghi rõ nguồn phát hiện. Số "khóa ghép được" chỉ tính các dòng có khóa
hợp lệ (iso3 + năm); vì vậy nhỏ hơn số hàng ở màn 1. Với mẫu UI, AI chia lần lượt 4 lô/94 dòng
(pair1) và 5 lô/155 dòng (pair2); thanh tiến trình hiển thị `Đã xử lý X/Y lô · Z/W dòng` sau mỗi
lô, tối đa 4 lô gửi song song. Thiếu key thì giao diện không dùng cache phát hiện cũ mà chạy bộ
quy tắc dự phòng; nếu AI lỗi giữa chừng, thanh tiến trình giữ số lô/dòng đã xử lý.

## 6. Checklist kiểm thử trên web

| # | Bước | Kết quả đạt |
| --- | --- | --- |
| 1 | Mở web, màn 1 → thẻ Demo chính → `Nạp demo khác đơn vị` → `Tiếp: Kiểm tra ánh xạ →` | 100 / 55 hàng, SHA rút gọn, dòng quét riêng tư ĐẠT, thanh bước sáng ở bước 1 |
| 2 | Màn 2: xem ánh xạ được tự điền sẵn, nhãn vai trò tiếng Việt và đơn vị | A = `PER_100_POP`, B = `COUNT`; callout `Đơn vị hai nguồn khác nhau: A = PER_100_POP, B = COUNT`; không có checkbox đồng ý gửi AI, chỉ có checkbox xác nhận ánh xạ; chưa tích thì nút chạy bị khóa |
| 3 | Bỏ trống vai trò `year` ở một nguồn rồi tích xác nhận và chạy | Vẫn chạy; màn 3 có `SCHEMA_COLUMN` mức bảng/cột (`iso3=None, year=None`) trong nhóm Cấu trúc bảng |
| 4 | Tích xác nhận → `Chạy kiểm tra chất lượng` → `Xem kết quả →` | Banner ghi nguồn phát hiện (AI hoặc quy tắc dự phòng + lý do); thanh tiến trình hiện `Đã xử lý 5/5 lô · 155/155 dòng` (hoặc trạng thái dự phòng khi thiếu key/AI lỗi); fallback cho 66 cảnh báo, callout "Chưa thể so sánh giá trị 17.6.1 vì hai nguồn dùng đơn vị khác nhau" |
| 5 | Màn 3: xem cảnh báo đang mở sẵn / nhóm `Đơn vị & giá trị (1)` | Cảnh báo "Đơn vị khai báo khác nhau" mở sẵn, lý do nêu rõ A/B, nên làm gì, đơn vị khai báo A/B |
| 6 | Chọn nhóm `Thiếu kỳ`, bấm một cảnh báo "Thiếu năm ở một nguồn" | Có "Vì sao cảnh báo này?", nguồn quyết định, thẻ hàng gốc A/B kèm `source_file` + `source_row`, nguồn thiếu ghi rõ |
| 7 | Bấm nút AI khi chưa cấu hình key | Vẫn có giải thích; báo dùng phương pháp dự phòng, không mất dữ liệu |
| 8 | Màn 3 → `Duyệt cảnh báo này →`; để trống tên người duyệt rồi `Ghi quyết định` | Màn 4 mở đúng cảnh báo đó; báo lỗi bắt buộc tên người duyệt |
| 9 | Nhập tên, chọn "Bỏ qua" mà không nhập lý do | Báo lỗi bắt buộc lý do |
| 10 | Chọn "Xác nhận lỗi", ghi | Tiến độ tăng, thông báo đã ghi, bảng đã duyệt có dòng mới, thời điểm UTC; bộ lọc Chưa duyệt tự chọn cảnh báo kế tiếp |
| 11 | Tải `review_queue.csv` và `merged_quality.csv` | Chỉ có cột cho phép; ô bắt đầu bằng `= + - @` bị thêm dấu `'` |
| 12 | Mục Nâng cao → Màn 5 | Hiện bảng nguồn phát hiện từng seed, precision/recall, công bằng, chống chịu, an toàn, giải thích, audit |
| 13 | Mục Nâng cao → Màn 6 → nút "Mở tài liệu toàn màn hình" | Mở tab mới, không còn khung Streamlit |
| 14 | Màn 1 chọn `Tải file của tôi`, tải file có cột email | Bị từ chối, không có dữ liệu nào được gửi đi |
| 15 | Tải file `A.csv`/`B.csv` theo mục 3 | Gợi ý ánh xạ được tự điền; xác nhận và chạy ra loại cảnh báo như bảng (hoặc theo AI nếu AI đang bật, có ghi nguồn) |
| 16 | Tải hai file header hoàn toàn lạ (`cot_a,cot_b`) | Nạp được; màn 2 cảnh báo thiếu vai trò; chạy ra `SCHEMA_COLUMN` thay vì crash/chặn (nhóm Cấu trúc bảng) |

## 7. Điều tester cần biết trước khi kết luận lỗi

- **Không có đăng nhập.** Mọi người dùng chung một ứng dụng; danh sách duyệt chỉ nằm trong
  phiên trình duyệt, tải lại trang là mất phần chưa xuất CSV.
- **Nhật ký audit** ghi vào `data/audit.sqlite3`. Trên nền tảng hosting có ổ đĩa tạm, file
  này có thể mất khi redeploy; ứng dụng bỏ qua lỗi ghi để không chặn giao diện.
- **AI là bộ phận phát hiện, có dự phòng toàn lần chạy.** Có key: AI tự ánh xạ khi nạp file tải
  lên (header + 5 dòng mẫu) và tự chọn `rule_id`/mức độ từ dữ liệu đã ánh xạ. Không có key hoặc
  API lỗi/timeout/429/JSON hỏng/cảnh báo không hợp lệ: ánh xạ dùng từ đồng nghĩa, phát hiện dùng
  toàn bộ bộ quy tắc (không dùng lại cache phát hiện cũ khi thiếu key); phản hồi AI lỗi/không hợp
  lệ không được cache, bản cache lỗi cũ bị xóa khi gặp. Không trộn cảnh báo AI và quy tắc trong một
  lần chạy; nguồn luôn hiển thị.
  AI không sửa dữ liệu, không duyệt thay người; file có PII bị chặn trước khi gửi AI.
  Không có checkbox đồng ý gửi AI — bấm chạy sau khi xác nhận ánh xạ nghĩa là dữ liệu đã ánh xạ
  được gửi tới AI (giao diện ghi rõ).
- **Không tự sửa dữ liệu.** Dòng lỗi vẫn nằm nguyên trong bảng ghép và trong bằng chứng.
- **Cảnh báo có sẵn là đặc điểm nguồn.** `KEY_UNMAPPED` của WB (11 mã vùng/tổng hợp) và
  `PERIOD_GAP_BOTH` (chuỗi năm không liên tục) xuất hiện cả trên dữ liệu sạch.
- **Số liệu gốc không được kiểm chứng.** Hệ thống kiểm lỗi khi ghép, không xác nhận con số
  của UN/WB là đúng.
- **Dòng không parse được** (năm/giá trị sai) bị loại khỏi phép ghép mà không có cảnh báo
  riêng — đây là hạn chế đã biết, không phải lỗi mới.
- **Màn Tài liệu** cần `.streamlit/config.toml` bật `server.enableStaticServing`; nếu deploy
  thiếu file này, iframe trắng. Sơ đồ Mermaid cần Internet.

## 8. Khi cần kiểm chứng bằng dòng lệnh

```powershell
python scripts/fetch_data.py --check   # 4 snapshot khớp manifest
python -m pytest -q                    # 64 test quy tắc, tiêm lỗi, AI/fallback, app, fetch
python scripts/run_eval.py             # sinh lại metrics + báo cáo Responsible AI (xem lưu ý số lời gọi AI)
python scripts/build_docs.py           # sinh lại web tĩnh trong static/
```

Kỳ vọng hiện tại: `--check` 4/4 OK, `pytest` 65 passed, báo cáo đang commit có 6 nhóm lỗi, an toàn
223/223, giải thích 6304/6304, bảng nguồn phát hiện từng lần chạy (kết quả lịch sử 27/28 lô/lần
chạy, `rule_fallback` vì dịch vụ AI trả lỗi máy chủ `Lỗi AI (InternalServerError)` ở baseline).
Với chunking ~20 dòng hiện tại, pair1 trên `data/raw/` có 233 lô/lần chạy; chạy lạnh lại đủ baseline
+ 3 seed hiệu chỉnh + 5 seed đánh giá cần khoảng 2.097 lời gọi AI (tối đa 4 lô song song), nên chỉ
chạy lại khi thực sự cần và cân nhắc rate limit.
