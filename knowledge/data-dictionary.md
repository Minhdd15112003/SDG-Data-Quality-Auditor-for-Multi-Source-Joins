---
id: data-dictionary
title: Từ điển dữ liệu và ánh xạ cột
rules: R1,R2,R3,R4,R5
source: qa/ingest.py + data/provinces.csv
pages: ""
---

## Cột chuẩn

- `geo`: mã hoặc tên địa phương; được chuẩn hoá về `geo_code` 2 chữ số.
- `period`: kỳ, hiện hỗ trợ chuỗi năm 4 chữ số.
- `value`: giá trị số; có thể có `%`, dấu phẩy thập phân.
- `unit`: nhãn đơn vị; `%`, `phần trăm`, `tỉ lệ`, `tỷ lệ`, `0-1`, `fraction`.

## Từ đồng nghĩa

`geo`: geo_code, geo_name, ma_tinh, code, province, tinh_thanh, dia_phuong.
`period`: period, nam, year, ky, thoi_gian.
`value`: value, gia_tri, ty_le, ti_le, so_lieu.
`unit`: unit, don_vi, donvi, dvt.

## Địa phương

`data/provinces.csv` chứa `geo_code`, `geo_name`, `aliases` (phân tách bằng `|`).
Tên được bỏ dấu, bỏ tiền tố `tỉnh/TP./thành phố` trước khi so.
Khớp mờ dưới ngưỡng (mặc định 0.85) bị coi là không nhận diện.

## Kỳ

Hiện chỉ xử lý bước 1 năm. Dữ liệu quý/tháng cần mở rộng `period_step` và parser.
