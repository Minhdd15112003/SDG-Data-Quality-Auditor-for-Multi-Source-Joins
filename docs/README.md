# Tài liệu dự án

Năm tài liệu, đọc theo thứ tự khi bảo vệ đồ án:

| File                                                 | Nội dung                                                                                              | Dùng khi                                        |
| ---------------------------------------------------- | ----------------------------------------------------------------------------------------------------- | ----------------------------------------------- |
| [`01-chuc-nang-va-demo.md`](01-chuc-nang-va-demo.md) | Từng chức năng, nơi cài đặt, đoạn demo ứng với chức năng nào, kịch bản 3 phút                         | Trình diễn và trả lời "chức năng này nằm ở đâu" |
| [`02-kien-truc.md`](02-kien-truc.md)                 | Kiến trúc module, pipeline, hợp đồng dữ liệu, cấu hình, ranh giới AI/riêng tư                         | Trả lời "hệ thống tổ chức thế nào"              |
| [`03-user-flow.md`](03-user-flow.md)                 | Luồng 5 màn nghiệp vụ + màn tài liệu, nhánh lỗi, trạng thái phiên, 3 kịch bản sử dụng                 | Trả lời "người dùng đi qua những bước nào"      |
| [`04-responsible-ai.md`](04-responsible-ai.md)       | 7 tiêu chí Responsible AI: định nghĩa, công thức, code, số liệu thật, cách tái lập, hạn chế           | Trả lời "đánh giá Responsible AI thế nào"       |
| [`05-huong-dan-test.md`](05-huong-dan-test.md)       | Chuẩn bị dữ liệu, bộ CSV mẫu gây từng lỗi, tổng hợp loại lỗi bắt được, checklist test trên web deploy | Giao cho tester và đối chiếu kết quả            |

Báo cáo sinh tự động: `reports/rai_report.md`, số liệu máy đọc: `reports/metrics.json`.

## Tải tài liệu

[**Tải toàn bộ tài liệu (.zip)**](tai-lieu.zip) — 6 file Markdown: `README.md` và `01`–`05`
(chức năng & demo, kiến trúc, user flow, Responsible AI, hướng dẫn test). Giải nén để đọc
hoặc sửa bằng editor; bản HTML tương ứng nằm ở menu bên trái.

Bản web tĩnh: mở [`static/index.html`](../static/index.html), sinh lại bằng
`python scripts/build_docs.py`. Bản này cũng được nhúng trong ứng dụng ở màn 6.

Chạy nhanh:

```powershell
python scripts/fetch_data.py --check
python -m pytest -q
python scripts/run_eval.py
streamlit run app.py
```
