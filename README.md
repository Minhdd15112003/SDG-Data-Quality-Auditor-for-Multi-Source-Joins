# Kiểm tra chất lượng dữ liệu SDG khi ghép nhiều nguồn (SDG 17)

Nguyên mẫu phát hiện lỗi khi ghép hai bảng chỉ số công khai của SDG 17. **AI là bộ quyết định
phát hiện**: nhận dữ liệu đã ánh xạ (giữ nguyên giá trị gốc), tự chọn `rule_id` trong danh mục
`config/rules.yaml` và mức độ `BLOCK/REVIEW/INFO`. Hệ thống kiểm tra lại schema, mã quy tắc, mức
độ và tham chiếu hàng gốc rồi dựng các trường kỹ thuật (`alert_id`, `source_file`, `source_row`,
`raw_rows`, `rule_version`, `evidence`). Nếu thiếu key, API lỗi/timeout/429/JSON hỏng hoặc AI trả
về cảnh báo không hợp lệ thì **cả lần chạy** chuyển sang bộ quy tắc dự phòng, không trộn hai nguồn.
AI cũng tự ánh xạ cột ở lần nạp đầu; người dùng vẫn kiểm tra/sửa ánh xạ và xác nhận trước khi chạy.
AI không sửa dữ liệu và không duyệt thay người.

## Nguồn dữ liệu

| Cặp | Bảng A (UN SDG) | Bảng B (World Bank) | Đơn vị | Mục đích |
| --- | --- | --- | --- | --- |
| 1 | `IT_USE_ii99` (17.8.1) | `IT.NET.USER.ZS` | `%` | Đo precision/recall |
| 2 | `IT_NET_BBND` (17.6.1), mức `ANYS` | `IT.NET.BBND` | `PER_100_POP` vs `COUNT` | Demo chặn so sánh do khác đơn vị |

- UN: `https://unstats.un.org/sdgapi/v1/sdg/Series/Data?seriesCode=<series>&pageSize=1000&page=1`, lặp đến hết trang.
- World Bank: `https://api.worldbank.org/v2/country/all/indicator/<indicator>?format=json&date=2015:2025&per_page=20000&source=2`.
- **Lưu ý API World Bank**: thiếu `source=2` thì endpoint dữ liệu trả 502/503 cho `IT.NET.BBND`. Script đã gửi tham số này.
- M49 được đệm đủ 3 chữ số (`004`) trước khi đổi sang ISO3 bằng `pycountry`. Mã không ánh xạ (chủ yếu là tổng hợp khu vực/thế giới) bị loại khỏi phép ghép và ghi vào manifest.
- Phía World Bank, các mục có `region.value = "Aggregates"` và dòng không có ISO3 bị loại.
- Dòng World Bank có `value = null` vẫn giữ trong CSV raw và được coi là thiếu khi kiểm tra kỳ.
- `data/raw/` là snapshot đầy đủ (5.080 / 2.387 / 4.424 / 2.387 hàng) dùng cho đánh giá
  Responsible AI. `data/samples/` là bản cắt mẫu cho giao diện màn 1 do `scripts/build_samples.py`
  sinh ra: giữ trọn mọi năm của các quốc gia có mặt ở cả hai nguồn, trải nhiều châu lục, pair1
  (BLR/TLS/SDN/CUW) 50/44 dòng, pair2 (NGA/ARG/IND/UKR/PLW) 100/55 dòng, kèm
  `data/samples/manifest.json` riêng.

### Hai nguồn không độc lập

Cả UN SDG và World Bank đều lấy số liệu Internet/băng rộng từ **ITU**. Hai bảng khớp nhau
**không chứng minh** dữ liệu đúng; đó chỉ là dấu hiệu hai bản trích xuất đồng bộ.

### Đối chiếu sơ bộ

SDG Extended Report 2026 (Goal 17) nêu năm 2025 khoảng **74%** dân số toàn cầu dùng Internet và
**20 thuê bao băng rộng cố định trên 100 dân**. API có thể đã cập nhật; nguyên mẫu không ép số liệu cho khớp.

## Cài đặt

Yêu cầu Python 3.11+.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Sao chép `.env.example` thành `.env` và điền khóa AI. Không commit `.env`.

Các biến môi trường:

| Biến | Ý nghĩa |
| --- | --- |
| `AI_KEY` | Khóa API AI, để trống thì dùng phương án dự phòng |
| `AI_API` | Địa chỉ API tương thích OpenAI (ví dụ `https://api.example.com/v1`) |
| `MODEL_ID` | Tên model AI |

Thiếu key hoặc API lỗi (timeout, 429, JSON hỏng) thì ứng dụng vẫn chạy: ánh xạ dùng danh sách
từ đồng nghĩa, phát hiện dùng toàn bộ bộ quy tắc dự phòng (không dùng lại cache phát hiện khi thiếu
key; riêng quyết định AI đã lưu của bộ đánh giá vẫn tái lập được offline), giải thích dùng mẫu
tiếng Việt; nguồn quyết định (`ai` hay `rule_fallback`) luôn được ghi rõ trên giao diện, trong cảnh
báo và báo cáo. Không có API key nào được viết trong code hay commit lên repo.

CSV không bắt buộc cột cố định: header lạ vẫn nạp được; nếu thiếu vai trò cột thì hệ thống vẫn
chạy và sinh cảnh báo mức bảng/cột `SCHEMA_COLUMN` (`iso3=None, year=None`). Giả định CSV luôn có
hàng tiêu đề.

## Chạy

```powershell
# Chạy giao diện
streamlit run app.py

# Tải lại dữ liệu và ghi manifest (bỏ qua nguồn đã có snapshot)
python scripts/fetch_data.py

# Chỉ kiểm tra snapshot + SHA-256, không cần mạng
python scripts/fetch_data.py --check

# Sinh lại 4 CSV mẫu UI trong data/samples/ từ data/raw/
python scripts/build_samples.py

# Sinh lại báo cáo Responsible AI trên data/raw/
python scripts/run_eval.py

# Chạy test
python -m pytest -q
```

Snapshot trong `data/raw/` được commit kèm repo để demo không cần mạng. `data/raw/manifest.json`
ghi URL, tham số, thời điểm tải, SHA-256, số hàng, giá trị thực tế của các chiều phân tổ, mã
không ánh xạ và tổng hợp đã loại. `data/samples/manifest.json` ghi quốc gia, trần dòng và SHA-256
của 4 CSV mẫu UI (`data/samples/`).

## Tài liệu chi tiết

- [`docs/01-chuc-nang-va-demo.md`](docs/01-chuc-nang-va-demo.md) — từng chức năng, phần demo
  tương ứng, kịch bản demo 3 phút.
- [`docs/02-kien-truc.md`](docs/02-kien-truc.md) — kiến trúc module, pipeline, hợp đồng dữ liệu.
- [`docs/03-user-flow.md`](docs/03-user-flow.md) — luồng 5 màn nghiệp vụ và màn tài liệu,
  nhánh lỗi, trạng thái phiên.
- [`docs/04-responsible-ai.md`](docs/04-responsible-ai.md) — cách đo 7 tiêu chí Responsible AI,
  công thức, số liệu thật, cách tái lập và hạn chế.
- [`docs/05-huong-dan-test.md`](docs/05-huong-dan-test.md) — dữ liệu đầu vào hợp lệ, bộ CSV
  mẫu gây từng lỗi, tổng hợp loại lỗi bắt được, checklist test trên bản deploy.

Bản web tĩnh của các tài liệu: mở `static/index.html`, hoặc sinh lại bằng
`python scripts/build_docs.py` (sơ đồ Mermaid cần Internet để tải thư viện). Bản này cũng
được nhúng trong Streamlit ở màn **6. Tài liệu** qua `st.iframe`.

## Giao diện 6 màn hình

Sidebar chia **Quy trình** (4 bước nghiệp vụ, có thanh tiến trình ở đầu màn) và **Nâng cao**
(Đánh giá, Tài liệu). Mỗi bước có nút Tiếp/Quay lại; giao diện dùng theme sáng navy/blue, thẻ nguồn,
nhãn mức độ và callout đơn vị.

1. **Nạp dữ liệu** — chọn thẻ **Demo chính · Hai nguồn khác đơn vị** (`pair2`) hoặc **Demo bổ sung ·
   Hai nguồn cùng đơn vị** (`pair1`), hoặc tải hai CSV; hiện số hàng, SHA-256, kết quả quét riêng tư
   theo từng nguồn. File có email/số điện thoại/tên người bị từ chối trước khi xử lý. Ngay sau khi
   nạp, hệ thống tự gợi ý ánh xạ cột (file tải lên gọi AI với header + tối đa 5 dòng mẫu; lỗi AI giữ
   mặc định để sửa tay).
2. **Ánh xạ & đơn vị** — mỗi nguồn một thẻ, 7 vai trò cột có nhãn tiếng Việt rõ ràng, kiểu mã, đơn vị
   khai báo; hộp so sánh đơn vị A/B báo ngay nếu khác đơn vị. Kiểm tra trên toàn bộ năm có trong file.
   Không có checkbox đồng ý gửi AI: ứng dụng ghi rõ dữ liệu đã ánh xạ sẽ được gửi tới AI khi chạy;
   người dùng vẫn phải tích xác nhận ánh xạ trước khi bấm chạy. Khi chạy, thanh tiến trình hiện
   `Đã xử lý X/Y lô · Z/W dòng` (tối đa ~20 dòng A+B mỗi lô AI; địa phương nhiều hơn 20 dòng nằm trọn
   trong lô riêng; gửi song song tối đa 4 lô theo `CHUNK_MAX_WORKERS`); fallback giữ rõ trạng thái nguồn.
3. **Kết quả** — hiện rõ nguồn phát hiện (AI kèm model/prompt/số lô, hoặc quy tắc dự phòng kèm lý do);
   thẻ tổng quan, banner chặn so sánh khi khác đơn vị (`PER_100_POP` vs `COUNT`), nút lọc theo nhóm
   **Thiếu kỳ / Đơn vị & giá trị / Sai khóa / Cấu trúc bảng** kèm số lượng, bộ lọc nâng cao trong
   expander. Bố cục hai cột: danh sách cảnh báo chọn được và thẻ chi tiết có "Vì sao?", "Nên làm gì?",
   **hàng gốc hai nguồn** dạng thẻ A/B, số liệu đối chiếu, nút **Duyệt cảnh báo này →**, nút AI viết
   lại giải thích và expander bằng chứng kỹ thuật. Bảng xếp hạng loại `BLOCK`/`MISSING` nằm trong
   expander cuối trang.
4. **Duyệt cảnh báo** — tiến độ duyệt, tên người duyệt, danh sách Chưa duyệt / Đã duyệt / Tất cả,
   cảnh báo được chọn sẵn từ bước 3, tóm tắt lý do + hàng gốc; quyết định Xác nhận lỗi / Bỏ qua (bắt
   buộc lý do) / Cần kiểm tra thêm; xuất danh sách duyệt và bảng ghép có `quality_flag`.
5. **Đánh giá** — chạy bộ tiêm lỗi seed 101–105, hiện precision/recall, công bằng, chống chịu,
   riêng tư, an toàn, nhật ký.
6. **Tài liệu** — nhúng bản web tĩnh của 4 tài liệu và đề bài bằng `st.iframe`, cao gần trọn
   màn hình; nút sidebar "Mở tài liệu toàn màn hình" mở `static/index.html` trong tab mới.

**Kịch bản demo 3 phút:** bấm **Nạp demo khác đơn vị** → **Tiếp: Kiểm tra ánh xạ** → thấy callout
`A = PER_100_POP, B = COUNT` → xác nhận và chạy → **Xem kết quả** (banner chặn so sánh và cảnh báo
`UNIT_DECLARED_MISMATCH` mở sẵn, kèm hàng gốc hai nguồn) → **Duyệt cảnh báo này** → ghi quyết định
của người duyệt → tải CSV và mở nhật ký.

## Quy tắc và ngưỡng

Mọi ngưỡng, mức độ và mô tả nằm trong `config/rules.yaml` kèm `version`; đổi ngưỡng phải tăng version.
Giao diện hiển thị tên tiếng Việt lấy từ `labels_vi`; mã quy tắc (`KEY_UNMAPPED`, `VALUE_DIFF`, …) vẫn
giữ trong cảnh báo, nhật ký và báo cáo để truy vết.

| Mã | Nội dung | Mức mặc định |
| --- | --- | --- |
| `SCHEMA_COLUMN` | Thiếu cột cốt lõi, cột đổi tên chưa xác nhận ánh xạ hoặc cột/AI báo thiếu | BLOCK |
| `KEY_UNMAPPED` | Mã địa phương không ánh xạ được sang ISO3 | BLOCK |
| `KEY_NAME_MISMATCH` | Mã và tên địa phương chỉ hai nước khác nhau | REVIEW |
| `KEY_FORMAT` | Mã sai định dạng nhưng chuẩn hóa được (khoảng trắng, hoa thường, mất số 0 đầu) | INFO |
| `KEY_DUPLICATE` | Nhiều dòng cho cùng khóa ghép trong một nguồn | BLOCK |
| `PERIOD_MISSING_ONE` | Năm có ở một nguồn nhưng không có ở nguồn kia | REVIEW |
| `PERIOD_GAP_BOTH` | Cả hai nguồn đều thiếu năm nằm giữa các năm đã có | REVIEW |
| `UNIT_DECLARED_MISMATCH` | Đơn vị khai báo hai nguồn khác nhau hoặc chưa chọn | BLOCK |
| `UNIT_SCALE_SUSPECT` | Tỷ số lệch đúng bậc 10/100/1000 hoặc % ngoài 0–100 | BLOCK |
| `VALUE_DIFF` | Chênh lệch vượt ngưỡng và không theo mẫu đổi đơn vị | REVIEW |

Mỗi cảnh báo có `alert_id, rule_id, severity, iso3, year, source_file, source_row, raw_rows,
evidence, rule_version, decision_source`. Cảnh báo mức bảng/cột có `iso3=None, year=None`.
Khi trùng khóa, dòng đầu được giữ để ghép (không nhân dòng), toàn bộ hàng gốc nằm trong
`raw_rows`/`evidence`. Với cảnh báo AI, `evidence` chứa `ai_reason`, model, phiên bản prompt và
các hàng gốc; mức độ do AI chọn điều khiển `quality_flag`, việc chặn so sánh và loại khỏi xếp hạng.

## Kết quả đánh giá thật

Sinh bởi `python scripts/run_eval.py`, xem đầy đủ tại `reports/rai_report.md` và `reports/metrics.json`.
Seed hiệu chỉnh 1–3; seed đánh giá 101–105. **Báo cáo đang commit là kết quả lịch sử của lần chạy
trước khi đổi sang lô ~20 dòng** (model `qwen4-35b-a3b-free`, prompt `2.0`; baseline 27 lô, các seed
khác 28 lô) và **nguồn phát hiện hiện tại trong báo cáo là `rule_fallback`** cho baseline và toàn bộ
seed, do lần chạy đó dịch vụ AI trả lỗi máy chủ `Lỗi AI (InternalServerError)` nên hệ thống fallback
đồng bộ, không trộn cảnh báo AI. Với chunking ~20 dòng hiện tại trên `data/raw/` đầy đủ, pair1 có
**233 lô/lần chạy** (234 địa phương; 5.080 dòng A + 2.387 dòng B), nên một lần chạy lại lạnh đầy đủ
(baseline + 3 seed hiệu chỉnh + 5 seed đánh giá) cần khoảng **2.097 lời gọi AI** — chỉ nên chạy lại
khi thực sự cần và cân nhắc giới hạn rate limit; tối đa 4 lô được gửi song song
(`CHUNK_MAX_WORKERS=4`). Bảng nguồn theo từng seed nằm ở mục 1 của báo cáo. Khi API xử lý được lô,
chạy lại sẽ ghi quyết định AI vào `reports/ai_decisions/` và báo cáo tự cập nhật nguồn `ai`; các test
mock kiểm chứng nhánh AI (`rule_id`/mức độ/`quality_flag`, fallback, tái lập từ quyết định đã lưu).

| Nhóm | TP | FP | FN | Precision | Recall |
| --- | --- | --- | --- | --- | --- |
| period | 60 | 59 | 0 | 0.504 | 1.000 |
| unit | 149 | 4 | 1 | 0.974 | 0.993 |
| key | 60 | 0 | 0 | 1.000 | 1.000 |
| duplicate | 120 | 0 | 0 | 1.000 | 1.000 |
| schema | 5 | 0 | 0 | 1.000 | 1.000 |
| format | 30 | 0 | 0 | 1.000 | 1.000 |

- Công bằng (nhóm đầy đủ dữ liệu cao nhất/thấp nhất): precision 0.869/0.875, recall 0.993/1.000,
  FPR 0.002/0.003; số khóa 9.690/7.919.
- An toàn: gắn cờ đủ **223/223** địa phương thiếu số liệu (100%).
- Giải thích: **6304/6304** cảnh báo mức dòng truy được về `source_file` + `source_row`.
- 3.104 cảnh báo có sẵn trên dữ liệu sạch được báo cáo riêng, không tính TP/FP
  (`reports/preexisting_alerts_sample.csv` là mẫu 10 cảnh báo); phần lớn là khoảng trống năm mà cả hai nguồn đều thiếu.
- **Đọc precision của period:** khi mã bị sửa thành mã không ánh xạ được, quy tắc `PERIOD` cũng báo
  thiếu năm ở khóa gốc; cảnh báo dây chuyền này bị tính FP cho period theo cách chấm một-nhóm.
  Đây là lý do precision period thấp hơn hẳn, không phải dương tính giả trên dữ liệu sạch.
- Bộ tiêm lỗi chỉ tiêm vào khóa nằm trong khoảng năm đánh giá và có giá trị ở cả hai nguồn, để
  recall đo đúng các ô có thể so sánh được.

## Riêng tư, an toàn và nhật ký

- File tải lên bị quét email, số điện thoại, số định danh, ngày sinh, tên người trước khi phân tích;
  phát hiện là từ chối, không gọi AI, không gửi dữ liệu ra ngoài.
- Khi ánh xạ: chỉ gửi tên cột và tối đa 5 dòng mẫu tới AI; cột gợi ý phải tồn tại trong file.
  Khi phát hiện: dữ liệu đã ánh xạ (giữ nguyên giá trị gốc, theo lô địa phương tối đa ~20 dòng
  A+B/lô; địa phương nhiều hơn 20 dòng nằm trọn trong lô riêng) được gửi tới AI;
  không có bước xác nhận gửi AI riêng, nhưng người dùng phải xác nhận ánh xạ trước khi chạy.
  Khi giải thích: chỉ gửi cảnh báo và bằng chứng.
- AI không sửa/xóa dữ liệu và không duyệt thay người; AI chỉ trả `rule_id`, mức độ, `side`,
  `rows`, `reason` — `iso3`, `year`, `source_file` do hệ thống tự dựng từ hàng tham chiếu nên AI
  không thể bịa; sai một cảnh báo là cả lần chạy dùng quy tắc dự phòng.
- CSV xuất chỉ chứa cột cho phép và vô hiệu hóa công thức độc hại (`=`, `+`, `-`, `@`).
- Nhật ký SQLite `data/audit.sqlite3` chỉ ghi thêm; trigger chặn `UPDATE`/`DELETE`.
- Cache AI lưu atomic, có khóa, theo hash đầu vào kèm model, thời điểm và phiên bản prompt
  (`src/ai.py`); chỉ lưu phản hồi thành công đã kiểm tra hợp lệ, fallback do lỗi API không bị cache
  và bản cache lỗi/fallback cũ bị xóa khi gặp. `_call` dùng stream SSE để gateway không cắt 504 khi
  model free suy luận lâu, gọi tối đa 3 lần (1 lần đầu + 2 lần thử lại) với backoff cho lỗi nhất
  thời (429/5xx/rớt kết nối giữa dòng SSE — `RemoteProtocolError` — hoặc JSON cụt khi stream không
  có tín hiệu kết thúc).
- Quyết định AI khi đánh giá được lưu atomic theo hash lô tại `reports/ai_decisions/` (chỉ lưu lô đã
  kiểm tra hợp lệ; `complete: true` khi cả lần chạy thành công) để chạy lại cho cùng cảnh báo và
  chỉ số; báo cáo ghi rõ nguồn phát hiện của từng lần chạy, không bịa chỉ số.

## Cấu trúc

```text
app.py                 # 5 màn hình nghiệp vụ + 1 màn tài liệu tĩnh
src/
  keys.py              # M49/ISO2/ISO3 → ISO3, tên → ISO3
  load.py              # đọc CSV, ánh xạ cột, nạp cặp mẫu
  normalize.py         # schema chuẩn, parse số/năm/chiều
  rules.py             # 10 quy tắc + gắn quality_flag
  merge.py             # outer join, chống nhân dòng
  privacy.py           # quét PII, xuất CSV an toàn
  audit.py             # nhật ký SQLite append-only
  ai.py                # AI client + dự phòng + cache
  ai_detect.py         # AI phát hiện trên dữ liệu thô, kiểm tra, lưu quyết định, fallback
  inject.py            # tiêm lỗi + ground truth
  evaluate.py          # chấm điểm, công bằng, báo cáo
config/
  sources.yaml         # nguồn, chỉ tiêu, đơn vị, mức tổng
  rules.yaml           # ngưỡng + mức độ + version
scripts/
  fetch_data.py        # tải và tạo snapshot
  build_samples.py     # cắt 4 CSV mẫu UI vào data/samples/
  run_eval.py          # sinh báo cáo Responsible AI trên data/raw/
  build_docs.py        # sinh web tĩnh trong static/
data/
  raw/                 # snapshot đầy đủ + manifest (đánh giá)
  samples/             # 4 CSV mẫu UI + manifest (màn 1)
  eval/                # sinh khi chạy, không commit
reports/               # rai_report.md, metrics.json, mẫu cảnh báo, ai_decisions/
tests/                 # quy tắc, tiêm lỗi, AI/fallback, app, fetch
docs/                  # chức năng + demo, kiến trúc, user flow, Responsible AI
```

## Hạn chế

- UN trả về 2000–2025, World Bank chỉ tải 2015–2025; khoảng so sánh do người dùng chọn.
- Hai nguồn Internet/băng rộng cùng do ITU cung cấp nên không độc lập.
- Bộ tiêm lỗi chỉ dựa trên cặp 1 và các kiểu lỗi tổng hợp; chưa bao phủ lỗi ngữ nghĩa của chỉ tiêu.
- `reports/metrics.json`/`reports/rai_report.md` đang commit là kết quả lịch sử (27/28 lô/lần chạy,
  `rule_fallback`); chunking ~20 dòng hiện tại tạo 233 lô/lần chạy trên `data/raw/` pair1, tức
  khoảng 2.097 lời gọi nếu chạy lại lạnh toàn bộ baseline + 8 seed.
- AI có thể bỏ sót/báo nhầm; lỗi API hoặc cảnh báo không hợp lệ khiến cả lần chạy dùng quy tắc dự
  phòng. Nếu model/key hiện tại không xử lý được, báo cáo ghi rõ `rule_fallback` và lý do.
- Nhóm công bằng chia theo độ đầy đủ dữ liệu, không theo thu nhập hay vùng địa lý.
- Một số cảnh báo có sẵn (ví dụ mã WB không phải ISO3) vẫn tồn tại trong dữ liệu nguồn.
- Chưa có dữ liệu cấp tỉnh/thành; bảng mã địa phương tách riêng để thay thế sau.
- Chưa đánh giá được tính đúng của số liệu gốc, chỉ đánh giá lỗi khi ghép.
