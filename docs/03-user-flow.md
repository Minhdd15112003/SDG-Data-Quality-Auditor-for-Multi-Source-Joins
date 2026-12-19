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
    LOADED --> S2[2. Ánh xạ & đơn vị]
    S2 --> SUG{Người dùng sửa ánh xạ tay?}
    SUG -->|Có| EDIT[Sửa selectbox có nhãn vai trò / gọi gợi ý AI lại] --> CONFIRM
    SUG -->|Không| CONFIRM[Chọn kiểu mã, đơn vị và tích xác nhận]
    CONFIRM --> UNIT{Đơn vị A và B khác nhau?}
    UNIT -->|Có| CALL[Callout cảnh báo sẽ chặn so sánh giá trị] --> CHECK
    UNIT -->|Không| CHECK{Đã tích xác nhận?}
    CHECK -->|Không| WARN[Chặn chạy, nút bị khóa] --> S2
    CHECK -->|Có| DETECT[ai_detect.detect_with_ai; thiếu vai trò cột vẫn chạy + SCHEMA_COLUMN]
    DETECT -->|AI lỗi hoặc cảnh báo sai| FALLBACK[rules.detect_all toàn lần, decision_source=rule_fallback]
    DETECT --> S3[3. Kết quả]
    FALLBACK --> S3
    S3 --> EMPTY{Không có cảnh báo?}
    EMPTY -->|Đúng| DONE1[Thông báo sạch]
    EMPTY -->|Có| FILTER[Lọc nhóm Thiếu kỳ / Đơn vị & giá trị / Sai khóa / Cấu trúc bảng + bộ lọc nâng cao]
    FILTER --> DETAIL[Chọn cảnh báo: lý do, nên làm gì, hàng gốc A/B, số liệu đối chiếu]
    DETAIL --> RANK[Xem bảng xếp hạng và lý do bị loại trong expander]
    DETAIL --> S4[4. Duyệt cảnh báo]
    RANK --> S4
    S4 --> FIELDS{Người duyệt và lý do hợp lệ?}
    FIELDS -->|Thiếu| ERR[Báo lỗi bắt buộc]
    ERR --> S4
    FIELDS -->|Đủ| SAVE[Ghi quyết định + audit, cập nhật danh sách]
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

Sidebar chia 2 nhóm: **Quy trình** (4 bước trên) và **Nâng cao** (`5. Đánh giá`, `6. Tài liệu`).
Các bước 1–4 có thanh tiến trình ở đầu màn và nút Tiếp/Quay lại; điều hướng bằng state chờ
`_goto_page` áp trước khi tạo radio sidebar để không sửa state widget đã tạo.

## 3. Chi tiết từng màn

### Màn 1 – Nạp dữ liệu

Thành phần:

- Radio "Nguồn dữ liệu": `Dùng dữ liệu mẫu` hoặc `Tải file của tôi`.
- Dữ liệu mẫu: hai thẻ đặt cạnh nhau. Thẻ **Demo chính · Hai nguồn khác đơn vị** (`pair2`, chỉ tiêu
  17.6.1, `A = PER_100_POP`, `B = COUNT`, nút `Nạp demo khác đơn vị`) đứng trước; thẻ **Demo bổ sung ·
  Hai nguồn cùng đơn vị** (`pair1`, nút `Nạp cặp cùng đơn vị`) đứng sau. Hai cặp mẫu UI đọc từ
  `data/samples/` kèm `data/samples/manifest.json` (cắt từ `data/raw/`: pair1 50/44 dòng, pair2
  100/55 dòng; giữ trọn mọi năm của các quốc gia được chọn, trải nhiều châu lục).
- Tải file: hai thẻ `Nguồn A · UN SDG` / `Nguồn B · World Bank`, mỗi thẻ có `file_uploader`
  (`file_a`, `file_b`), nút `Nạp hai file`.
- Sau khi nạp: hai thẻ nguồn (tên nguồn, file, số hàng, SHA-256 rút gọn, kết quả quét riêng tư),
  ghi chú giới hạn 20 MB và dữ liệu gửi AI (ánh xạ: header + 5 dòng mẫu; phát hiện: dữ liệu đã
  ánh xạ, không có checkbox đồng ý gửi AI riêng). Hệ thống tự gợi ý ánh xạ ngay: cặp mẫu dùng từ
  đồng nghĩa; file tải lên gọi AI, lỗi thì giữ mặc định để sửa tay. Nút `Tiếp: Kiểm tra ánh xạ →`
  chuyển sang bước 2.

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

### Màn 2 – Ánh xạ & đơn vị

Thành phần:

- Hai cột nguồn A/B, mỗi nguồn là một thẻ có tiêu đề, file, số hàng, SHA; 7 selectbox đã được điền
  sẵn từ bước tự ánh xạ và **có nhãn vai trò tiếng Việt**: Mã địa phương, Tên địa phương, Năm,
  Giá trị, Cột chỉ tiêu (nếu có), Cột chiều phân tổ (nếu có), Cột đơn vị (nếu có). Trong mỗi dropdown
  là tên cột thật của file CSV (với cặp mẫu là `geoAreaCode`, `countryiso3code`, `value`, …).
  Thiếu ô cốt lõi không bắt buộc để chạy; hệ thống cảnh báo ngay trong thẻ và vẫn sinh
  `SCHEMA_COLUMN` mức bảng/cột.
- Selectbox kiểu mã: `auto`, `m49`, `iso3`, `iso2` (hiển thị Tự nhận diện / Mã M49 (UN) /
  Mã ISO3 (3 chữ) / Mã ISO2 (2 chữ); giá trị ban đầu do AI/mặc định gợi ý).
- Ô đơn vị khai báo (mặc định lấy từ meta cặp mẫu; file tải lên mặc định `UNIT_UNKNOWN`).
- Hộp so sánh đơn vị A/B ngay dưới hai thẻ: cùng đơn vị báo xanh; khác đơn vị báo
  `Đơn vị hai nguồn khác nhau: A = …, B = …` kèm giải thích vẫn kiểm tra thiếu kỳ/sai khóa nhưng
  chặn so sánh giá trị; thiếu đơn vị báo chưa đủ để so sánh.
- Nút `Gợi ý ánh xạ bằng AI (A)` / `(B)` — gọi lại AI và điền gợi ý, hiện caption nguồn/model/prompt.
- Checkbox xác nhận ánh xạ; nút `Chạy kiểm tra chất lượng` bị khóa khi chưa tích; nút
  `← Quay lại nạp dữ liệu`. Không có checkbox đồng ý gửi dữ liệu cho AI.
- Dòng thông báo: dữ liệu đã ánh xạ sẽ được gửi tới AI để phát hiện lỗi khi bấm chạy.
- Khi chạy: thanh tiến trình hiện `Đã xử lý X/Y lô · Z/W dòng` sau mỗi lô (kể cả lô từ cache/quyết
  định đã lưu), tối đa 4 lô gửi song song. Nếu thiếu key, thanh báo bộ quy tắc dự phòng xử lý toàn
  bộ dòng (không dùng lại cache phát hiện cũ); nếu AI lỗi giữa chừng, thanh giữ số lô/dòng đã xử lý
  trước khi chuyển dự phòng; spinner và banner nguồn giữ nguyên. Chạy xong có nút `Xem kết quả →`.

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
- 5 thẻ: Cảnh báo, BLOCK · Chặn, REVIEW · Cần duyệt, Ghép được (cả hai), Mất nếu chỉ ghép khóa chung.
- Nếu `comparison_blocked`: callout nổi bật ngay dưới các thẻ, nêu đơn vị A/B (ví dụ
  `PER_100_POP` vs `COUNT`), kèm nút `Xem cảnh báo đơn vị` lọc nhóm Đơn vị & giá trị và mở cảnh báo.
- Hàng nút lọc nhóm lỗi kèm số lượng: **Tất cả**, **Thiếu kỳ**, **Đơn vị & giá trị** (gồm giá trị/đơn
  vị), **Sai khóa** (gồm mã/trùng khóa/định dạng), **Cấu trúc bảng**. Expander "Bộ lọc nâng cao":
  Loại lỗi chi tiết, Mức độ, Quốc gia (ISO3), Năm.
- Bố cục hai cột:
  - Trái: bảng danh sách cảnh báo chọn được từng dòng (Mức, Loại lỗi, Phạm vi, Lý do ngắn), sắp
    xếp BLOCK trước.
  - Phải: thẻ chi tiết cảnh báo:
    - nhãn mức độ + nguồn quyết định, tên loại lỗi, phạm vi, `alert_id`, mã quy tắc, phiên bản;
    - "Vì sao cảnh báo này?" (với cảnh báo AI dùng `evidence.ai_reason`), "Nên làm gì?";
    - **Hàng gốc hai nguồn**: hai thẻ Nguồn A / Nguồn B, mỗi hàng ghi file + dòng CSV, mã/tên gốc,
      năm, giá trị gốc, đơn vị; nguồn thiếu hàng được ghi rõ. Với cảnh báo đơn vị toàn chỉ tiêu, hiển
      thị đơn vị khai báo A/B; với cảnh báo mức bảng/cột, ghi rõ không gắn hàng cụ thể.
    - **Số liệu đối chiếu**: giá trị/đơn vị A và B, chênh lệch nếu `VALUE_DIFF`, `quality_flag`.
    - Nút chính `Duyệt cảnh báo này →` (chuyển sang bước 4 với cảnh báo được chọn sẵn); nút AI chỉ
      viết lại giải thích thành đoạn văn dài hơn; expander "Bằng chứng kỹ thuật & ngưỡng".
- Expander cuối trang "Bảng xếp hạng sau khi loại dòng lỗi" (loại `BLOCK`/`MISSING`, gồm cả `BLOCK`
  do AI chọn) kèm bảng lý do các địa phương bị loại.
- Khi `comparison_blocked`, cảnh báo `UNIT_DECLARED_MISMATCH` được mở sẵn nếu có trong danh sách.

Nhánh trạng thái:

| Điều kiện | Hiển thị |
| --- | --- |
| Chưa chạy kiểm tra | "Chưa có kết quả. Hãy xác nhận ánh xạ…" |
| Không cảnh báo | "Không phát hiện cảnh báo nào." |
| Bộ lọc không khớp | "0/N cảnh báo khớp bộ lọc." |
| Cảnh báo mức bảng/cột | "Cảnh báo áp dụng cho cả chỉ tiêu/cột…" |

### Màn 4 – Duyệt cảnh báo

Thành phần:

- Tiến độ `Đã duyệt X/Y cảnh báo`, ô `Tên người duyệt *` (giữ trong phiên).
- Ba nút lọc danh sách: `Chưa duyệt`, `Đã duyệt`, `Tất cả` kèm số lượng; mặc định `Chưa duyệt`.
- Bố cục hai cột:
  - Trái: bảng danh sách cảnh báo chọn được (Trạng thái, Mức, Loại lỗi, Phạm vi), sắp xếp BLOCK trước.
    Cảnh báo được gửi từ nút `Duyệt cảnh báo này →` ở màn 3 được chọn sẵn.
  - Phải: thẻ cảnh báo đang chọn (đầu mục, lý do, nên làm gì, hàng gốc hai nguồn, quyết định cũ nếu
    có) + form: radio quyết định `Xác nhận lỗi`, `Bỏ qua`, `Cần kiểm tra thêm`; textarea lý do (bắt
    buộc khi Bỏ qua); nút `Ghi quyết định`. Ghi xong: hiện thông báo, cập nhật tiến độ/danh sách; nếu
    đang ở bộ lọc Chưa duyệt thì tự chọn cảnh báo chưa duyệt kế tiếp.
- Bảng đã duyệt (loại lỗi hiển thị tiếng Việt) + nút tải `review_queue.csv`.
- Nút tải `merged_quality.csv`.
- Nạp dữ liệu mới hoặc chạy kiểm tra mới sẽ đặt lại danh sách duyệt, bộ lọc và cảnh báo đang chọn.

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
| `reviews` | list | Các quyết định duyệt của kết quả hiện tại (reset khi nạp/chạy mới) |
| `metrics` | dict | Kết quả đánh giá vừa chạy trong phiên |
| `nav_page`, `nav_extra`, `_goto_page` | str / None | Trang đang chọn ở sidebar; `_goto_page` là trang đích chờ áp trước khi tạo radio |
| `selected_alert_id`, `focus_alert_id` | str / None | Cảnh báo đang xem ở màn 3 và cảnh báo được chọn sẵn ở màn 4 |
| `result_group`, `result_version` | str / int | Nhóm lỗi đang lọc; phiên bản kết quả dùng đặt lại key bảng chọn dòng |
| `flt_rules`, `flt_sev`, `flt_iso`, `flt_year` | nhiều kiểu | Bộ lọc nâng cao ở màn 3 |
| `review_filter`, `review_flash`, `reviewer_name` | str / None | Bộ lọc danh sách duyệt, thông báo sau khi lưu, tên người duyệt |
| `mapping_confirmed`, `load_mode` | bool / str | Xác nhận ánh xạ; chế độ nạp dữ liệu mẫu hay tải file |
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

1. Màn 1: bấm `Nạp demo khác đơn vị` (pair2, ánh xạ được tự điền sẵn) → `Tiếp: Kiểm tra ánh xạ →`.
2. Màn 2: thấy callout `Đơn vị hai nguồn khác nhau: A = PER_100_POP, B = COUNT` → tích xác nhận → chạy.
3. Màn 3: banner chặn so sánh và cảnh báo đơn vị mở sẵn → xem lý do, hàng gốc/đơn vị khai báo;
   bấm nhóm `Thiếu kỳ` để xem một cảnh báo thiếu năm và hai hàng gốc.
4. Màn 4: bấm `Duyệt cảnh báo này →` từ màn 3 → nhập người duyệt, chọn "Xác nhận lỗi", ghi, tải hai CSV.
5. Màn 5 (nhóm Nâng cao): xem chỉ số và audit.

### B. Người dùng tải file của mình

1. Màn 1: chọn `Tải file của tôi` → tải hai CSV; nếu có cột email → bị từ chối ngay. Nạp xong AI
   tự gợi ý ánh xạ; nếu AI lỗi/không có key, giữ mặc định/rỗng để sửa tay. Bấm
   `Tiếp: Kiểm tra ánh xạ →`.
2. Màn 2: kiểm tra gợi ý ánh xạ theo nhãn vai trò rõ ràng; nếu cột `value` đổi tên (`gia_tri`) vẫn
   được nhận; chọn đơn vị; xác nhận.
3. Màn 3–4 như trên. Cảnh báo `SCHEMA_COLUMN` xuất hiện nếu thiếu vai trò cột cốt lõi (không chặn
   chạy) hoặc cột đổi tên chưa xác nhận; xem trong nhóm `Cấu trúc bảng`.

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
