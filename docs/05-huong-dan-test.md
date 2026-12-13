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
| Mạng | cần khi mở lần đầu; cặp mẫu và AI không bắt buộc mạng (AI chỉ khi có key) |
| Dữ liệu | **chỉ dùng dữ liệu công khai hoặc tự tạo**, không dùng dữ liệu cá nhân thật |

Hai cách nạp:

1. **Cặp mẫu có sẵn** (`pair1`, `pair2`) — dùng để kiểm tra hồi quy, số liệu cố định.
2. **Tải hai file CSV** — dùng để kiểm tra bộ quy tắc với dữ liệu tự tạo.

## 2. Dữ liệu đầu vào hợp lệ

Mỗi file là một bảng quan sát: mỗi dòng = một địa phương × một năm × một chỉ tiêu.

### 2.1 Cột

| Vai trò | Bắt buộc | Tên cột được tự nhận (không phân biệt hoa thường, `_`/khoảng trắng) |
| --- | --- | --- |
| `entity_code` | **có** | `entity_code`, `code`, `iso3`, `country_code`, `ma`, `geoareacode`, `countryiso3code` |
| `year` | **có** | `year`, `nam`, `time`, `date`, `period`, `timeperiodstart` |
| `value` | **có** | `value`, `gia_tri`, `giatri`, `val`, `so_lieu`, `obs_value` |
| `entity_name` | không | `entity_name`, `name`, `country`, `country_name`, `ten`, `geoareaname` |
| `indicator` | không | `indicator`, `chi_tieu`, `series`, `indicator_code` |
| `dimensions` | không | `dimensions`, `dimension`, `phan_to` |
| `unit` | không | `unit`, `don_vi`, `units` |

Thiếu một trong ba cột bắt buộc → màn 2 báo lỗi và **không chạy** kiểm tra.
Cột lạ vẫn được giữ trong file gốc, chỉ không dùng để ghép.

Nếu cột giá trị bị đổi tên (ví dụ `gia_tri`), hệ thống tự gợi ý đúng vai trò `value`.
Nếu tên cột hoàn toàn xa lạ (`so_01`), tester phải chọn tay ở màn 2.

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
| Thiếu cột bắt buộc | bỏ hẳn cột `year` | bình thường | Màn 2 báo "thiếu ánh xạ bắt buộc" và chặn; **không** sinh cảnh báo trong bảng kết quả |

Lưu ý riêng `SCHEMA_COLUMN`: quy tắc có trong bộ phát hiện và trong bộ đánh giá, nhưng
giao diện hiện **chặn sớm** khi thiếu cột nên tester sẽ thấy thông báo lỗi ở màn 2, không
thấy dòng cảnh báo. Đây là hành vi đúng theo thiết kế, không phải lỗi.

Nếu muốn mọi cảnh báo im lặng (dữ liệu sạch), dùng hai bảng giống nhau hoàn toàn trong
cùng khoảng năm, cùng đơn vị, cùng giá trị.

## 4. Dự án bắt được bao nhiêu loại lỗi

### 4.1 Trên giao diện: 10 quy tắc

| Nhóm | Quy tắc | Mức | Điều kiện kích hoạt |
| --- | --- | --- | --- |
| Cột | `SCHEMA_COLUMN` | BLOCK | thiếu cột bắt buộc / chưa xác nhận ánh xạ (giao diện chặn trước) |
| Khóa | `KEY_UNMAPPED` | BLOCK | mã không đổi được sang ISO3 |
| Khóa | `KEY_NAME_MISMATCH` | REVIEW | mã và tên trỏ về hai quốc gia khác nhau |
| Khóa | `KEY_FORMAT` | INFO | mã chuẩn hóa được nhưng sai dạng (hoa thường, khoảng trắng, mất số 0) |
| Khóa | `KEY_DUPLICATE` | BLOCK | > 1 dòng cùng `(iso3, year, indicator, dimensions)` trong một nguồn |
| Kỳ | `PERIOD_MISSING_ONE` | REVIEW | năm có ở nguồn này, thiếu ở nguồn kia |
| Kỳ | `PERIOD_GAP_BOTH` | REVIEW | cả hai đều thiếu một năm nằm giữa các năm đã có |
| Đơn vị | `UNIT_DECLARED_MISMATCH` | BLOCK | đơn vị hai nguồn khác nhau, hoặc có `UNIT_UNKNOWN` |
| Đơn vị | `UNIT_SCALE_SUSPECT` | BLOCK | tỷ số A/B gần 100, 0.01, 1000, 0.001, 1 000 000 (±5%) hoặc % ngoài 0–100 |
| Giá trị | `VALUE_DIFF` | REVIEW | % lệch > 1 điểm %; đơn vị khác lệch tương đối > 5% |

Ngưỡng nằm trong `config/rules.yaml` (version 1.0.0):
`value_diff_pct_points: 1.0`, `value_diff_relative: 0.05`,
`scale_factors: [100, 0.01, 1000, 0.001, 1000000]`, `scale_rel_tolerance: 0.05`,
`percent_min/max: 0/100`.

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
- 4 lỗi nạp file: rỗng, sai encoding, quá 20 MB, thiếu cột bắt buộc.
- 7 ca chống chịu trong báo cáo Responsible AI (đổi tên cột, trùng khóa, đổi đơn vị,
  file rỗng, sai encoding, quá lớn, công thức CSV độc hại).

**Tóm lại:** giao diện hiện 9 loại cảnh báo khả dụng (10 quy tắc, `SCHEMA_COLUMN` bị chặn
sớm), bộ đánh giá kiểm 12 kiểu lỗi + 3 bẫy thuộc 6 nhóm, cộng 5 nhóm PII và 4 lỗi nạp file.

## 5. Kết quả mong đợi trên bản deploy

Nạp cặp mẫu, giữ nguyên khoảng năm 2015–2025:

| Chỉ số | pair1 (`17.8.1`, cùng đơn vị) | pair2 (`17.6.1`, khác đơn vị) |
| --- | --- | --- |
| Hàng hiển thị ở màn 1 | 5.080 (A) / 2.387 (B) | 4.424 (A) / 2.387 (B) |
| Tổng cảnh báo | 41 | 64 |
| BLOCK / REVIEW | 11 / 30 | 12 / 52 |
| `KEY_UNMAPPED` | 11 | 11 |
| `PERIOD_MISSING_ONE` | 2 | 6 |
| `PERIOD_GAP_BOTH` | 26 | 46 |
| `VALUE_DIFF` | 2 | 0 |
| `UNIT_DECLARED_MISMATCH` | 0 | 1 |
| Khóa ghép được (cả hai) | 1.894 | 1.905 |
| Dòng mất nếu inner join | 504 | 506 |
| So sánh giá trị bị chặn | Không | Có (`17.6.1`) |

Số "khóa ghép được" chỉ tính các năm trong khoảng so sánh; vì vậy nhỏ hơn số hàng ở màn 1.
Nếu tester đổi khoảng năm, các con số này thay đổi — đó là dự kiến, không phải lỗi.

## 6. Checklist kiểm thử trên web

| # | Bước | Kết quả đạt |
| --- | --- | --- |
| 1 | Mở web, chọn màn 1 → `pair2` → `Nạp cặp mẫu` | 4.424 / 2.387 hàng, SHA rút gọn, dòng quét riêng tư ĐẠT |
| 2 | Màn 2: xem đơn vị | A = `PER_100_POP`, B = `COUNT`; chưa tích xác nhận thì nút chạy bị khóa |
| 3 | Bỏ trống một ánh xạ bắt buộc | Báo lỗi, không chạy |
| 4 | Tích xác nhận → `Chạy kiểm tra chất lượng` | 64 cảnh báo, banner "So sánh giá trị đang bị chặn: 17.6.1" |
| 5 | Màn 3: lọc "Đơn vị khai báo khác nhau" | 1 cảnh báo, lý do nêu rõ A/B, hướng xử lý |
| 6 | Mở một cảnh báo "Thiếu năm ở một nguồn" | Có "Vì sao cảnh báo này?", hai hàng gốc cạnh nhau, `source_file` + `source_row` |
| 7 | Bấm nút AI khi chưa cấu hình key | Vẫn có giải thích quy tắc; nút báo dùng phương án dự phòng, không mất dữ liệu |
| 8 | Màn 4: bỏ trống tên người duyệt | Báo lỗi bắt buộc |
| 9 | Chọn "Bỏ qua" mà không nhập lý do | Báo lỗi bắt buộc lý do |
| 10 | Nhập tên, chọn "Xác nhận lỗi", ghi | Bảng đã duyệt có dòng mới, thời điểm UTC |
| 11 | Tải `review_queue.csv` và `merged_quality.csv` | Chỉ có cột cho phép; ô bắt đầu bằng `= + - @` bị thêm dấu `'` |
| 12 | Màn 5 | Hiện precision/recall, công bằng, chống chịu, an toàn, giải thích, audit |
| 13 | Màn 6 → nút "Mở tài liệu toàn màn hình" | Mở tab mới, không còn khung Streamlit |
| 14 | Tải file có cột email | Bị từ chối, không có dữ liệu nào được gửi đi |
| 15 | Tải file `A.csv`/`B.csv` theo mục 3 | Đúng loại cảnh báo như bảng |

## 7. Điều tester cần biết trước khi kết luận lỗi

- **Không có đăng nhập.** Mọi người dùng chung một ứng dụng; danh sách duyệt chỉ nằm trong
  phiên trình duyệt, tải lại trang là mất phần chưa xuất CSV.
- **Nhật ký audit** ghi vào `data/audit.sqlite3`. Trên nền tảng hosting có ổ đĩa tạm, file
  này có thể mất khi redeploy; ứng dụng bỏ qua lỗi ghi để không chặn giao diện.
- **AI là tùy chọn.** Không có key vẫn dùng đủ 5 màn hình. AI chỉ gợi ý ánh xạ và viết lại
  giải thích; AI không tạo/xóa cảnh báo, không sửa dữ liệu, không duyệt.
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
python -m pytest -q                    # 28 test quy tắc, tiêm lỗi, AI, fetch
python scripts/run_eval.py             # sinh lại metrics + báo cáo Responsible AI
python scripts/build_docs.py           # sinh lại web tĩnh trong static/
```

Kỳ vọng hiện tại: `--check` 4/4 OK, `pytest` 28 passed, báo cáo có 6 nhóm lỗi,
an toàn 223/223, giải thích 178/178.
