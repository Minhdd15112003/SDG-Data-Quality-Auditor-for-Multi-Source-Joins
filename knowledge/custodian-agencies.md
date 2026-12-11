---
id: custodian-agencies
title: Custodian agencies và đặc điểm dữ liệu khi ghép
rules: R2,R4,R9
source: docs/Extended-Report-2026_Goal-17.pdf
pages: 1-17
---

Bảng dưới đây dùng để thiết kế metadata nguồn và giải thích vì sao hai bảng có thể
khác đơn vị, khác nhóm, hoặc trùng bản ghi.

## Nhóm chỉ tiêu và custodian

- 17.1.x (thu ngân sách, thuế): IMF; dữ liệu tỷ trọng GDP `%`.
- 17.2.x, 17.9.x (ODA): OECD; phân biệt current prices và constant 2024 USD,
  grant equivalent và net flows.
- 17.3.1 (nguồn lực phát triển): OECD TOSSD và UNCTAD; rủi ro trùng lặp cao.
- 17.3.2, 17.4.1 (kiều hối, nợ): World Bank; có giá trị âm, nhóm vùng đặc thù.
- 17.6.1, 17.8.1 (hạ tầng số, Internet): ITU; `%` dân số hoặc per 100 dân,
  có phân rã giới tính.
- 17.14.x–17.16.x (chính sách, đối tác): UNEP, OECD, UNDP; mẫu khảo sát không đầy đủ.
- 17.18.x, 17.19.x (năng lực thống kê): ODW, World Bank, PARIS21, UNSD;
  chu kỳ khảo sát 10 năm, điểm ODIN 0–100.

## Hàm ý

Khi hai nguồn khác custodian, phải kiểm tra định nghĩa, đơn vị, nhóm địa lý và
phiên bản trước khi ghép. AI chỉ được giải thích dựa trên metadata này, không tự
tạo số.
