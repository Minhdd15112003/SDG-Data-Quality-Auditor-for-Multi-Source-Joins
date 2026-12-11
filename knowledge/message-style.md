---
id: message-style
title: Quy tắc câu chữ thông báo lỗi
rules: R1,R2,R3,R4,R5,R8,R9
source: qa/catalog.py
pages: ""
---

## Một lỗi, một thông báo

Mọi Issue phải được render từ `qa/catalog.py`. Cùng `template_id` + cùng slot
phải cho cùng `message_key` và cùng câu chữ. Không có nhánh code nào tự nối chuỗi
thông báo bên ngoài catalog.

## AI không viết message

AI chỉ trả `verdict`, `proposed_type`, `confidence`, `citation_ids`, `evidence_rows`,
`rationale`. `rationale` là nhận định kỹ thuật, hiển thị ở panel riêng; nó không
được dùng làm thông báo lỗi.

## Chuẩn hoá slot

- Tên địa phương lấy từ registry, không lấy tên thô.
- Kỳ là số nguyên.
- Nguồn là `A`, `B`, hoặc `AB`.
- Số dùng `catalog.fmt_num`; phần trăm dùng `catalog.fmt_pct`.
- Không đưa đường dẫn file, email, số điện thoại vào message.

## Khi sửa câu chữ

Tăng `TEMPLATE_VERSION`; chạy test catalog và test consistency để đảm bảo không
tạo hai message cho cùng một lỗi.
