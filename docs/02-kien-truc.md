# Kiến trúc dự án

## 1. Nguyên tắc thiết kế

1. **AI quyết định phát hiện, quy tắc dự phòng.** AI nhận dữ liệu đã ánh xạ (thô), tự chọn
   `rule_id` trong `config/rules.yaml` và mức độ `BLOCK/REVIEW/INFO`; hệ thống kiểm tra schema,
   `rule_id`, mức độ, `iso3`/`year` và tham chiếu hàng rồi dựng trường kỹ thuật. Một lỗi AI hoặc
   cảnh báo không hợp lệ khiến **toàn bộ** lần chạy dùng bộ quy tắc dự phòng. AI không sửa dữ liệu,
   không duyệt.
2. **Không tự sửa dữ liệu.** Hệ thống chỉ báo lỗi, đề xuất hướng xử lý; người duyệt quyết định.
3. **Truy vết được.** Mỗi cảnh báo trỏ về `source_file` + `source_row`, giữ `raw_rows` và ghi rõ
   `decision_source` (`ai` hoặc `rule_fallback`).
4. **Cổng riêng tư đặt trước.** File bị quét PII trước khi parse, trước khi gọi AI. Không có
   checkbox đồng ý gửi AI riêng; khi chạy, dữ liệu đã ánh xạ được gửi tới AI và giao diện nêu rõ.
5. **Tách bộ phát hiện khỏi đáp án.** `src/rules.py`, `src/ai_detect.py`, `src/ai.py`,
   `src/merge.py`, `src/normalize.py`, `src/keys.py` không import `src/inject.py` hay ground truth.
6. **Cấu hình có phiên bản.** Thay đổi ngưỡng/mức độ/nhóm phải tăng `version` trong `rules.yaml`.
7. **Không bắt buộc cột cố định.** Header lạ vẫn nạp; thiếu vai trò cốt lõi vẫn chạy và sinh
   `SCHEMA_COLUMN` mức bảng/cột.

## 2. Sơ đồ thành phần

```mermaid
flowchart TB
    subgraph UI["Giao diện Streamlit - app.py"]
        S1[1. Nạp dữ liệu]
        S2[2. Ánh xạ & đơn vị]
        S3[3. Kết quả]
        S4[4. Duyệt cảnh báo]
        S5[5. Đánh giá]
        S6[6. Tài liệu]
    end

    subgraph CORE["Lõi xử lý - src"]
        LOAD[load.py]
        KEYS[keys.py]
        NORM[normalize.py]
        PRIV[privacy.py]
        RULES[rules.py fallback]
        DETECT[ai_detect.py]
        MERGE[merge.py]
        AUDIT[audit.py]
        AI[ai.py client]
        AICACHE[(data/ai_cache.json)]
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
        SAMPLE[data/samples/*.csv + manifest.json]
        REP[reports/rai_report.md + metrics.json + ai_decisions/]
        DB[data/audit.sqlite3]
    end

    S1 --> PRIV --> LOAD --> NORM --> KEYS
    S2 --> LOAD
    S2 --> DETECT
    DETECT --> AI
    DETECT --> RULES
    DETECT --> MERGE
    S1 --> AI
    S3 --> RULES
    S4 --> AUDIT
    S4 --> PRIV
    S5 --> EV
    LOAD --> SRC
    LOAD --> RAW
    LOAD --> SAMPLE
    RULES --> RUL
    DETECT --> RUL
    EV --> INJECT
    EV --> DETECT
    EV --> REP
    S2 --> AI
    S3 --> AI
    AI --> AICACHE
    AI --> PRIV
    AUDIT --> DB
```

## 3. Trách nhiệm từng module

| File | Trách nhiệm | Hàm/đối tượng chính |
| --- | --- | --- |
| `app.py` | 4 bước nghiệp vụ + 2 màn nâng cao (Đánh giá, Tài liệu), giữ session state, gọi lõi, không chứa logic phát hiện | `screen_load`, `screen_mapping`, `screen_results`, `screen_review`, `screen_evaluation`, `screen_docs` |
| `src/ui.py` | Token/CSS theme sáng navy-blue, thanh bước, nhãn tiếng Việt cho vai trò/mức/giai đoạn/nhóm lỗi, callout, bảng khóa–giá trị và so sánh đơn vị A/B | `inject_theme`, `stepper`, `compare_units`, `category_of`, `severity_badge`, `callout`, `raw_row_html`, `kv_html` |
| `src/load.py` | Đọc CSV, giới hạn dung lượng, dò encoding, gợi ý ánh xạ + mã, kiểm tra vai trò thiếu, nạp cặp mẫu UI (`data/samples/`) hoặc raw đầy đủ cho eval, tính SHA | `read_csv_bytes`, `scan_upload`, `suggest_mapping`, `suggest_code_scheme`, `missing_roles`, `schema_issues_for`, `frame_from_mapping`, `load_sample_pair`, `SAMPLES_MANIFEST_PATH` |
| `src/privacy.py` | Quét PII, từ chối dữ liệu cá nhân, xuất CSV an toàn (kể cả `decision_source`) | `scan_dataframe`, `assert_safe`, `safe_export` |
| `src/keys.py` | Chuẩn hóa mã M49/ISO2/ISO3, tên → ISO3, ghi chú định dạng | `normalize_code`, `m49_to_iso3`, `iso3_from_name` |
| `src/normalize.py` | Parse số/năm/chiều, tạo schema chuẩn, đơn vị mặc định | `normalize_frame`, `parse_number`, `parse_year` |
| `src/merge.py` | Khóa ghép, khử trùng, outer join, thống kê mất dòng | `joinable`, `deduplicate`, `outer_join` |
| `src/rules.py` | 10 quy tắc dự phòng, gắn `quality_flag`, giải thích cảnh báo | `detect_all`, `key_alerts`, `period_alerts`, `unit_alerts`, `value_alerts`, `apply_quality_flags`, `explain_alert_rule` |
| `src/ai_detect.py` | AI phát hiện từ dữ liệu thô theo lô địa phương, schema JSON nghiêm ngặt, gọi tối đa 4 lô song song, kiểm tra cảnh báo, lưu quyết định theo seed, fallback toàn lần chạy | `detect_with_ai`, `DecisionStore`, `_build_chunks`, `_build_payload`, `_validate_alerts`, `CHUNK_MAX_WORKERS` |
| `src/audit.py` | Nhật ký SQLite append-only, chặn sửa/xóa | `init_db`, `log_event`, `read_events`, `try_mutation` |
| `src/ai.py` | Gọi AI (OpenAI-compatible), schema JSON, cache atomic có khóa, dự phòng cho mapping/explain | `suggest_mapping`, `explain_alert`, `_call`, `api_config`, `_atomic_write_json` |
| `src/inject.py` | Sinh bản sao lỗi có đáp án cho 12 kiểu lỗi + 3 bẫy | `inject_pair`, `write_injected`, `ERROR_GROUPS` |
| `src/evaluate.py` | Chấm điểm, công bằng, chống chịu, riêng tư, an toàn, giải thích, audit, dùng nhóm lỗi từ config, báo cáo nguồn phát hiện | `run_all`, `run_seed`, `score_seed`, `aggregate`, `render_report`, `_rule_groups` |
| `scripts/fetch_data.py` | Tải UN/WB, chuẩn hóa, ghi snapshot + manifest, `--check` offline | `main`, `fetch_un`, `fetch_world_bank` |
| `scripts/build_samples.py` | Cắt 4 CSV mẫu UI từ snapshot đầy đủ: chọn quốc gia có mặt ở cả A/B, giữ trọn mọi năm, trải nhiều châu lục, trần 50/100 dòng mỗi file, ghi `data/samples/manifest.json` chỉ với trường mô tả mẫu | `build_samples`, `main` |
| `scripts/run_eval.py` | Chạy đánh giá end-to-end trên `data/raw/`, in tóm tắt | `main` |

## 4. Pipeline xử lý một lần kiểm tra

```mermaid
flowchart TD
    A[CSV A] --> B[load.read_csv_bytes]
    B --> C[privacy.scan_dataframe]
    C -->|có PII| X[Từ chối, không parse, không gọi AI]
    C -->|sạch| A1[app._auto_map_loaded: AI hoặc từ đồng nghĩa]
    A1 --> D[load.frame_from_mapping]
    E[CSV B] --> B2[load.read_csv_bytes] --> C2[quét PII] --> D2[frame_from_mapping]
    D --> N[normalize.normalize_frame]
    D2 --> N
    N --> K[keys.normalize_code: M49/ISO2/ISO3 -> ISO3]
    K --> DET[ai_detect.detect_with_ai + raw A/B]
    DET -->|AI hợp lệ| AL[alerts decision_source=ai]
    DET -->|thiếu key / lỗi / cảnh báo sai| FB[rules.detect_all, toàn bộ decision_source=rule_fallback]
    AL --> J[merge.outer_join + deduplicate]
    FB --> J
    J --> F[rules.apply_quality_flags theo severity]
    F --> O[Kết quả: alerts, merged, stats, detector_source]
    O --> UI1[Màn 3: lọc, lý do, hàng gốc]
    O --> UI2[Màn 4: duyệt, xuất CSV]
    O --> A1A[audit.log_event]
```

Thứ tự khi AI chạy: chia lô theo địa phương → gửi tối đa 4 lô song song → kiểm tra toàn bộ cảnh
báo → ghép → gắn cờ. Khi fallback, `rules.detect_all` giữ thứ tự schema → khóa → trùng khóa → kỳ → đơn vị → ghép →
giá trị → gắn cờ.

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
  "rule_version": "1.1.0",
  "decision_source": "ai"
}
```

Cảnh báo fallback có `decision_source: "rule_fallback"`; cảnh báo AI có thêm trong `evidence`:
`ai_reason`, `ai_model`, `ai_prompt_version`, danh sách hàng gốc. Mức độ trong cảnh báo điều khiển
`quality_flag` trên bảng ghép.

### 5.3 Manifest (`data/raw/manifest.json` và `data/samples/manifest.json`)

Mỗi nguồn trong `data/raw/manifest.json` ghi: `source, url, params, fetched_at, file, sha256, rows,
rows_fetched, entities, years, unit, dimension_values / aggregates_removed, unmapped_or_aggregate_codes /
codes_not_in_country_list, rows_without_value`. Đây là bằng chứng "phiên bản hai nguồn" cho đánh giá.

`data/samples/manifest.json` có `sources` cùng khóa nguồn nhưng chỉ giữ trường mô tả mẫu:
`source, url, params, fetched_at, file, sha256, rows, entities, years, unit, pair, side, sample_of,
sample_countries` (trỏ file trong `data/samples/`); không chép thống kê raw như `rows_fetched`,
`dimension_values`, `aggregates_removed`… và mục `pairs` chỉ có `countries` + `max_rows_per_file`
(không lặp `sides`, vì đã có `sources[*].pair/side/file/rows/sha256`). `load.load_sample_pair` mặc
định đọc manifest raw để eval/đánh giá dùng đủ dữ liệu; màn 1 của `app.py` truyền
`SAMPLES_MANIFEST_PATH` để nạp mẫu UI đã cắt.

## 6. Cấu hình

`config/rules.yaml` (v1.1.0):

- `thresholds`: `value_diff_pct_points: 1.0`, `value_diff_relative: 0.05`,
  `scale_factors: [100, 0.01, 1000, 0.001, 1000000]`, `scale_rel_tolerance: 0.05`,
  `percent_min/max: 0/100`, `max_file_mb: 20`, `year_min/max`.
- `severities`: BLOCK/REVIEW/INFO mặc định cho từng mã (fallback); AI được tự chọn mức.
- `descriptions`: mô tả tiếng Việt — cũng là danh mục `rule_id` AI được phép dùng.
- `groups`: nhóm lỗi cho đánh giá (`period`, `unit`, `key`, `duplicate`, `schema`, `format`);
  thêm quy tắc mới chỉ cần khai báo trong config, bộ đánh giá đọc `groups` động.
- `labels_vi`: tên hiển thị trên giao diện.
- `version`: phiên bản quy tắc, gắn vào từng cảnh báo.

`config/sources.yaml`:

- `pairs.pair1`: UN `IT_USE_ii99` ↔ WB `IT.NET.USER.ZS`, cùng `PERCENT` — dùng đo precision/recall.
- `pairs.pair2`: UN `IT_NET_BBND` (mức `ANYS`, `PER_100_POP`) ↔ WB `IT.NET.BBND` (`COUNT`) — demo chặn đơn vị.
- `overall_dimensions` là bộ lọc lấy mức tổng; giá trị thực tế được in và ghi vào manifest.

## 7. Tách bộ phát hiện khỏi đánh giá

- `src/rules.py` và `src/ai_detect.py` chỉ nhận hai DataFrame (và raw đã ánh xạ), `rules`; không
  đọc `data/eval/`, không import `inject`.
- `src/inject.py` tạo bản sao lỗi + `ground_truth` (bảng `error_group, error_type, iso3, year,
  source_file, source_row, old_value, new_value`).
- `src/evaluate.py` là nơi duy nhất ghép cảnh báo với đáp án. Nó gọi `detect_with_ai` với đúng bộ
  phát hiện dùng trên giao diện; quyết định AI lưu theo seed ở `reports/ai_decisions/seed_{seed}.json`
  (hash lô gồm payload, rules, model, prompt version) để lần chạy sau dùng lại không cần gọi API.
  Chỉ các lô đã kiểm tra hợp lệ mới được ghi; file chỉ `complete` khi cả lần chạy thành công; quyết
  định đã lưu vẫn tái lập được khi không có API key. Baseline dùng `baseline.json`. Nếu baseline
  fallback thì mọi seed fallback đồng bộ để cùng nguồn. Trên `data/raw/` pair1, lô ~20 dòng chia
  thành 233 lô/lần chạy; baseline + 3 seed hiệu chỉnh + 5 seed đánh giá cần khoảng 2.097 lời gọi AI
  nếu chạy lạnh toàn bộ (tối đa 4 lô song song). Báo cáo đang commit là kết quả lịch sử (27/28
  lô/lần chạy, `rule_fallback`), không phải số liệu của lần chạy lạnh 2.097 lời gọi.
- Test `test_detector_does_not_import_injection_or_ground_truth` chặn hồi quy cho cả `ai_detect.py`.

Nhờ vậy, cùng một bộ phát hiện vừa chạy trên dữ liệu người dùng, vừa chạy trên dữ liệu tiêm lỗi.

## 8. Riêng tư, an toàn, AI

- **Cổng PII**: `privacy.scan_dataframe` dò email, số điện thoại, số định danh, ngày sinh,
  tên người. Có phát hiện → `PrivacyError` trước khi parse.
- **Xuất CSV**: `privacy.safe_export` chỉ giữ cột cho phép và vô hiệu hóa công thức
  (`=`, `+`, `-`, `@`).
- **Nhật ký**: `data/audit.sqlite3`, trigger chặn `UPDATE`/`DELETE`; sự kiện gồm `load_sample`,
  `load_upload`, `detect`, `review`, `ai_explain`, `evaluation`.
- **AI**:
  - Ánh xạ: gửi header + tối đa 5 dòng mẫu, schema JSON có `code_scheme`; gợi ý cột phải tồn tại.
    File tải lên được tự động gọi ngay sau khi nạp; lỗi/không key thì giữ gợi ý từ đồng nghĩa.
  - Phát hiện: gửi dữ liệu đã ánh xạ theo lô địa phương (tối đa 10 địa phương / ~20 dòng A+B/lô;
    địa phương nhiều hơn 20 dòng nằm trọn trong lô riêng, gồm cả hai nguồn, mọi năm trong khoảng
    so sánh; gửi tối đa 4 lô song song bằng `ThreadPoolExecutor` và tổng hợp theo thứ tự lô)
    + danh mục quy tắc/ngưỡng + bảng mã/tên quốc gia chỉ của các địa phương trong lô. AI chỉ trả các trường phải quyết định (`rule_id`,
    `severity`, `side`, `rows`, `reason`); `iso3`/`year`/`source_file` hệ thống tự dựng.
    Không temperature, `reasoning_effort="low"`, JSON schema strict với mọi property bắt buộc
    và `additionalProperties: false`. Không có checkbox đồng ý gửi AI; giao diện ghi rõ.
  - Giải thích: chỉ gửi cảnh báo + bằng chứng.
  - Thiếu key/lỗi/timeout/429/JSON hỏng/trả lời sai schema hoặc cảnh báo không hợp lệ → fallback
    toàn lần chạy (ánh xạ: từ đồng nghĩa; phát hiện: bộ quy tắc; giải thích: mẫu tiếng Việt). Thiếu
    key ở phát hiện không dùng lại cache phát hiện cũ; quyết định đã lưu của đánh giá vẫn tái lập
    offline.
  - Cache theo hash đầu vào kèm model, thời điểm, phiên bản prompt; ghi atomic qua file tạm +
    `os.replace`, có khóa luồng; chỉ lưu phản hồi AI thành công/đã kiểm tra hợp lệ, fallback do lỗi
    API không được cache và bản cache lỗi/fallback cũ bị xóa khi gặp (áp dụng cho cả ánh xạ, giải
    thích, phát hiện). `src/ai.py._call` gọi dạng stream SSE để nginx không trả 504 khi model free
    suy luận lâu; SDK không tự retry (`max_retries=0`) mà `_call` gọi tối đa 3 lần (1 lần đầu + 2 lần
    thử lại) với backoff chỉ cho lỗi nhất thời (429, 5xx, rớt kết nối, `RemoteProtocolError` khi đứt
    dòng SSE, hoặc JSON cụt khi stream kết thúc không có tín hiệu hoàn tất); lỗi khác (400, sai
    schema) báo ngay.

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
  ai.py                    # AI client + dự phòng + cache
  ai_detect.py             # AI phát hiện trên dữ liệu thô + kiểm tra + lưu quyết định
  inject.py                # tiêm lỗi + ground truth
  evaluate.py              # chấm điểm + báo cáo
config/
  sources.yaml             # cặp dữ liệu, chỉ tiêu, đơn vị
  rules.yaml               # ngưỡng, mức độ, nhãn, version
scripts/
  fetch_data.py            # tải + snapshot + manifest
  build_samples.py         # cắt 4 CSV mẫu UI vào data/samples/
  run_eval.py              # sinh báo cáo trên data/raw/
data/
  raw/                     # 4 CSV đầy đủ + manifest.json (nguồn cho đánh giá)
  samples/                 # 4 CSV mẫu UI đã cắt + manifest.json (nguồn cho màn 1)
  eval/                    # sinh khi chạy, không commit
reports/                   # metrics.json, rai_report.md, mẫu cảnh báo, ai_decisions/
static/                    # web tĩnh sinh từ docs/, phục vụ tại /app/static/
tests/                     # quy tắc, tiêm lỗi, AI/fallback, app, fetch
docs/                      # tài liệu này
```

## 10. Chạy và phụ thuộc

- Python 3.11+ (đã chạy với 3.14.3), thư viện: `pandas`, `streamlit`, `pyyaml`, `pycountry`,
  `requests`, `python-dotenv`, `openai`, `pytest`; `markdown` chỉ dùng để build web tĩnh.
- Lệnh: `streamlit run app.py`, `python scripts/fetch_data.py --check`,
  `python scripts/build_samples.py`, `python scripts/run_eval.py`, `python -m pytest -q`,
  `python scripts/build_docs.py`.
- Không cần mạng để demo: snapshot đã commit; AI không bắt buộc. Màn 6 cần
  `static/index.html` (đã commit) và `.streamlit/config.toml` bật `server.enableStaticServing`.
  Chạy Streamlit từ thư mục gốc để đọc được cấu hình này.

## 11. Điểm mở rộng dự kiến

- Đổi "địa phương" từ quốc gia sang tỉnh/thành: thay bảng mã trong `src/keys.py`, giữ nguyên
  khóa ghép và quy tắc.
- Thêm cặp chỉ tiêu: khai báo trong `config/sources.yaml`, không sửa code phát hiện.
- Thêm quy tắc: thêm hàm fallback trong `src/rules.py`, mô tả + mức + nhãn + nhóm trong
  `rules.yaml`, tăng `version`; AI tự thấy mã mới trong danh mục gửi kèm; bộ đánh giá đọc `groups`
  từ config. Thêm ca dương/âm trong `tests/test_rules.py`.
- Thay SQLite bằng kho log tập trung: chỉ thay `src/audit.py`, giữ nguyên lời gọi.
