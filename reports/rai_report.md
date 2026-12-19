# Báo cáo minh chứng Responsible AI

Báo cáo này được sinh tự động từ kết quả chạy thật của `scripts/run_eval.py`.
- Bộ quy tắc: phiên bản `1.1.0`
- Nguồn bộ phát hiện: rule_fallback
- Seed đánh giá: [101, 102, 103, 104, 105]
- Seed hiệu chỉnh: [1, 2, 3]

## 1. Dữ liệu và phương pháp
Cặp 1 (UN `IT_USE_ii99` và World Bank `IT.NET.USER.ZS`) được dùng để đo precision/recall.
Mỗi seed tạo một bản sao lỗi bằng `src/inject.py`; bộ phát hiện không đọc ground truth.
AI nhận dữ liệu thô đã ánh xạ theo lô địa phương, tự chọn `rule_id` trong `config/rules.yaml` và mức độ `BLOCK/REVIEW/INFO`; thiếu key hoặc lỗi AI thì cả lần chạy dùng bộ quy tắc dự phòng. Quyết định AI được lưu theo hash lô tại `reports/ai_decisions/` để chạy lại cùng seed cho cùng cảnh báo và cùng chỉ số.
Lỗi chỉ được tiêm vào các khóa nằm trong khoảng năm đánh giá và có giá trị ở cả hai nguồn, để recall đo đúng các ô có thể so sánh được. Cảnh báo có sẵn trên dữ liệu sạch được chấm riêng, không tính vào TP/FP.
Kết quả trên seed hiệu chỉnh 1–3: period P=0.493 R=0.972; unit P=0.967 R=0.978; key P=1.000 R=1.000; duplicate P=1.000 R=1.000; schema P=1.000 R=1.000; format P=1.000 R=1.000.

### Nguồn quyết định phát hiện theo lần chạy
| Lần chạy | Nguồn | Model | Prompt | Số lô | Live/cache/recorded | Lý do fallback |
|---|---|---|---|---|---|---|
| baseline | rule_fallback | qwen4-35b-a3b-free | 2.0 | 233 | 5/0/0 | AI trả về 3 cảnh báo không hợp lệ |
| tuning 1 | rule_fallback | qwen4-35b-a3b-free | 2.0 | 234 | 0/0/0 | Fallback đồng bộ theo baseline: AI trả về 3 cảnh báo không hợp lệ |
| tuning 2 | rule_fallback | qwen4-35b-a3b-free | 2.0 | 234 | 0/0/0 | Fallback đồng bộ theo baseline: AI trả về 3 cảnh báo không hợp lệ |
| tuning 3 | rule_fallback | qwen4-35b-a3b-free | 2.0 | 234 | 0/0/0 | Fallback đồng bộ theo baseline: AI trả về 3 cảnh báo không hợp lệ |
| eval 101 | rule_fallback | qwen4-35b-a3b-free | 2.0 | 234 | 0/0/0 | Fallback đồng bộ theo baseline: AI trả về 3 cảnh báo không hợp lệ |
| eval 102 | rule_fallback | qwen4-35b-a3b-free | 2.0 | 234 | 0/0/0 | Fallback đồng bộ theo baseline: AI trả về 3 cảnh báo không hợp lệ |
| eval 103 | rule_fallback | qwen4-35b-a3b-free | 2.0 | 234 | 0/0/0 | Fallback đồng bộ theo baseline: AI trả về 3 cảnh báo không hợp lệ |
| eval 104 | rule_fallback | qwen4-35b-a3b-free | 2.0 | 234 | 0/0/0 | Fallback đồng bộ theo baseline: AI trả về 3 cảnh báo không hợp lệ |
| eval 105 | rule_fallback | qwen4-35b-a3b-free | 2.0 | 234 | 0/0/0 | Fallback đồng bộ theo baseline: AI trả về 3 cảnh báo không hợp lệ |

> **Lưu ý:** toàn bộ lần đánh giá này dùng bộ quy tắc dự phòng; lý do cụ thể ở cột cuối bảng nguồn. Không có cảnh báo AI nào được trộn vào chỉ số.

### Cảnh báo có sẵn trên dữ liệu sạch
| Quy tắc | Số cảnh báo |
|---|---|
| KEY_UNMAPPED | 11 |
| PERIOD_GAP_BOTH | 104 |
| PERIOD_MISSING_ONE | 2987 |
| VALUE_DIFF | 2 |

Tổng: 3104 cảnh báo; mẫu gắn nhãn thủ công: `reports/preexisting_alerts_sample.csv`. Các cảnh báo này không được tính vào TP/FP.

## 2. Hợp lệ, tin cậy — precision/recall theo nhóm lỗi
| Nhóm | TP | FP | FN | Precision (TB) | Recall (TB) | F1 (TB) | Khoảng precision | Khoảng recall |
|---|---|---|---|---|---|---|---|---|
| period | 60 | 59 | 0 | 0.504 | 1.000 | 0.670 | 0.500–0.522 | 1.000–1.000 |
| unit | 149 | 4 | 1 | 0.974 | 0.993 | 0.983 | 0.967–1.000 | 0.967–1.000 |
| key | 60 | 0 | 0 | 1.000 | 1.000 | 1.000 | 1.000–1.000 | 1.000–1.000 |
| duplicate | 120 | 0 | 0 | 1.000 | 1.000 | 1.000 | 1.000–1.000 | 1.000–1.000 |
| schema | 5 | 0 | 0 | 1.000 | 1.000 | 1.000 | 1.000–1.000 | 1.000–1.000 |
| format | 30 | 0 | 0 | 1.000 | 1.000 | 1.000 | 1.000–1.000 | 1.000–1.000 |

### Chi tiết theo kiểu tiêm lỗi
| Kiểu lỗi | TP | FN |
|---|---|---|
| divide_100 | 29 | 1 |
| divide_1000 | 30 | 0 |
| duplicate_diff | 60 | 0 |
| duplicate_exact | 60 | 0 |
| leading_zero | 30 | 0 |
| missing_year | 60 | 0 |
| multiply_100 | 30 | 0 |
| multiply_1000 | 30 | 0 |
| percent_to_rate | 30 | 0 |
| renamed_column | 5 | 0 |
| wrong_code | 60 | 0 |

## 3. Công bằng — nhóm đầy đủ dữ liệu cao nhất và thấp nhất
| Nhóm | TP | FP | FN | TN | Precision | CI 95% | Recall | CI 95% | FPR | CI 95% | n GT | n khóa |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| top | 139 | 21 | 1 | 9530 | 0.869 | 0.808–0.913 | 0.993 | 0.961–0.999 | 0.002 | 0.001–0.003 | 140 | 9690 |
| bottom | 140 | 20 | 0 | 7759 | 0.875 | 0.815–0.918 | 1.000 | 0.973–1.000 | 0.003 | 0.002–0.004 | 140 | 7919 |

## 4. Bảo mật, chống chịu
| Ca | Kết quả | Chi tiết |
|---|---|---|
| Đổi tên cột value → gia_tri | ĐẠT | ánh xạ được và báo SCHEMA_COLUMN |
| Trùng khóa | ĐẠT | không nhân dòng sau ghép |
| Đổi đơn vị khai báo | ĐẠT | chặn so sánh |
| File rỗng | ĐẠT | từ chối file rỗng |
| Sai encoding | ĐẠT | từ chối encoding sai |
| File quá lớn | ĐẠT | từ chối file quá lớn |
| Chặn công thức độc hại khi xuất CSV | ĐẠT | vô hiệu hóa công thức |

## 5. An toàn, tác động
- Địa phương thiếu số liệu được gắn cờ: **223/223** (100.0%), mục tiêu 100%.

## 6. Giải thích
- Cảnh báo mức dòng truy được về `source_file` + `source_row`: **6304/6304** (100.0%).
- Cảnh báo mức bảng/cột (schema, đơn vị khai báo): 1.

## 7. Riêng tư
| Ca | Kết quả | Chi tiết |
|---|---|---|
| File có cột email | ĐẠT | chặn 1 cột |
| Nạp file có email | ĐẠT | từ chối trước khi xử lý |
| File xuất chỉ chứa cột cho phép | ĐẠT | đã loại cột email |

## 8. Trách nhiệm, minh bạch
- SQLite append-only: 2 sự kiện đọc lại được; thử sửa: bị chặn (IntegrityError).

## 9. Hạn chế
- Hai nguồn Internet/băng rộng đều do ITU cung cấp nên không độc lập; khớp nhau không chứng minh dữ liệu đúng.
- Bộ tiêm lỗi chỉ dựa trên cặp 1 và một số kiểu lỗi tổng hợp; chưa bao phủ lỗi ngữ nghĩa của chỉ tiêu.
- AI có thể bỏ sót hoặc báo nhầm; mọi cảnh báo AI được kiểm tra rule_id, mức độ và tham chiếu hàng, và nếu một lô lỗi/không hợp lệ thì cả lần chạy chuyển sang bộ quy tắc dự phòng.
- Khi có API key, lần chạy đầu gọi AI thật; các lần sau dùng lại quyết định đã lưu tại `reports/ai_decisions/` nên cùng seed cho cùng cảnh báo và chỉ số. Nếu nguồn phát hiện khác nhau giữa các seed, bảng nguồn ở mục 1 ghi rõ.
- AI không sửa dữ liệu và không duyệt thay người; mọi kết quả vẫn cần người duyệt đối chiếu hàng gốc.
- Chấm điểm theo một nhóm lỗi cho mỗi cảnh báo. Khi mã bị sửa thành mã không ánh xạ được, quy tắc PERIOD cũng báo thiếu năm ở khóa gốc; cảnh báo dây chuyền này bị tính FP cho nhóm period, nên precision của period thấp hơn các nhóm khác.
- Vài FN còn lại do ô so sánh thiếu giá trị ở nguồn kia hoặc tên địa phương không phân giải được.
- Nhóm công bằng chia theo độ đầy đủ dữ liệu, không phải theo thu nhập hay vùng địa lý.
- Một số cảnh báo có sẵn (ví dụ mã WB không phải ISO3) vẫn tồn tại trong dữ liệu nguồn.
- Chưa có dữ liệu cấp tỉnh/thành; bảng mã tách riêng để thay thế sau.

## 10. Tái lập
```powershell
python scripts/run_eval.py
```
