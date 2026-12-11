---
id: rules
title: Quy tắc kiểm tra chất lượng R1-R9
rules: R1,R2,R3,R4,R5,R8,R9
source: README.md + qa/rules.py
pages: ""
---

Bộ quy tắc chạy trước AI. AI chỉ kiểm định lại ứng viên và đề xuất lỗi ngữ nghĩa;
không thay đổi kết quả số học của rules.

## R1 Thiếu kỳ

Phát hiện hổng kỳ nằm trong khoảng đã quan sát của từng địa phương.
Chỉ báo khi nguồn còn lại có hàng đối chứng cho đúng kỳ đó.
Nếu cả hai nguồn cùng thiếu, ghi chú độ phủ thay vì quy lỗi.

## R2 Lệch đơn vị

So sánh nhãn đơn vị và trung vị giá trị A/B với hệ số kỳ vọng 100 hoặc 0.01.
Dung sai mặc định 15%. Một dòng có nhãn `tỉ lệ` nhưng giá trị > 1 cũng bị coi là
không nhất quán đơn vị (R2b), gộp thành một cảnh báo theo địa phương.
Không quy đổi tự động; chỉ cảnh báo.

## R3 Sai khoá

Tên địa phương không nhận diện, khớp mờ, hoặc chỉ có ở một nguồn.
Khớp mờ vẫn ghép được nhưng phải hiện cảnh báo để người duyệt xác nhận.
Không tự sửa tên.

## R4 Trùng khoá

Trùng `(địa phương, kỳ)` trong cùng một nguồn. Dùng dòng đầu tiên để ghép,
vẫn hiện mọi bản ghi trong hàng gốc.

## R5 Giá trị vô lý

Ngoài `[0, 100]` với `%`, ngoài `[0, 1]` với `tỉ lệ`.
Bỏ qua địa phương đã bị cảnh báo R2 để tránh báo trùng.

## R8 Lệch xu hướng

Tính xu hướng bền vững (Theil–Sen) trên chuỗi kỳ của từng nguồn.
Residual được chuẩn hoá bằng MAD; chỉ báo khi đủ ít nhất 4 kỳ, residual tuyệt đối
lớn (≥10 điểm % hoặc ≥0.10 với tỉ lệ) và z ≥ 3.5. Đây là kiểm tra số học bằng code,
không giao cho LLM.

## R9 Lệch chéo nguồn

Chỉ chạy khi hai nguồn cùng đơn vị. So từng cặp `(địa phương, kỳ)` sau quy đổi;
báo nếu lệch tương đối vượt dung sai mặc định 10%. Dùng cho khác biệt phiên bản/
ngày chốt số, không dùng để tự động chọn nguồn đúng.
