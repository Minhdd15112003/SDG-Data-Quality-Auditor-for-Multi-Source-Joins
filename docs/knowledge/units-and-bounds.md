---
id: units-and-bounds
title: Đơn vị, miền giá trị và quy đổi
rules: R2,R5,R9
source: docs/Extended-Report-2026_Goal-17.pdf
pages: 2-7
---

## Tỷ lệ và phần trăm

`%` là 0–100; `tỉ lệ`/`fraction` là 0–1. Hệ số quy đổi: A `%` so với B `tỉ lệ`
thì A kỳ vọng gấp 100 lần B; ngược lại là 0.01.

## Per 100 dân

Chỉ tiêu 17.6.1 dùng “fixed broadband subscriptions per 100 inhabitants”,
khác với `%` dân số của 17.8.1. Không được ghép hai chỉ tiêu này như cùng một đơn vị.

## USD tỷ và USD triệu

Các chỉ tiêu ODA (17.2.1, 17.3.1) chủ yếu dùng USD tỷ, nhưng một số thành phần như
net debt relief grants dùng USD triệu. Current prices và constant 2024 USD cũng khác
nhau; ghép thẳng mà không kiểm tra metadata sẽ sai lệch.

## Giá trị âm

Không phải chỉ tiêu nào cũng có miền `[0, 100]`. Remittances growth (17.3.2) và net
debt flows (17.4.1) có thể âm. Vì vậy R5 chỉ áp dụng miền đơn vị cho 17.8.1;
không dùng kinh nghiệm “âm là sai” cho chỉ tiêu khác.

## 17.8.1

Giá trị hợp lệ: `[0, 100]` với `%`, `[0, 1]` với tỉ lệ. 0% và 100% là hợp lệ.
Các mốc 74% (2025), 40% (2015), 95% universal chỉ là ngữ cảnh.
