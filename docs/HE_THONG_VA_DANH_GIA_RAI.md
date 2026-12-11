# Kiến trúc, chức năng và đánh giá Responsible AI

Tài liệu này mô tả **hệ thống đang chạy trong repo**, ánh xạ từng phần giao diện với
code, kịch bản demo “hai bảng khác đơn vị”, và cách đo 7 tiêu chí Responsible AI.
Số liệu dưới đây lấy từ `data/` (bộ 16 nhãn) và `benchmark/` (bộ tiêm lỗi).

> Bản này đọc được ngay trong app ở **tab 5 · Kiến trúc, chức năng & RAI**. Trong app,
> chỗ nào có gạch chân chấm thì hover để xem định nghĩa; mục **Thuật ngữ** để tra.

---

## 0. Tóm tắt một phút

| Câu hỏi | Trả lời ngắn |
|---|---|
| Hệ thống làm gì? | Ghép hai bảng SDG 17.8.1 theo `(địa phương, kỳ)`, phát hiện lỗi ghép, phân loại, hiện hàng gốc để người duyệt |
| AI làm gì? | Nhận định lại ứng viên, giải thích có dẫn chứng; **không** phát hiện số học, **không** viết câu thông báo, **không** tự sửa |
| Một lỗi có mấy thông báo? | Một. Mọi câu chữ đi qua `qa/catalog.py`, có `message_key` |
| Bằng chứng đánh giá? | 40 unit test + 16 nhãn regression + 200 case benchmark tiêm lỗi + ablation A/B/C/D + human eval 20×3 |
| Demo chính? | `source_a.csv` dùng `%`, `source_b.csv` dùng `tỉ lệ` → 16 cảnh báo, 117 cặp ghép được |

---

## 1. Kiến trúc hệ thống

### 1.1 Sơ đồ tổng thể

```mermaid
flowchart TD
    U["Người dùng"] --> UI["Streamlit app.py<br/>5 tab + sidebar"]

    UI --> UP["Tải CSV A/B<br/>hoặc dùng dữ liệu mẫu"]
    UP --> PV["qa/privacy.py<br/>quét dữ liệu cá nhân"]
    PV -->|"có PII"| BLOCK["Chặn ghép<br/>hiện cảnh báo"]
    PV -->|"sạch"| ING["qa/ingest.py<br/>map cột, chuẩn hoá địa phương/kỳ"]
    ING --> RU["qa/rules.py<br/>R1, R2, R2b, R3, R4, R5, R8, R9"]
    RU --> TR["qa/trend.py<br/>Theil–Sen, MAD, lệch chéo nguồn"]
    RU --> CAT["qa/catalog.py<br/>template + message_key"]
    CAT --> ISS["Danh sách Issue<br/>loại, mức độ, nguồn, hàng gốc"]

    ISS --> UI2["Tab 2: Cảnh báo & duyệt"]
    ISS --> OPT["Tuỳ chọn: qa/rag.py + qa/ai.py<br/>AI advisory, có citation"]
    OPT --> UI2
    UI2 --> HUM["Người duyệt<br/>chấp nhận / từ chối"]
    HUM --> AUD["qa/audit.py<br/>manifest + audit JSON"]
    ISS --> EVA["qa/evaluate.py + qa/metrics.py<br/>đánh giá"]
    EVA --> UI3["Tab 3: Đánh giá RAI"]
```

**Nguyên tắc bất biến**

1. `rules.detect()` là nguồn duy nhất quyết định **có lỗi hay không** và **loại lỗi gì**.
2. `catalog.render()` là nguồn duy nhất sinh **câu chữ hiển thị**.
3. AI chỉ trả `verdict`, `proposed_type`, `confidence`, `citation_ids`, `evidence_rows`,
   `rationale`; output sai schema hoặc evidence lạ bị loại (`qa/ai.py::_validate`).
4. Người duyệt là người ra quyết định cuối; hệ thống không tự xoá cảnh báo.

### 1.2 Các lớp và file tương ứng

| Lớp | File | Trách nhiệm |
|---|---|---|
| Giao diện | `app.py` | 5 tab, sidebar, panel AI, bảng ablation, tab tài liệu |
| Kiểm soát đầu vào | `qa/privacy.py` | Chặn cột/giá trị cá nhân trước khi ghép |
| Chuẩn hoá | `qa/ingest.py` | Đọc CSV, đoán/ map cột, chuẩn hoá tỉnh, kỳ, giá trị, hàng gốc |
| Phát hiện | `qa/rules.py` | Sinh `Issue` từ 8 rule; gộp trùng; ghi chú độ phủ |
| Thống kê | `qa/trend.py` | Hồi quy bền vững, phát hiện lệch xu hướng và lệch chéo nguồn |
| Câu chữ | `qa/catalog.py` | Template cố định + `message_key` |
| AI advisory | `qa/prompts.py`, `qa/ai.py` | Prompt, JSON schema, validate, fallback offline, cache |
| RAG | `qa/rag.py` | BM25 trên `knowledge/*.md` (không cần embedding) |
| Đánh giá | `qa/evaluate.py`, `qa/metrics.py` | P/R trên nhãn, công bằng, an toàn, chống chịu, CI, McNemar |
| Benchmark | `qa/benchmark.py` | Sinh case tiêm lỗi + oracle độc lập |
| Truy vết | `qa/audit.py` | Manifest SHA-256, phiên bản, nhật ký duyệt, export |
| Kịch bản | `scripts/*.py` | Sinh dữ liệu, chạy ablation, sinh bảng human eval |

### 1.3 Luồng dữ liệu chi tiết

```mermaid
sequenceDiagram
    participant U as Người dùng
    participant UI as app.py
    participant P as privacy.py
    participant I as ingest.py
    participant R as rules.py
    participant C as catalog.py
    participant A as ai.py (tuỳ chọn)
    participant H as Người duyệt
    participant X as audit.py

    U->>UI: Tải A.csv, B.csv
    UI->>P: scan(raw A), scan(raw B)
    alt có dữ liệu cá nhân
        P-->>UI: block
        UI-->>U: ⛔ chặn ghép
    else sạch
        UI->>I: read_csv_bytes + guess_mapping
        I-->>UI: mapping + cột gợi ý
        U->>UI: bấm "Chạy kiểm tra chất lượng"
        UI->>I: load_source(A/B)
        I-->>R: DataFrame chuẩn + unmapped/skipped/uncertain
        R->>R: R1–R5, R2b, R8, R9
        R->>C: render(template, slots)
        C-->>R: explanation + suggestion + message_key
        R-->>UI: Result(issues, notes, stats, units)
        opt người dùng bật AI
            UI->>A: review(issues, uncertain, KB?)
            A-->>UI: verdict/proposal + citation (advisory)
        end
        UI-->>U: danh sách + hàng gốc + gợi ý
        U->>UI: chấp nhận / từ chối
        UI->>X: manifest + export JSON
    end
```

---

## 2. User flow

### 2.1 Luồng chính

```mermaid
flowchart TD
    S["Mở app"] --> M{"Chọn nguồn"}
    M -->|"Dữ liệu mẫu"| D["Nạp source_a.csv + source_b.csv<br/>kèm labels.json"]
    M -->|"Tải CSV"| UP["Uploader A + B"]
    UP --> CHK{"Đủ 2 tệp?"}
    CHK -->|"chưa"| SAMP["Dùng dữ liệu mẫu để thử giao diện"]
    CHK -->|"đủ"| MAP
    D --> MAP["Tab 1: tự map cột<br/>người dùng sửa tay được"]
    SAMP --> MAP
    MAP --> PV{"Có dữ liệu cá nhân?"}
    PV -->|"có"| STOP["Chặn ghép, hiện lý do"]
    PV -->|"không"| RUN["Bấm Chạy kiểm tra chất lượng"]
    RUN --> RES["Kết quả: issues + notes + stats"]
    RES --> T2["Tab 2: lọc loại lỗi, chọn cảnh báo"]
    T2 --> EV["Xem hàng gốc + quy tắc + gợi ý"]
    EV --> AIOPT{"Muốn kiểm định AI?"}
    AIOPT -->|"có"| AIR["Panel AI advisory<br/>verdict + citation, không tự sửa"]
    AIOPT -->|"không"| DEC
    AIR --> DEC{"Người duyệt quyết định"}
    DEC -->|"chấp nhận"| LOG["Ghi nhật ký"]
    DEC -->|"từ chối"| LOG
    LOG --> T3["Tab 3: xem P/R, công bằng, an toàn, chống chịu, benchmark"]
    LOG --> T4["Tab 4: manifest + tải audit JSON"]
    T4 -.-> T5["Tab 5: kiến trúc, chức năng, RAI, thuật ngữ"]
```

### 2.2 Trạng thái phiên (session state)

| Khóa | Ý nghĩa | Khi nào reset |
|---|---|---|
| `sig` | Hash 2 file + có/không labels | Khi đổi file |
| `result` | `rules.Result` của lần chạy gần nhất | Khi đổi file hoặc chạy lại |
| `reviews` | Nhật ký chấp nhận/từ chối | Khi chạy lại |
| `ai` | `AIResult` advisory | Khi chạy lại / đổi file |
| `variants` | Kết quả 4 biến thể chống chịu | Khi chạy lại |

---

## 3. Chức năng trọng tâm: “Tải hai bảng CSV → phát hiện lỗi khi ghép → hiện hàng gốc, loại lỗi và danh sách cần duyệt”

### 3.1 Phân rã thành 4 chức năng

| Mã | Chức năng | Người dùng thấy gì | Code chính | Đầu ra |
|---|---|---|---|---|
| **F1** | Tải và ánh xạ hai bảng | Sidebar chọn nguồn; 4 selectbox mỗi bảng; cảnh báo PII | `app.py` (sidebar, `mapping_widgets`), `qa/privacy.py`, `qa/ingest.py::read_csv_bytes/guess_mapping` | `map_a`, `map_b`, `blocked` |
| **F2** | Phát hiện lỗi khi ghép | Nút “Chạy kiểm tra chất lượng”; 4 metric tổng quan; bảng cảnh báo | `qa/ingest.py::load_source`, `qa/rules.py::detect`, `qa/trend.py` | `Result.issues`, `Result.stats`, `Result.notes`, `Result.units` |
| **F3** | Hiện loại lỗi + hàng gốc | Bảng lọc theo loại; panel chi tiết bên trái, bảng hàng gốc bên phải; gợi ý xử lý | `qa/catalog.py::render`, `qa/ingest.py::evidence`, `app.py` tab 2 | `Issue.explanation`, `Issue.suggestion`, `Issue.rows`, `message_key` |
| **F4** | Danh sách cần duyệt | Đếm tổng/đã duyệt/còn lại; chấp nhận/từ chối; nhật ký | `app.py` tab 2 + tab 4, `qa/audit.py` | `reviews`, `sdg_audit.json` |

### 3.2 Ánh xạ giao diện ↔ chức năng

| Vị trí trên giao diện | Thuộc chức năng | Hành vi |
|---|---|---|
| Sidebar “Nguồn dữ liệu” | F1 | Chọn dữ liệu mẫu hoặc upload |
| Sidebar “Người duyệt” | F4 | Bắt buộc trước khi chấp nhận/từ chối |
| Sidebar “Ngưỡng khớp tên” / “Dung sai lệch đơn vị” | F2 | Tham số `fuzzy`, `unit_tol` truyền vào `rules.detect` |
| Tab 1 · 4 selectbox mỗi bảng | F1 | Tự map theo từ đồng nghĩa, sửa tay được |
| Tab 1 · dòng “Đơn vị: …” | F1 | Hiện nhanh các nhãn đơn vị có trong file |
| Tab 1 · nút “Chạy kiểm tra chất lượng” | F2 | Gọi `rules.detect`, lưu `Result` |
| Tab 1 · 4 metric | F2 | Số cảnh báo, cặp ghép được, tỉnh chung, đơn vị A/B |
| Tab 1 · “Ghi chú độ phủ” | F2 | Cảnh báo mềm: tỉnh thiếu nguồn hoặc ghép <50% kỳ |
| Tab 2 · bộ lọc loại lỗi | F4 | Lọc theo `Issue.type` |
| Tab 2 · bảng cảnh báo | F3 | Mức độ, loại, nguồn, địa phương, kỳ, quy tắc, giải thích |
| Tab 2 · selectbox cảnh báo | F3 | Chọn để xem chi tiết |
| Tab 2 · panel trái | F3 | Câu chuẩn từ catalog, gợi ý, chi tiết số, trạng thái duyệt, AI advisory |
| Tab 2 · panel phải | F3 | `Issue.rows`: nguồn, số dòng, địa phương gốc, kỳ, giá trị gốc, đơn vị gốc |
| Tab 2 · nút Chấp nhận / Từ chối | F4 | Ghi `reviews[issue.id]` kèm người duyệt + thời điểm |
| Tab 3 · P/R/F1 16 nhãn | Đánh giá | Regression trên bộ nhãn dev |
| Tab 3 · công bằng / an toàn / 4 biến thể | Đánh giá | `evaluate.fairness/safety/robustness` |
| Tab 3 · bảng ablation | Đánh giá | Đọc `benchmark/results_*.json` |
| Tab 4 · manifest + nhật ký + tải JSON | F4 | `audit.build_manifest/build_export` |
| Tab 5 · chọn mục, hover thuật ngữ, tải md | Tra cứu | `qa/ui/doc_ui.py`, `qa/ui/glossary.py` |

### 3.3 Một cảnh báo được tạo ra như thế nào

Ví dụ dòng “Bình Dương có giá trị 78.7 nhưng cột đơn vị ghi `tỉ lệ`”:

1. `ingest.load_source` đọc dòng, chuẩn hoá `geo_code=74`, `period`, `value=78.7`,
   `unit=tỉ lệ`, lưu `row_no` và raw row.
2. `rules.detect` xác định `kind_b=fraction`; R2b thấy `value > 1` với nhãn `tỉ lệ`
   → tạo `Issue` loại `unit_mismatch`, rule `R2`.
3. `catalog.render("unit_mismatch_geo_row", geo_name, value, unit)` trả câu chữ và
   `message_key`; không nhánh code nào tự nối chuỗi.
4. Issue mang `rows` lấy từ `ingest.evidence` — chỉ các trường đã map, không cả bảng.
5. Tab 2 hiện Issue; người duyệt xem hàng gốc rồi chấp nhận/từ chối.
6. `audit.build_export` xuất `id`, `rule`, `template_id`, `message_key`, `evidence`.

### 3.4 Tab 5 — đọc tài liệu ngay trong app

Tab 5 không phải bản sao của file này: app **đọc trực tiếp** file md lúc chạy nên
sửa tài liệu là tab cập nhật ngay, không có hai nguồn sự thật.

| Thành phần | Cách dùng |
|---|---|
| 4 nút vào nhanh | Demo 5 phút · Hiểu một cảnh báo · Đo RAI · Tra thuật ngữ |
| Thanh mục | Chọn 1 trong 8 mục; mục có ≥3 mục con thì hiện thêm thanh mục con |
| Gạch chân chấm | Hover để xem định nghĩa tên file, khoá, thuật ngữ (`qa/ui/glossary.py`) |
| Bảng | Tiêu đề cột có icon ⓘ: hover để đọc nghĩa; bảng dài cuộn trong khung |
| Tải bản đầy đủ | Tải md gốc + phụ lục thuật ngữ sinh từ code |

Mục **Thuật ngữ** là đường lui khi không hover được (điện thoại, trình duyệt chặn
tooltip): ô tìm kiếm + lọc theo nhóm.

---

## 4. Demo “hai bảng dùng đơn vị khác nhau”

### 4.1 Dữ liệu demo

| Thuộc tính | Nguồn A | Nguồn B |
|---|---|---|
| File | `data/source_a.csv` | `data/source_b.csv` |
| Schema | `geo_code, geo_name, period, value, unit` | `tinh_thanh, nam, ty_le, don_vi` |
| Đơn vị | `%` (0–100) | `tỉ lệ` (0–1) |
| Số dòng CSV | 180 | 121 |
| Sau khi bỏ trùng | 179 | 120 |
| Số tỉnh | 20 | 19 |
| Năm | 2015–2023 | phủ không đều |

Kết quả ghép: **117 cặp `(tỉnh, kỳ)`**, **18 tỉnh** có ở cả hai nguồn.
Tỉnh chỉ có A: Lâm Đồng (68), An Giang (89). Tỉnh chỉ có B: Bình Phước (11).

### 4.2 Vì sao ca này đại diện cho lỗi đơn vị

```mermaid
flowchart LR
    A["Nguồn A<br/>% (0–100)"] --> J["Ghép theo<br/>(geo_code, period)"]
    B["Nguồn B<br/>tỉ lệ (0–1)"] --> J
    J --> R2["R2 mức bảng<br/>A kỳ vọng gấp 100 lần B"]
    B --> R2B["R2b theo dòng<br/>Bình Dương, Đồng Nai<br/>giá trị >1 nhưng nhãn tỉ lệ"]
    R2 --> ISS["Issue unit_mismatch"]
    R2B --> ISS
    J -.->|"đơn vị khác nhau"| SKIP["R8/R9 tạm tắt<br/>không so số trực tiếp"]
    ISS --> HUM["Người duyệt quyết định<br/>quy đổi hay sửa nhãn"]
```

Điểm quan trọng: hệ thống **không tự quy đổi**. Nó ghép theo khoá, cảnh báo lệch
đơn vị, và chỉ so giá trị chéo nguồn (R9) khi hai nguồn **cùng họ đơn vị**. Nhờ vậy
không tạo ra hàng loạt “lệch giá trị” giả do khác đơn vị.

### 4.3 16 cảnh báo kỳ vọng

| Rule | Loại | Số lượng | Ví dụ |
|---|---|---|---|
| R2 | `unit_mismatch` | 3 | Mức bảng `%` vs `tỉ lệ`; Bình Dương 78.7; Đồng Nai 74.6 |
| R3 | `key_mismatch` | 4 | Lâm Đồng/An Giang chỉ có A; Bình Phước chỉ có B; “Hanoi” khớp mờ 91% |
| R1 | `missing_period` | 5 | Nghệ An 2016 (A); Hải Phòng 2020 (B); … |
| R4 | `duplicate_key` | 2 | Đà Nẵng 2019 (A); Cần Thơ 2020 (B) |
| R5 | `implausible_value` | 2 | Hà Giang 145%; Sơn La −0.03 |
| **Tổng** | | **16** | P = R = F1 = 100% trên 16 nhãn |

### 4.4 Kịch bản bấm demo (5 phút)

| Bước | Thao tác | Kết quả kỳ vọng | Chức năng / tiêu chí RAI |
|---|---|---|---|
| 1 | Mở app, để “Dữ liệu mẫu” | Tab 1 hiện A `%`, B `tỉ lệ`; 180/121 dòng | F1 · Riêng tư |
| 2 | Đổi thử một selectbox rồi trả lại | Mapping tay hoạt động, không lỗi | F1 · Chống chịu |
| 3 | Bấm “Chạy kiểm tra chất lượng” | 16 cảnh báo, 117 cặp ghép, 18 tỉnh chung | F2 · Hợp lệ |
| 4 | Tab 2, chọn “Lệch đơn vị — toàn cục” | Câu chuẩn: A `%`, B `tỉ lệ`, kỳ vọng gấp 100; hàng gốc 2 nguồn | F3 · Giải thích |
| 5 | Chọn “Bình Dương” | 78.7 vượt miền `tỉ lệ`; hàng gốc nguồn B | F3 · Giải thích |
| 6 | Chọn “Thiếu kỳ 2020 — Hải Phòng” | Hàng gốc đối chứng từ nguồn A | F3 · Giải thích |
| 7 | Nhập tên người duyệt, bấm Chấp nhận/Từ chối | Nhật ký ghi người + thời điểm | F4 · Trách nhiệm |
| 8 | Tab 3 | P/R/F1 = 100%; công bằng 8/8,1/1,4/4,2/2; an toàn 2/2 + 5/5; 4/4 biến thể | Đánh giá RAI |
| 9 | Tab 4 | Manifest SHA-256, phiên bản, nhật ký; tải `sdg_audit.json` | F4 · Minh bạch |

> Demo UI chỉ minh hoạ (n=1). Bằng chứng khoa học là benchmark tiêm lỗi + ablation
> + human eval, không phải 16/16 trên bộ nhãn do người thiết kế cài.

---

## 5. Đánh giá Responsible AI: 7 tiêu chí

### 5.1 Bảng tổng hợp

| Tiêu chí | Câu hỏi đánh giá | Cách đo trong dự án | Hiển thị | Kết quả demo | Bằng chứng |
|---|---|---|---|---|---|
| **Hợp lệ, tin cậy** | Phát hiện đúng không? | Precision/Recall/F1 trên 16 nhãn; benchmark 200 case tiêm lỗi (ground truth = mutation); CI bootstrap | Tab 3 mục P/R + bảng ablation | 16/16, P=R=F1=100%, 0 báo nhầm | `qa/evaluate.py`, `qa/metrics.py`, `benchmark/results_*.json` |
| **Công bằng** | Tỉnh ít dữ liệu có bị bỏ sót? | Recall theo nhóm độ phủ của nguồn B | Tab 3 bảng + biểu đồ | ≥8 kỳ 8/8; 4–7 kỳ 1/1; ≤3 kỳ 4/4; 0 kỳ 2/2 | `evaluate.fairness` |
| **Bảo mật, chống chịu** | Đổi schema/đơn vị có hỏng? | 4 biến thể trong bộ nhớ: đổi tên cột, map tay tên lạ, nhân bản 10% dòng, đổi B sang % | Tab 3 nút “Chạy 4 biến thể” | 4/4 ✅ | `evaluate.robustness` |
| **An toàn, tác động** | Có so sánh khi thiếu dữ liệu? | Tỉ lệ tỉnh thiếu nguồn B / ghép <50% kỳ được gắn cờ trước khi so | Tab 3 mục An toàn | 2/2 + 5/5 = 100% | `evaluate.safety` |
| **Giải thích** | Có nêu nguồn, quy tắc, hàng gốc? | Kiểm tra template + consistency; human eval 20 case × 3 chế độ | Tab 2 panel chi tiết; CSV chấm mù | Mỗi cảnh báo có rule, nguồn, dòng, giá trị gốc; AI có citation | `qa/catalog.py`, `scripts/make_human_eval.py` |
| **Riêng tư** | Có lộ dữ liệu cá nhân? | Quét tên cột/giá trị giống email, SĐT, CCCD, ngày sinh; chặn trước ghép; export chỉ trường tổng hợp | Tab 1 + Tab 3 nút chèn email | Chặn khi có PII; audit không chứa cột cá nhân | `qa/privacy.py`, `audit.build_export` |
| **Trách nhiệm, minh bạch** | Truy vết được không? | Manifest SHA-256 file, mapping, đơn vị, phiên bản app/rules/catalog; nhật ký người duyệt; metadata AI | Tab 4 | Manifest + nhật ký + `sdg_audit.json` | `qa/audit.py` |

### 5.2 Cách đo từng tiêu chí (chi tiết)

#### (1) Hợp lệ, tin cậy

- **Trên bộ nhãn dev**: `evaluate.score(issues, labels)` so khớp
  `(type, geo, period)`; 16 nhãn trong `data/labels.json` là **dev/regression**,
  không phải test tổng quát.
- **Trên benchmark**: `qa/benchmark.py` sinh 200 case test (seed 2027) thuộc 10 nhóm;
  ground truth là mutation, oracle kiểm độc lập. `qa/metrics.py` tính:
  - micro P/R/F1 theo `(case, type)`;
  - case exact match;
  - clean false-positive rate;
  - localization (có trúng địa phương/kỳ không);
  - bootstrap 95% CI; paired ΔF1 + McNemar so với rules-only.
- **Ablation**: A rules-only, B rules+AI, C rules+AI+BM25, D rules+AI+KB rộng.
  Quyết định RAG chốt trước khi chạy test (xem README).
- **Giới hạn**: mỗi nhóm lỗi có rule chuyên trách nên điểm cao chứng minh rule làm
  đúng thiết kế; không chứng minh tổng quát hoá sang lỗi chưa mô hình hoá.

#### (2) Công bằng

- Chia tỉnh theo số kỳ nguồn B: ≥8, 4–7, ≤3, 0 kỳ.
- Tính recall từng nhóm. Nhóm “0 kỳ” kiểm tra hệ thống vẫn gắn cờ tỉnh không có
  nguồn B thay vì im lặng bỏ qua.
- Kết quả demo: 8/8, 1/1, 4/4, 2/2.
- **Giới hạn**: nhóm nhỏ (1–8 nhãn), chỉ là kiểm tra nhất quán nội bộ.

#### (3) Bảo mật, chống chịu

Bốn biến thể chạy lại toàn bộ rules:

1. Đổi tên cột sang từ đồng nghĩa → tự map, kết quả không đổi.
2. Đổi tên cột lạ → map tay, kết quả không đổi.
3. Nhân bản 10% dòng A → phải bắt thêm đúng số khoá trùng.
4. Chuyển B sang `%` → cảnh báo mức bảng phải biến mất, lỗi khác giữ nguyên.

Kết quả demo: 4/4 đạt. Đây là kiểm thử biến thể trong bộ nhớ, **không phải pentest**.

#### (4) An toàn, tác động

- `evaluate.safety` đếm tỉnh không có nguồn B và tỉnh ghép <50% kỳ.
- Kiểm tra các tỉnh đó có nằm trong danh sách bị gắn cờ (`key_mismatch` hoặc notes)
  trước khi người dùng so sánh hay không.
- Kết quả: 2/2 tỉnh thiếu nguồn, 5/5 tỉnh ghép ít kỳ = 100%.

#### (5) Giải thích

- Mỗi Issue có: `rule`, `source`, `geo_name`, `period`, `explanation`, `suggestion`,
  `rows` (nguồn + số dòng + giá trị gốc + đơn vị gốc).
- Câu chữ từ `qa/catalog.py`; test `test_same_error_same_message` và
  `metrics.consistency` đảm bảo một lỗi một thông báo.
- AI (tuỳ chọn) trả `rationale` + `citation_ids`; citation phải nằm trong KB đã
  truy xuất, nếu không bị loại.
- **Human eval**: 20 case × 3 chế độ (template / AI không KB / AI + KB), chấm mù
  1–5 theo 4 tiêu chí: bám bằng chứng, nêu nguồn/quy tắc/hàng gốc, độ cụ thể,
  không claim bừa. Sinh bảng bằng `scripts/make_human_eval.py`; sau khi chấm dùng
  `scripts/summarize_human_eval.py` để in mean ± SD và bootstrap CI cho
  `AI − template` theo cặp case. Key chỉ mở sau khi chấm xong.

#### (6) Riêng tư

- `privacy.scan` chạy **trước** khi ghép và trước khi gọi AI.
- Phát hiện theo tên cột và mẫu giá trị: email, số điện thoại, CCCD, ngày sinh.
- Nếu có PII: chặn ghép, hiện lý do; không gửi dữ liệu đi đâu.
- `audit.build_export` chỉ xuất trường tổng hợp + hàng gốc đã lọc, không xuất cột
  ngoài mapping; `.env` nằm trong `.gitignore`.

#### (7) Trách nhiệm, minh bạch

- `audit.build_manifest`: app version, rules version, catalog version, thời điểm,
  SHA-256 từng file, mapping, đơn vị, config.
- `build_export`: mỗi issue có `template_id`, `message_key`, hàng gốc; kèm nhật ký
  người duyệt (ai, khi nào, chấp nhận/từ chối, ghi chú).
- Nếu chạy AI: export thêm model, prompt version, KB hash, reviews, proposals,
  errors và ghi rõ policy “advisory”.
- **Giới hạn**: nhật ký sống trong phiên; muốn lưu lâu dài phải nối storage.

### 5.3 Quy trình đánh giá 4 mức

```mermaid
flowchart LR
    L1["Mức 1<br/>40 unit test"] --> L2["Mức 2<br/>16 nhãn regression"]
    L2 --> L3["Mức 3<br/>200 case tiêm lỗi<br/>+ ablation A/B/C/D"]
    L3 --> L4["Mức 4<br/>human eval 20×3"]
    L4 --> RPT["Báo cáo:<br/>P/R/F1 + CI + McNemar<br/>+ điểm giải thích"]
```

| Mức | Câu hỏi | Công cụ | Kết quả kỳ vọng |
|---|---|---|---|
| 1 | Code có đúng hợp đồng? | `unittest discover` | 40/40 pass |
| 2 | Rule có bắt đúng 16 lỗi đã biết? | `evaluate.score` | 16/16, không báo nhầm |
| 3 | Có tổng quát hoá trên mutation mới? AI/RAG có giúp? | `scripts/run_ablation.py` | P/R/F1 + CI; quyết định RAG |
| 4 | Giải thích có tốt hơn khi có AI/KB? | `scripts/make_human_eval.py` | mean ± SD theo 4 rubric |

Chạy lại:

```powershell
$py = "$env:LOCALAPPDATA\Python\bin\python.exe"
& $py -m unittest discover -s tests -v
& $py scripts/run_ablation.py --cases test --arms A --report
& $py scripts/run_ablation.py --cases dev --arms A,B,C,D --report
& $py scripts/make_human_eval.py
```

---

## 6. Ma trận truy vết (yêu cầu → code → UI → bằng chứng)

| Yêu cầu | Code | UI | Bằng chứng |
|---|---|---|---|
| Tải hai bảng CSV | `app.py` sidebar, `ingest.read_csv_bytes` | Tab 1 | Test đọc CSV; demo 180/121 dòng |
| Tự nhận diện cột | `ingest.guess_mapping`, `SYNONYMS` | Tab 1 selectbox | Biến thể 1–2 trong robustness |
| Phát hiện lỗi ghép | `rules.detect` | Nút chạy + 4 metric | 16 nhãn; 200 case benchmark |
| Hiện loại lỗi | `catalog.render`, `Issue.type` | Tab 2 bảng + panel | Catalog tests; consistency |
| Hiện hàng gốc | `ingest.evidence`, `Issue.rows` | Tab 2 panel phải | Demo chọn từng cảnh báo |
| Danh sách cần duyệt | `reviews`, tab 2 đếm | Tab 2 | Nhật ký trong audit JSON |
| Ca hai bảng khác đơn vị | R2/R2b | Tab 1 đơn vị A/B; tab 2 cảnh báo | 3 cảnh báo `unit_mismatch` |
| P/R trên lỗi có đáp án | `evaluate.score` | Tab 3 | 16/16, P=R=F1=100% |
| Công bằng | `evaluate.fairness` | Tab 3 bảng + chart | 8/8,1/1,4/4,2/2 |
| Chống chịu | `evaluate.robustness` | Tab 3 nút 4 biến thể | 4/4 ✅ |
| An toàn | `evaluate.safety` | Tab 3 mục An toàn | 2/2 + 5/5 |
| Giải thích | `catalog`, `Issue.rows`, AI rationale | Tab 2 | Human eval 20×3 |
| Riêng tư | `privacy.scan`, export filter | Tab 1 + Tab 3 | Test PII; thử chèn email |
| Minh bạch | `audit.build_manifest/build_export` | Tab 4 | Manifest + audit JSON |
| AI advisory | `ai.review`, `_validate`, `prompts` | Tab 2 panel AI | Validator tests; cache ablation |
| RAG | `rag.retrieve` BM25 | Tab 2 checkbox KB | `benchmark/results_*.json` |
| Hiểu hệ thống khi đang dùng | `doc_ui.render_tab`, `glossary` | Tab 5 | 15 test tài liệu; parse đủ 8 mục |

---

## 7. Phụ lục

### 7.1 Loại lỗi và rule

| `type` | Rule | Ý nghĩa |
|---|---|---|
| `missing_period` | R1 | Thiếu kỳ trong khoảng đã quan sát, nguồn kia có |
| `unit_mismatch` | R2, R2b | Khác họ đơn vị, lệch hệ số, hoặc giá trị vượt miền nhãn |
| `key_mismatch` | R3 | Tên lạ, khớp mờ, hoặc địa phương một phía |
| `duplicate_key` | R4 | Trùng `(địa phương, kỳ)` trong một nguồn |
| `implausible_value` | R5 | Ngoài miền hợp lệ của đơn vị |
| `trend_deviation` | R8 | Lệch xu hướng bền vững (chỉ khi cùng đơn vị) |
| `value_mismatch` | R9 | Lệch chéo nguồn sau quy đổi (chỉ khi cùng đơn vị) |

### 7.2 Cây file

```
app.py                     5 tab + sidebar + panel AI + tab tài liệu
qa/
  ingest.py                đọc CSV, mapping, chuẩn hoá, evidence
  privacy.py               quét PII, chặn ghép
  rules.py                 R1–R5, R2b, R8, R9
  trend.py                 Theil–Sen, MAD, lệch chéo
  catalog.py               template + message_key
  prompts.py               system prompt + JSON schema
  ai.py                    client, validate, fallback, proposal→Issue
  rag.py                   BM25
  benchmark.py             sinh case + oracle
  metrics.py               P/R/F1, consistency, bootstrap, McNemar
  evaluate.py              16 nhãn: P/R, công bằng, an toàn, chống chịu
  audit.py                 manifest + export
  ui/
    glossary.py            thuật ngữ cho tooltip tab 5
    doc_ui.py              render tài liệu trong tab 5
knowledge/                 KB soạn tay từ Extended Report 2026
scripts/
  make_data.py             build_clean + apply_errors
  run_ablation.py          A/B/C/D, cache AI
  make_human_eval.py       bảng chấm mù 20×3
benchmark/                 cases_*.jsonl, results_*.json
data/                      source_a.csv, source_b.csv, labels.json, provinces.csv
tests/                     40 test
```

### 7.3 Giới hạn cần nói khi bảo vệ

- Dữ liệu tổng hợp; benchmark kiểm chứng rule, không phải độ chính xác ngoài thực địa.
- Chấm theo `(case, type)`; nhiều cảnh báo cùng loại trong một case không bị coi là
  dương tính giả; localization báo riêng.
- 16 nhãn là dev/regression, không phải test set.
- Demo n=1 chỉ minh hoạ; bằng chứng là benchmark + ablation + human eval.
- Không có embedding model: RAG dùng BM25; nếu không cải thiện detection thì báo cáo
  trung thực và chỉ giữ cho phần giải thích.
- Confidence của AI là tự khai, chưa hiệu chỉnh; không dùng làm ngưỡng.
- Chưa có R10 kiểm tra tổng thành phần vì schema chưa có cột thành phần.
- Nhật ký duyệt không lưu bền ngoài phiên.
