---
id: join-pitfalls
title: Bẫy khi ghép nhiều nguồn SDG
rules: R1,R2,R3,R4,R9
source: docs/Extended-Report-2026_Goal-17.pdf
pages: 1-17
---

Tài liệu Extended Report 2026 nêu nhiều lý do dữ liệu SDG lệch khi ghép.
Các bẫy này là ngữ cảnh cho rules và cho AI giải thích, không phải lý do tự động
sửa dữ liệu.

## Reporting lag và revision

Số liệu trong Extended Report chốt ngày 30/04/2026 có thể khác nhẹ so với SDG Report
chính thức vì cập nhật muộn từ custodian agencies. Vì vậy chênh lệch nhỏ giữa hai
nguồn có thể là revision, không phải lỗi nhập. R9 dùng dung sai thay vì báo mọi
khác biệt.

## Double counting khi nhiều custodian

Indicator 17.3.1 tổng hợp từ TOSSD/OECD, UNCTAD (South–South cooperation và FDI) và
OECD CRS. Tài liệu ghi 23 báo cáo viên SSC từ TOSSD bị loại trừ vì UNCTAD đã nộp.
Nếu ghép hai bảng mà không kiểm tra trùng, tổng viện trợ có thể bị tính hai lần.
Đây là lý do R4 tồn tại và vì sao proposal của AI phải kèm hàng gốc.

## Entity và grouping mismatch

Một số bảng gộp “Middle East and North Africa, Afghanistan & Pakistan” trong khi
bảng khác dùng M49 (Northern Africa and Western Asia, Central and Southern Asia).
Một số quốc gia bị loại vì chất lượng dữ liệu, ví dụ South Sudan và Yemen ở 17.3.2.
Hệ quả khi ghép là missing key/left-join null; R3 cảnh báo thay vì tự đoán.

## Unit mismatch

Trong cùng một chỉ tiêu có thể có USD tỷ và USD triệu; current prices và constant
prices. Với 17.8.1, lỗi thường gặp là `%` và tỉ lệ 0–1. R2 kiểm tra nhãn và phân
bố giá trị, không tự quy đổi.

## Aggregation integrity

Ở 17.3.1, tổng nguồn lực 2024 khoảng 419.6 tỷ USD phải xấp xỉ tổng các thành phần
(grants, concessional loans, non-concessional loans, MPF, private grants).
Nếu sau này có cột thành phần, cần một rule kiểm tra tổng; schema hiện tại chưa có.
