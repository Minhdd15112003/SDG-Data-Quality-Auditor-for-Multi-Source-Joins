# User flow

## 1. Vai trò và mục tiêu

| Vai | Mục tiêu | Màn hình dùng |
| --- | --- | --- |
| Người phân tích dữ liệu | Nạp hai bảng, xác nhận ánh xạ, xem lỗi và bằng chứng | 1 → 2 → 3 |
| Người duyệt | Quyết định từng cảnh báo, ghi lý do, xuất danh sách | 4 |
| Người đánh giá / giảng viên | Xem chỉ số Responsible AI, audit, tái lập | 5 |

Không có đăng nhập, phân quyền hay nhiều người dùng đồng thời — ngoài phạm vi đồ án.
Phiên làm việc là một cửa sổ Streamlit; dữ liệu nằm trong `st.session_state` của phiên đó.

## 2. Sơ đồ tổng

```mermaid
flowchart TD
    START([Mở ứng dụng]) --> S1[1. Nạp dữ liệu]
    S1 --> MODE{Chọn cách nạp}
    MODE -->|Cặp mẫu| PAIR[Chọn pair1 hoặc pair2]
    MODE -->|Tải hai CSV| UP[Chọn file A và B]
    PAIR --> LOADED[Hiện số hàng, SHA-256, quét riêng tư, tự ánh xạ]
    UP --> PII{File có PII?}
    PII -->|Có| REJECT[Từ chối, báo cột bị chặn]
    REJECT --> S1
    PII -->|Không| AUTOMAP[Tự gợi ý ánh xạ bằng AI; lỗi thì giữ mặc định]
    AUTOMAP --> LOADED
    LOADED --> S2[2. Ánh xạ cột và đơn vị]
    S2 --> SUG{Người dùng sửa ánh xạ tay?}
    SUG -->|Có| EDIT[Sửa selectbox / gọi gợi ý AI lại] --> CONFIRM
    SUG -->|Không| CONFIRM[Chọn kiểu mã, đơn vị và tích xác nhận]
    CONFIRM --> CHECK{Đã tích xác nhận?}
    CHECK -->|Không| WARN[Chặn chạy, nút bị khóa] --> S2
    CHECK -->|Có| DETECT[ai_detect.detect_with_ai; thiếu vai trò cột vẫn chạy + SCHEMA_COLUMN]
    DETECT -->|AI lỗi hoặc cảnh báo sai| FALLBACK[rules.detect_all toàn lần, decision_source=rule_fallback]
    DETECT --> S3[3. Kết quả]
    FALLBACK --> S3
    S3 --> EMPTY{Không có cảnh báo?}
    EMPTY -->|Đúng| DONE1[Thông báo sạch]
    EMPTY -->|Có| FILTER[Lọc theo loại lỗi / mức / ISO3 / năm]
    FILTER --> DETAIL[Mở cảnh báo: lý do, hướng xử lý, hai hàng gốc, bằng chứng]
    DETAIL --> RANK[Xem bảng xếp hạng và lý do bị loại]
    DETAIL --> S4[4. Duyệt]
    RANK --> S4
    S4 --> FIELDS{Người duyệt và lý do hợp lệ?}
    FIELDS -->|Thiếu| ERR[Báo lỗi bắt buộc]
    ERR --> S4
    FIELDS -->|Đủ| SAVE[Ghi quyết định + audit]
    SAVE --> EXPORT[Xuất review_queue.csv và merged_quality.csv]
    S3 --> S5[5. Đánh giá]
    S5 --> RUNCHK{Đã có metrics.json?}
    RUNCHK -->|Có| SHOW[Hiện bảng chỉ số, audit]
    RUNCHK -->|Không| RUNBTN[Bấm chạy bộ tiêm lỗi]
    RUNBTN --> RUNALL[run_all: tiêm lỗi, chấm điểm, ghi báo cáo]
    RUNALL --> SHOW
    SHOW --> END([Kết thúc])
    S5 -.-> DOCS[6. Tài liệu: iframe web tĩnh]
    DOCS -.-> END
    DONE1 --> END
    EXPORT --> END
```

## 3. Chi tiết từng màn

### Màn 1 – Nạp dữ liệu

Thành phần:

- Radio "Cách nạp": `Cặp mẫu có sẵn` hoặc `Tải hai file CSV`.
- Cặp mẫu: selectbox `pair1` / `pair2`, caption mô tả cặp, nút `Nạp cặp mẫu`. Hai cặp mẫu UI
  đọc từ `data/samples/` kèm `data/samples/manifest.json` (cắt từ `data/raw/`: pair1 50/44 dòng,
  pair2 100/55 dòng; giữ trọn mọi năm của các quốc gia được chọn, trải nhiều châu lục).
- Tải file: hai `file_uploader` (`file_a`, `file_b`), nút `Nạp hai file`.
- Sau khi nạp: 4 thẻ (số hàng A, số hàng B, SHA-256 A, SHA-256 B), dòng kiểm tra riêng tư,
  ghi chú giới hạn 20 MB và dữ liệu gửi AI (ánh xạ: header + 5 dòng mẫu; phát hiện: dữ liệu đã
  ánh xạ, không có checkbox đồng ý gửi AI riêng). Hệ thống tự gợi ý ánh xạ ngay: cặp mẫu dùng từ
  đồng nghĩa; file tải lên gọi AI, lỗi thì giữ mặc định để sửa tay.

Nhánh lỗi:

| Tình huống | Phản hồi |
| --- | --- |
| Chưa chọn đủ hai file | Cảnh báo "Cần chọn đủ hai file CSV." |
| File có email/SĐT/tên người | Bảng các phát hiện PII, từ chối nguồn đó, không parse, không gọi AI |
| File rỗng | Lỗi "File rỗng" |
| Sai encoding | Lỗi encoding, yêu cầu lưu UTF-8 |
| Quá 20 MB | Lỗi dung lượng |

Khi nạp thành công: đặt `session_state.data`, xóa state ánh xạ cũ (`map_*`, `scheme_*`, `unit_*`,
`pending_map_*`, `ai_note_*`) và `mapping`, `result`, `normalized`, `raw`, rồi chạy
`_auto_map_loaded` (ghi `pending_map_*`, `ai_note_*`, `mapping`); ghi audit `load_sample` hoặc
`load_upload`. Cặp mẫu dùng `load_sample_pair(..., mapped=False, manifest_path=SAMPLES_MANIFEST_PATH)`
để giữ header CSV gốc; `data/raw/` đầy đủ vẫn là nguồn của bộ đánh giá.

### Màn 2 – Ánh xạ cột và đơn vị

Thành phần:

- Hai cột nguồn A/B, mỗi bên 7 selectbox đã được điền sẵn từ bước tự ánh xạ. Nhãn vai trò bị ẩn;
  trong mỗi dropdown chỉ có tên cột thật của file CSV (với cặp mẫu là `geoAreaCode`,
  `countryiso3code`, `value`, …). Các khóa vai trò vẫn được dùng trong code. Thiếu ô cốt lõi không
  bắt buộc để chạy; hệ thống vẫn sinh `SCHEMA_COLUMN` mức bảng/cột.
- Selectbox kiểu mã: `auto`, `m49`, `iso3`, `iso2` (giá trị ban đầu do AI/mặc định gợi ý).
- Ô đơn vị khai báo (mặc định lấy từ meta cặp mẫu; file tải lên mặc định `UNIT_UNKNOWN`).
- Nút `Gợi ý ánh xạ bằng AI (A)` / `(B)` — gọi lại AI và điền gợi ý, hiện caption nguồn/model/prompt.
- Checkbox xác nhận ánh xạ; nút `Chạy kiểm tra chất lượng` bị khóa khi chưa tích. Không có checkbox
  đồng ý gửi dữ liệu cho AI.
- Dòng thông báo: dữ liệu đã ánh xạ sẽ được gửi tới AI để phát hiện lỗi khi bấm chạy.
- Khi chạy: thanh tiến trình hiện `Đã xử lý X/Y lô · Z/W dòng` sau mỗi lô (kể cả lô từ cache/quyết
  định đã lưu), tối đa 4 lô gửi song song. Nếu thiếu key, thanh báo bộ quy tắc dự phòng xử lý toàn
  bộ dòng (không dùng lại cache phát hiện cũ); nếu AI lỗi giữa chừng, thanh giữ số lô/dòng đã xử lý
  trước khi chuyển dự phòng; spinner và banner nguồn giữ nguyên.

Ràng buộc:

- Thiếu vai trò cốt lõi không chặn chạy; chỉ cảnh báo ở màn 2 và sinh `SCHEMA_COLUMN` (mức bảng/cột).
- Chưa tích xác nhận → nút chạy bị khóa.
- Gợi ý ánh xạ thất bại/AI lỗi → giữ giá trị mặc định hoặc rỗng để người dùng sửa tay.

Sau khi chạy: đặt `result`, `normalized`, `raw` (hai bảng đã ánh xạ giữ giá trị gốc);
ghi audit `detect` kèm `rules_version`, số cảnh báo, phân bố mức độ,
`detector_source`, `ai_meta`, số cảnh báo ánh xạ.

### Màn 3 – Kết quả

Thành phần:

- Banner nguồn phát hiện: AI (model, prompt, số lô, live/cache/recorded) hoặc quy tắc dự phòng
  kèm lý do; khẳng định không trộn hai nguồn trong một lần chạy.
- 5 thẻ: Cảnh báo, BLOCK, REVIEW, Ghép được (cả hai), Mất khi inner join.
- Banner vàng nếu `comparison_blocked`: "So sánh giá trị đang bị chặn: 17.6.1".
- Bộ lọc: Loại lỗi (tên tiếng Việt), Mức độ, ISO3, Năm.
- Bảng cảnh báo: `alert_id`, Loại lỗi, `severity`, `iso3`, `year`, `source_file`,
  `source_row`, Nguồn, Lý do.
- Chi tiết cảnh báo:
  - tiêu đề: tên loại lỗi • mức • "địa phương X, năm Y";
  - caption ghi `alert_id`, mã quy tắc, phiên bản quy tắc, nguồn quyết định (`AI` hoặc `quy tắc dự phòng`);
  - "Vì sao cảnh báo này?" (với cảnh báo AI dùng `evidence.ai_reason`), "Hướng xử lý";
  - expander bằng chứng + ngưỡng;
  - bảng hàng gốc hai nguồn cạnh nhau;
  - nút AI tùy chọn (không bắt buộc để hiểu lý do);
  - cột phải: số liệu hai nguồn, đơn vị, chênh lệch, `quality_flag`.
- Bảng xếp hạng loại `BLOCK`/`MISSING` (gồm cả `BLOCK` do AI chọn); expander lý do bị loại.

Nhánh trạng thái:

| Điều kiện | Hiển thị |
| --- | --- |
| Chưa chạy kiểm tra | "Chưa có kết quả. Hãy xác nhận ánh xạ…" |
| Không cảnh báo | "Không phát hiện cảnh báo nào." |
| Bộ lọc không khớp | "0/N cảnh báo khớp bộ lọc." |
| Cảnh báo mức bảng/cột | "Cảnh báo áp dụng cho cả chỉ tiêu/cột…" |

### Màn 4 – Duyệt

Thành phần:

- Ô `Tên người duyệt *`.
- Selectbox cảnh báo theo `alert_id`.
- Radio quyết định: `Xác nhận lỗi`, `Bỏ qua`, `Cần kiểm tra thêm`.
- Textarea lý do (bắt buộc khi Bỏ qua).
- Nút `Ghi quyết định`.
- Bảng đã duyệt (loại lỗi hiển thị tiếng Việt) + nút tải `review_queue.csv`.
- Nút tải `merged_quality.csv`.

Ràng buộc:

| Điều kiện | Phản hồi |
| --- | --- |
| Thiếu tên người duyệt | "Bắt buộc nhập tên người duyệt." |
| Bỏ qua mà không có lý do | "Bỏ qua bắt buộc ghi lý do." |
| Hợp lệ | Ghi vào `session_state.reviews` + audit `review`, hiện bảng và nút xuất |

Bản ghi duyệt: `alert_id, rule_id, severity, iso3, year, decision, reason, reviewer,
decision_source, reviewed_at` (UTC). CSV xuất chỉ giữ cột cho phép trong
`privacy.REVIEW_EXPORT_COLUMNS`.

### Màn 5 – Đánh giá

Thành phần:

- Nút `Chạy bộ tiêm lỗi và tính chỉ số` (lần đầu có gọi AI có thể mất vài phút; có quyết định đã
  lưu thì tái lập nhanh, kể cả khi không có API key). Trên `data/raw/` pair1 hiện tại có 233 lô/lần
  chạy (lô ~20 dòng, tối đa 4 lô song song), nên một lần chạy lạnh đủ baseline + 3 seed hiệu chỉnh
  + 5 seed đánh giá cần khoảng 2.097 lời gọi AI; báo cáo đang commit là kết quả lịch sử 27/28
  lô/lần chạy với nguồn `rule_fallback`.
- Nếu chưa chạy trong phiên: đọc `reports/metrics.json` có sẵn.
- Bảng nguồn quyết định phát hiện theo từng lần chạy (baseline, seed hiệu chỉnh 1–3, seed đánh
  giá 101–105): nguồn, model, prompt, số lô, live/cache/đã lưu, lý do fallback.
- Bảng precision/recall theo nhóm; công bằng top/bottom; chống chịu; riêng tư;
  an toàn; giải thích; audit; phần hạn chế; expander nhật ký kiểm toán.

Luồng nền khi bấm nút: `evaluate.run_all()` → tiêm lỗi seed 1–3 và 101–105 → `detect_with_ai`
(lưu quyết định vào `reports/ai_decisions/`, chỉ lưu lô đã kiểm tra hợp lệ) → chấm điểm → ghi
`reports/rai_report.md`, `reports/metrics.json`, `reports/preexisting_alerts_sample.csv` → ghi
audit `evaluation`.

### Màn 6 – Tài liệu

Không tham gia nghiệp vụ. Nhúng bản web tĩnh của 4 tài liệu và đề bài:

- Nguồn HTML: `static/*.html`, sinh bằng `python scripts/build_docs.py` từ `docs/*.md`.
- Streamlit phục vụ thư mục `static/` tại `/app/static/` khi bật
  `server.enableStaticServing` (`.streamlit/config.toml`).
- `st.iframe("/app/static/index.html", height=600)` — chiều cao được CSS kéo thành
  `calc(100vh - 5rem)` để chiếm gần trọn màn hình; Streamlit chỉ tự đo chiều cao với
  `srcdoc` chứ không đo được URL, nên phải đặt chiều cao cho khung chứa iframe.
- Nút sidebar `Mở tài liệu toàn màn hình` mở `/app/static/index.html` trong tab mới
  (trang tĩnh thuần, không còn khung Streamlit).
- Điều hướng giữa các trang và sơ đồ Mermaid nằm trong iframe; sơ đồ cần Internet để tải
  thư viện từ CDN.
- Nếu chưa build, màn hình báo thiếu và hiện lệnh cần chạy; phần còn lại của ứng dụng không đổi.

## 4. Trạng thái phiên

| Khóa | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `data` | dict | Hai DataFrame + meta (file, SHA, unit, riêng tư) |
| `mapping` | dict | Ánh xạ đang dùng cho mỗi nguồn |
| `normalized` | dict | Hai bảng sau chuẩn hóa |
| `raw` | dict | Hai bảng đã ánh xạ, giữ giá trị gốc + `source_row`, dùng cho AI và hiện hàng gốc |
| `result` | dict | `alerts`, `merged`, `stats`, `rules_version`, `detector_source`, `ai_meta` |
| `reviews` | list | Các quyết định duyệt trong phiên |
| `metrics` | dict | Kết quả đánh giá vừa chạy trong phiên |
| `pending_map_a`, `pending_map_b` | dict | Gợi ý AI chờ áp dụng trước khi tạo widget |
| `ai_note_a`, `ai_note_b` | dict | Nguồn gốc gợi ý AI để hiện caption |
| `map_{side}_{role}`, `scheme_{side}`, `unit_{side}` | str | Giá trị widget màn 2 |
| `file_a`, `file_b` | uploader | File người dùng đã chọn |

Tự ánh xạ khi nạp ghi gợi ý vào `pending_map_*`; đầu màn 2 (trước khi tạo widget) mới áp vào state
của widget. Nút gợi ý AI thủ công cũng ghi `pending_map_*` rồi `st.rerun()`, vì Streamlit không cho
sửa state của widget đã tạo trong cùng lượt chạy. Đây là chi tiết dễ gây lỗi
`StreamlitWidgetAlreadyInstantiatedError` nếu sửa sai thứ tự.

## 5. Ba kịch bản sử dụng

### A. Demo chính: hai nguồn khác đơn vị (pair2)

1. Màn 1: chọn `pair2` → `Nạp cặp mẫu` (ánh xạ được tự điền sẵn).
2. Màn 2: kiểm tra đơn vị `PER_100_POP` vs `COUNT` → tích xác nhận → chạy.
3. Màn 3: lọc "Đơn vị khai báo khác nhau" → xem lý do và hướng xử lý;
   mở một cảnh báo thiếu năm để xem hai hàng gốc.
4. Màn 4: nhập người duyệt, chọn "Xác nhận lỗi", ghi, tải hai CSV.
5. Màn 5: xem chỉ số và audit.

### B. Người dùng tải file của mình

1. Màn 1: tải hai CSV; nếu có cột email → bị từ chối ngay. Nạp xong AI tự gợi ý ánh xạ; nếu AI
   lỗi/không có key, giữ mặc định/rỗng để sửa tay.
2. Màn 2: kiểm tra gợi ý ánh xạ; nếu cột `value` đổi tên (`gia_tri`) vẫn được nhận;
   chọn đơn vị; xác nhận.
3. Màn 3–4 như trên. Cảnh báo `SCHEMA_COLUMN` xuất hiện nếu thiếu vai trò cột cốt lõi (không chặn
   chạy) hoặc cột đổi tên chưa xác nhận.

### C. Tái lập đánh giá Responsible AI

1. `python scripts/run_eval.py` (hoặc bấm nút ở màn 5).
2. Mở `reports/rai_report.md` xem 7 mục tương ứng 7 tiêu chí.
3. `metrics.json` để kiểm tra số liệu; `preexisting_alerts_sample.csv` chứa 10 cảnh báo mẫu để gắn
   nhãn tay (nguồn có 3.104 cảnh báo có sẵn trên dữ liệu sạch).
4. `python -m pytest -q` để kiểm tra quy tắc, tiêm lỗi, AI, fetch.

## 6. Ngoài phạm vi

- Đăng nhập, phân quyền nhiều người, lịch sử duyệt xuyên phiên (audit có, nhưng chưa có UI
  đăng nhập).
- Tự động sửa dữ liệu, tự điền số thiếu, tự quyết định duyệt.
- Dự báo, mô hình học máy truyền thống cho phát hiện lỗi (phát hiện do AI theo prompt hoặc quy tắc
  dự phòng).
- Dữ liệu cấp tỉnh/thành (đã thiết kế để thay bảng mã, chưa kèm dữ liệu).
