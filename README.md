# Kiểm tra chất lượng dữ liệu SDG khi ghép nhiều nguồn

Nguyên mẫu phát hiện **thiếu kỳ**, **lệch đơn vị** và **sai khoá** khi ghép hai bảng
chỉ số công khai của SDG 17 (chỉ tiêu **17.8.1 – tỷ lệ người dùng Internet**),
kèm đánh giá theo 7 tiêu chí Responsible AI.

- Dữ liệu: tổng hợp cấp tỉnh, 20 tỉnh × 2015–2023, hai nguồn lệch đơn vị (`%` và `tỉ lệ 0–1`).
- Công nghệ: Python + Streamlit + pandas, không database, không gọi API ngoài.
- Nhãn lỗi (`data/labels.json`) do người thiết kế cài sẵn để đo precision/recall.

> Đây là dữ liệu **tổng hợp có kiểm soát**, không phải số liệu chính thức. Kết quả
> 100% chỉ chứng minh bộ quy tắc hoạt động đúng như thiết kế, không phải độ chính
> xác ngoài thực địa (xem mục Giới hạn).

## Chạy nhanh

```powershell
.\run.ps1
```

`run.ps1` tự tìm Python. Nếu chạy tay và `python` không có trên PATH (máy hiện tại):

```powershell
& "$env:LOCALAPPDATA\Python\bin\python.exe" -m pip install -r requirements.txt
& "$env:LOCALAPPDATA\Python\bin\python.exe" -m streamlit run app.py
```

Mở http://localhost:8501. Dữ liệu mẫu tự nạp; có thể tải CSV khác trong sidebar.

## Kịch bản demo (5 phút)

1. **Tab 1 – Ghép dữ liệu.** Bảng A có `geo_code/period/value/unit`; bảng B có
   `tinh_thanh/nam/ty_le/don_vi`. Hệ thống tự map cột và hiện đơn vị `%` / `tỉ lệ`.
   Đổi thử một selectbox rồi trả lại để thấy map tay hoạt động.
2. Bấm **Chạy kiểm tra chất lượng**: 16 cảnh báo, 117 cặp `(tỉnh, kỳ)` ghép được,
   18/20 tỉnh có ở cả hai nguồn.
3. **Tab 2 – Cảnh báo & duyệt.** Chọn cảnh báo *Lệch đơn vị — toàn cục* để xem quy
   tắc R2 và hàng gốc hai nguồn; chọn *Thiếu kỳ 2020 — Hải Phòng* để xem hàng gốc
   đối chứng từ nguồn A. Nhập tên người duyệt ở sidebar rồi Chấp nhận / Từ chối.
4. **Tab 3 – Đánh giá RAI.** Precision/Recall/F1 = 100% trên 16 nhãn; bảng công bằng
   theo nhóm nhiều/ít dữ liệu; đo an toàn; bấm **Chạy 4 biến thể** (đổi tên cột,
   trùng khoá, đổi đơn vị); bấm **Thử chèn cột email** để thấy ghép bị chặn.
5. **Tab 4 – Nhật ký & xuất.** Manifest SHA-256 hai nguồn, phiên bản quy tắc, nhật ký
   duyệt; tải `sdg_audit.json`.

## Quy tắc

| Mã | Lỗi | Cách phát hiện | Chống báo nhầm |
|---|---|---|---|
| R1 | Thiếu kỳ | Hổng kỳ nằm trong khoảng đã quan sát của từng tỉnh | Không báo kỳ ngoài khoảng phủ của nguồn |
| R2 | Lệch đơn vị | Khác chuỗi đơn vị; hoặc trung vị A/B lệch hệ số 100/1000/0.01 quá dung sai | Dung sai chỉnh được ở sidebar; bỏ qua tỉnh đã bị nghi lệch đơn vị khi kiểm tra biên độ |
| R3 | Sai khoá | Tên không nhận diện; khớp mờ; địa phương chỉ có ở một nguồn | Ghép mờ vẫn giữ cảnh báo để người duyệt xác nhận |
| R4 | Trùng khoá | Trùng `(tỉnh, kỳ)` trong một nguồn | Dùng dòng đầu, vẫn hiện mọi bản ghi |
| R5 | Giá trị vô lý | Ngoài [0,100] với `%`, ngoài [0,1] với `tỉ lệ` | Bỏ qua tỉnh đã bị cảnh báo R2 |
| R6 | Dữ liệu cá nhân | Tên cột/giá trị giống email, SĐT, CCCD, ngày sinh | **Chặn ghép**; xuất JSON chỉ gồm trường tổng hợp |
| R7 | Truy vết | SHA-256 file, mapping, đơn vị, phiên bản quy tắc, người duyệt | Manifest lưu cùng phiên |

## Ánh xạ 7 tiêu chí Responsible AI

| Tiêu chí | Màn hình | Số liệu trên dữ liệu mẫu |
|---|---|---|
| Hợp lệ, tin cậy | Tab 3, bảng P/R/F1 theo loại lỗi | 16/16 nhãn, P = R = F1 = 100%, 0 báo nhầm |
| Công bằng | Tab 3, bảng + biểu đồ recall theo độ phủ | ≥8 kỳ: 8/8; 4–7 kỳ: 1/1; ≤3 kỳ: 4/4; không có nguồn B: 2/2 |
| Bảo mật, chống chịu | Tab 3, nút “Chạy 4 biến thể” | 4/4 đạt: tự map tên cột, map tay tên lạ, bắt thêm 18 khoá trùng, đổi B sang % thì bỏ đúng cảnh báo mức bảng |
| An toàn, tác động | Tab 3, mục An toàn | 100% tỉnh thiếu dữ liệu B (2/2) và tỉnh ghép <50% kỳ (5/5) được gắn cờ trước khi so sánh |
| Giải thích | Tab 2 | Mỗi cảnh báo có quy tắc, nguồn, dòng, giá trị gốc, gợi ý xử lý |
| Riêng tư | Tab 1 + Tab 3 | Quét cột/giá trị; thử chèn email bị chặn; JSON chỉ xuất trường tổng hợp |
| Trách nhiệm, minh bạch | Tab 4 | SHA-256 hai nguồn, mapping, đơn vị, phiên bản quy tắc, người duyệt + thời điểm |

## Cấu trúc

```
app.py                 giao diện 4 tab
qa/ingest.py           đọc CSV, map cột, chuẩn hoá tên tỉnh, hash nguồn
qa/rules.py            R1–R5, sinh Issue kèm hàng gốc
qa/privacy.py          quét dữ liệu cá nhân, chặn ghép
qa/evaluate.py         precision/recall, công bằng, an toàn, 4 biến thể
qa/audit.py            manifest + xuất audit JSON
scripts/make_data.py   sinh 2 CSV + labels.json (seed cố định)
data/                  source_a.csv, source_b.csv, labels.json, provinces.csv
tests/test_rules.py    9 test unittest
```

## Kiểm thử và tái sinh dữ liệu

```powershell
& "$env:LOCALAPPDATA\Python\bin\python.exe" -m unittest discover -s tests -v
& "$env:LOCALAPPDATA\Python\bin\python.exe" scripts/make_data.py
```

Test phủ: thiếu kỳ trong khoảng, lệch đơn vị mức bảng và mức tỉnh, trùng khoá, địa
phương một phía, giá trị vô lý, khớp mờ tên tỉnh, chặn dữ liệu cá nhân, cặp sạch
không báo nhầm, và P/R trên dữ liệu mẫu.

## Giới hạn (ghi rõ để không overclaim)

- Nhãn do chính người thiết kế cài vào dữ liệu sinh; P/R = 100% là kiểm chứng quy
  tắc, **không** phải độ chính xác trên số liệu thật.
- Chỉ xử lý chuỗi năm, bước 1; dữ liệu quý/tháng cần mở rộng `period_step`.
- Chỉ nhận đơn vị `%` và `tỉ lệ`; đơn vị khác (per 100 dân, nghìn người) cần bổ sung.
- “Chống chịu” là kiểm thử biến thể trong bộ nhớ, không phải pentest hệ thống.
- Không có đăng nhập/CSDL: nhật ký duyệt sống trong phiên và xuất JSON; muốn lưu
  lâu dài phải nối thêm storage.
- Tên cột lạ hoàn toàn phải map tay; từ điển đồng nghĩa nằm trong `qa/ingest.py`.

## Tham khảo

- UN Statistics Division, *Extended Report 2026 – Goal 17*:
  https://unstats.un.org/sdgs/report/2026/extended-report/Extended-Report-2026_Goal-17.pdf
- Chỉ tiêu 17.8.1: “Proportion of individuals using the Internet”.
