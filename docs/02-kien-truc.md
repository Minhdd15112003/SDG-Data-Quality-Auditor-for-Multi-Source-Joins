# Kiến trúc dự án

## 1. Nguyên tắc thiết kế

1. **Quy tắc trước, AI sau.** Mọi kết luận lỗi do code quyết định với ngưỡng trong
   `config/rules.yaml`. AI không được tạo/xóa cảnh báo, không sửa dữ liệu, không duyệt.
2. **Không tự sửa dữ liệu.** Hệ thống chỉ báo lỗi, đề xuất hướng xử lý; người duyệt quyết định.
3. **Truy vết được.** Mỗi cảnh báo trỏ về `source_file` + `source_row` và giữ `raw_rows`.
4. **Cổng riêng tư đặt trước.** File bị quét PII trước khi parse, trước khi gọi AI.
5. **Tách bộ phát hiện khỏi đáp án.** `src/rules.py` không import `src/inject.py` hay ground truth.
6. **Cấu hình có phiên bản.** Thay đổi ngưỡng/mức độ phải tăng `version` trong `rules.yaml`.

## 2. Sơ đồ thành phần

```mermaid
flowchart TB
    subgraph UI["Giao diện Streamlit - app.py"]
        S1[1. Nạp dữ liệu]
        S2[2. Ánh xạ cột và đơn vị]
        S3[3. Kết quả]
        S4[4. Duyệt]
        S5[5. Đánh giá]
    end

    subgraph CORE["Lõi xử lý - src"]
        LOAD[load.py]
        KEYS[keys.py]
        NORM[normalize.py]
        PRIV[privacy.py]
        RULES[rules.py]
        MERGE[merge.py]
        AUDIT[audit.py]
        AI[ai.py]
    end

    subgraph EVAL["Đánh giá - src"]
        INJECT[inject.py]
        EV[evaluate.py]
    end

    subgraph CFG["Cấu hình"]
        SRC[config/sources.yaml]
        RUL[config/rules.yaml]
    end

    subgraph DATA["Dữ liệu"]
        RAW[data/raw/*.csv + manifest.json]
        REP[reports/rai_report.md + metrics.json]
        DB[data/audit.sqlite3]
    end

    S1 --> PRIV --> LOAD --> NORM --> KEYS
    S2 --> LOAD
    S2 --> NORM
    S2 --> RULES
    S3 --> RULES
    S4 --> AUDIT
    S4 --> PRIV
    S5 --> EV
    LOAD --> SRC
    LOAD --> RAW
    RULES --> RUL
    RULES --> MERGE
    EV --> INJECT
    EV --> RULES
    EV --> REP
    S2 --> AI
    S3 --> AI
    AI --> PRIV
    AUDIT --> DB
```

## 3. Trách nhiệm từng module

| File | Trách nhiệm | Hàm/đối tượng chính |
| --- | --- | --- |
| `app.py` | 5 màn hình nghiệp vụ + 1 màn tài liệu tĩnh, giữ session state, gọi lõi, không chứa logic phát hiện | `screen_load`, `screen_mapping`, `screen_results`, `screen_review`, `screen_evaluation`, `screen_docs` |
| `src/load.py` | Đọc CSV, giới hạn dung lượng, dò encoding, gợi ý ánh xạ, nạp cặp mẫu, tính SHA | `read_csv_bytes`, `scan_upload`, `suggest_mapping`, `frame_from_mapping`, `load_sample_pair` |
| `src/privacy.py` | Quét PII, từ chối dữ liệu cá nhân, xuất CSV an toàn | `scan_dataframe`, `assert_safe`, `safe_export` |
| `src/keys.py` | Chuẩn hóa mã M49/ISO2/ISO3, tên → ISO3, ghi chú định dạng | `normalize_code`, `m49_to_iso3`, `iso3_from_name` |
| `src/normalize.py` | Parse số/năm/chiều, tạo schema chuẩn, đơn vị mặc định | `normalize_frame`, `parse_number`, `parse_year` |
| `src/merge.py` | Khóa ghép, khử trùng, outer join, thống kê mất dòng | `joinable`, `deduplicate`, `outer_join` |
| `src/rules.py` | 10 quy tắc, gắn `quality_flag`, giải thích cảnh báo bằng quy tắc | `detect_all`, `key_alerts`, `period_alerts`, `unit_alerts`, `value_alerts`, `apply_quality_flags`, `explain_alert_rule` |
| `src/audit.py` | Nhật ký SQLite append-only, chặn sửa/xóa | `init_db`, `log_event`, `read_events`, `try_mutation` |
| `src/ai.py` | Gọi SubQ (OpenAI-compatible), schema JSON, cache, dự phòng | `suggest_mapping`, `explain_alert`, `_call`, `api_config` |
| `src/inject.py` | Sinh bản sao lỗi có đáp án cho 12 kiểu lỗi + 3 bẫy | `inject_pair`, `write_injected`, `ERROR_GROUPS` |
| `src/evaluate.py` | Chấm điểm, công bằng, chống chịu, riêng tư, an toàn, giải thích, audit, render báo cáo | `run_all`, `run_seed`, `score_seed`, `aggregate`, `render_report` |
| `scripts/fetch_data.py` | Tải UN/WB, chuẩn hóa, ghi snapshot + manifest, `--check` offline | `main`, `fetch_un`, `fetch_world_bank` |
| `scripts/run_eval.py` | Chạy đánh giá end-to-end, in tóm tắt | `main` |

## 4. Pipeline xử lý một lần kiểm tra

```mermaid
flowchart TD
    A[CSV A] --> B[load.read_csv_bytes]
    B --> C[privacy.scan_dataframe]
    C -->|có PII| X[Từ chối, không parse, không gọi AI]
    C -->|sạch| D[load.frame_from_mapping]
    E[CSV B] --> B2[load.read_csv_bytes] --> C2[quét PII] --> D2[frame_from_mapping]
    D --> N[normalize.normalize_frame]
    D2 --> N
    N --> K[keys.normalize_code: M49/ISO2/ISO3 -> ISO3]
    K --> R1[rules.key_alerts + duplicate_alerts]
    R1 --> R2[rules.period_alerts]
    R2 --> R3[rules.unit_alerts]
    R3 --> J[merge.outer_join + deduplicate]
    J --> R4[rules.value_alerts]
    R4 --> F[rules.apply_quality_flags]
    F --> O[Kết quả: alerts, merged, stats]
    O --> UI1[Màn 3: lọc, lý do, hàng gốc]
    O --> UI2[Màn 4: duyệt, xuất CSV]
    O --> A1[audit.log_event]
```

Thứ tự cố định: schema → khóa → trùng khóa → kỳ → đơn vị → ghép → giá trị → gắn cờ.
Lý do: lỗi khóa làm sai khóa ghép nên phải bắt trước; lỗi đơn vị phải chặn trước khi so giá trị.

## 5. Hợp đồng dữ liệu

### 5.1 Bảng chuẩn hóa (một dòng = một quan sát)

| Cột | Ý nghĩa |
| --- | --- |
| `source_id` | `A` hoặc `B` |
| `source_file` | Tên file gốc |
| `source_row` | Số dòng trong CSV gốc (bắt đầu từ 2, không ghi đè) |
| `entity_code_raw` | Mã địa phương như trong nguồn |
| `entity_name_raw` | Tên địa phương như trong nguồn |
| `iso3` | Mã chuẩn hóa; `None` nếu không ánh xạ được |
| `year` | Năm (số nguyên) |
| `indicator` | Mã chỉ tiêu, ví dụ `17.8.1` |
| `dimensions` | Chuỗi phân tổ đã chuẩn hóa; rỗng = mức tổng |
| `value_raw` | Giá trị gốc dạng chuỗi |
| `value` | Giá trị số; giữ `NaN` nếu nguồn để trống |
| `unit` | Đơn vị chuẩn (`PERCENT`, `PER_100_POP`, `COUNT`, `UNIT_UNKNOWN`) |

Khóa ghép: `(iso3, year, indicator, dimensions)`. Dòng `iso3` hoặc `year` rỗng không vào join.

### 5.2 Cảnh báo

```json
{
  "alert_id": "AL-00001",
  "rule_id": "UNIT_DECLARED_MISMATCH",
  "severity": "BLOCK",
  "iso3": null,
  "year": null,
  "source_file": null,
  "source_row": null,
  "raw_rows": [],
  "evidence": { "indicator": "17.6.1", "units_a": ["PER_100_POP"], "units_b": ["COUNT"] },
  "rule_version": "1.0.0"
}
```

### 5.3 Manifest (`data/raw/manifest.json`)

Mỗi nguồn ghi: `source, url, params, fetched_at, file, sha256, rows, rows_fetched, entities,
years, unit, dimension_values / aggregates_removed, unmapped_or_aggregate_codes /
codes_not_in_country_list, rows_without_value`. Đây là bằng chứng "phiên bản hai nguồn".

## 6. Cấu hình

`config/rules.yaml` (v1.0.0):

- `thresholds`: `value_diff_pct_points: 1.0`, `value_diff_relative: 0.05`,
  `scale_factors: [100, 0.01, 1000, 0.001, 1000000]`, `scale_rel_tolerance: 0.05`,
  `percent_min/max: 0/100`, `max_file_mb: 20`, `year_min/max`.
- `severities`: BLOCK/REVIEW/INFO cho từng mã.
- `descriptions`: mô tả tiếng Việt.
- `labels_vi`: tên hiển thị trên giao diện.
- `version`: phiên bản quy tắc, gắn vào từng cảnh báo.

`config/sources.yaml`:

- `pairs.pair1`: UN `IT_USE_ii99` ↔ WB `IT.NET.USER.ZS`, cùng `PERCENT` — dùng đo precision/recall.
- `pairs.pair2`: UN `IT_NET_BBND` (mức `ANYS`, `PER_100_POP`) ↔ WB `IT.NET.BBND` (`COUNT`) — demo chặn đơn vị.
- `overall_dimensions` là bộ lọc lấy mức tổng; giá trị thực tế được in và ghi vào manifest.

## 7. Tách bộ phát hiện khỏi đánh giá

- `src/rules.py` chỉ nhận hai DataFrame và `rules`; không đọc `data/eval/`, không import `inject`.
- `src/inject.py` tạo bản sao lỗi + `ground_truth` (bảng `error_group, error_type, iso3, year,
  source_file, source_row, old_value, new_value`).
- `src/evaluate.py` là nơi duy nhất ghép cảnh báo với đáp án.
- Test `test_detector_does_not_import_inject` chặn hồi quy.

Nhờ vậy, cùng một bộ phát hiện vừa chạy trên dữ liệu người dùng, vừa chạy trên dữ liệu tiêm lỗi.

## 8. Riêng tư, an toàn, AI

- **Cổng PII**: `privacy.scan_dataframe` dò email, số điện thoại, số định danh, ngày sinh,
  tên người. Có phát hiện → `PrivacyError` trước khi parse.
- **Xuất CSV**: `privacy.safe_export` chỉ giữ cột cho phép và vô hiệu hóa công thức
  (`=`, `+`, `-`, `@`).
- **Nhật ký**: `data/audit.sqlite3`, trigger chặn `UPDATE`/`DELETE`; sự kiện gồm `load_sample`,
  `load_upload`, `detect`, `review`, `ai_explain`, `evaluation`.
- **AI**: gửi tối đa headers + 3 dòng mẫu (mapping) hoặc evidence cảnh báo (giải thích);
  không gửi toàn bộ bảng. Kết quả phải khớp schema JSON; gợi ý cột phải tồn tại trong file.
  Thiếu key/lỗi/timeout/429/JSON hỏng → dự phòng từ đồng nghĩa hoặc mẫu tiếng Việt.
  Cache theo hash đầu vào kèm model, thời điểm, phiên bản prompt.

## 9. Cây thư mục

```text
app.py                     # 5 màn hình nghiệp vụ + 1 màn tài liệu tĩnh
src/
  keys.py                  # mã địa phương
  load.py                  # đọc CSV, ánh xạ, cặp mẫu
  normalize.py             # schema chuẩn
  merge.py                 # join, khử trùng
  rules.py                 # 10 quy tắc + giải thích quy tắc
  privacy.py               # PII + xuất an toàn
  audit.py                 # SQLite append-only
  ai.py                    # SubQ + dự phòng + cache
  inject.py                # tiêm lỗi + ground truth
  evaluate.py              # chấm điểm + báo cáo
config/
  sources.yaml             # cặp dữ liệu, chỉ tiêu, đơn vị
  rules.yaml               # ngưỡng, mức độ, nhãn, version
scripts/
  fetch_data.py            # tải + snapshot + manifest
  run_eval.py              # sinh báo cáo
data/
  raw/                     # 4 CSV + manifest.json (commit kèm repo)
  eval/                    # sinh khi chạy, không commit
reports/                   # metrics.json, rai_report.md, mẫu cảnh báo
static/                    # web tĩnh sinh từ docs/, phục vụ tại /app/static/
tests/                     # quy tắc, tiêm lỗi, AI, fetch
docs/                      # tài liệu này
```

## 10. Chạy và phụ thuộc

- Python 3.11+ (đã chạy với 3.14.3), thư viện: `pandas`, `streamlit`, `pyyaml`, `pycountry`,
  `requests`, `python-dotenv`, `openai`, `pytest`; `markdown` chỉ dùng để build web tĩnh.
- Lệnh: `streamlit run app.py`, `python scripts/fetch_data.py --check`,
  `python scripts/run_eval.py`, `python -m pytest -q`, `python scripts/build_docs.py`.
- Không cần mạng để demo: snapshot đã commit; AI không bắt buộc. Màn 6 cần
  `static/index.html` (đã commit) và `.streamlit/config.toml` bật `server.enableStaticServing`.
  Chạy Streamlit từ thư mục gốc để đọc được cấu hình này.

## 11. Điểm mở rộng dự kiến

- Đổi "địa phương" từ quốc gia sang tỉnh/thành: thay bảng mã trong `src/keys.py`, giữ nguyên
  khóa ghép và quy tắc.
- Thêm cặp chỉ tiêu: khai báo trong `config/sources.yaml`, không sửa code phát hiện.
- Thêm quy tắc: thêm hàm trong `src/rules.py`, ngưỡng + mức + nhãn trong `rules.yaml`,
  tăng `version`, thêm ca dương/âm trong `tests/test_rules.py`.
- Thay SQLite bằng kho log tập trung: chỉ thay `src/audit.py`, giữ nguyên lời gọi.
