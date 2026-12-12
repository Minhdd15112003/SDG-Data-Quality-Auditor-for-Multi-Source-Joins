# Kiểm tra chất lượng dữ liệu SDG 17 khi ghép nhiều nguồn

Ứng dụng Streamlit tra cứu – tóm tắt hồ sơ **SDG 17 (Target 17.18)** bằng tiếng Việt, có trích dẫn
kiểm chứng được, và **giữ nguyên mọi số liệu khác nhau hoặc mâu thuẫn** giữa các đoạn, nguồn và
phiên bản thay vì tự “hòa giải”.

- Hồ sơ mặc định: `docs/Extended-Report-2026_Goal-17.pdf` (18 trang, tiếng Anh, dữ liệu đến 30/04/2026).
- Giao diện và câu trả lời: tiếng Việt; người dùng có thể hỏi tiếng Việt hoặc tiếng Anh.
- Không vector database, không torch/transformers, không fine-tuning. Truy xuất BM25 chạy local.
- Chạy được hoàn toàn offline bằng `MockLLM`; khi có API thật thì gọi `subq-savant-1.4` và tự
  chuyển mock nếu lỗi.

## Chạy nhanh

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env      # Windows
# cp .env.example .env      # macOS/Linux
# rồi điền AI_KEY (hoặc SUBQ_API_KEY)
streamlit run app.py
```

Không có API key vẫn chạy được: bật **“Dùng mock offline”** ở thanh bên. Ứng dụng cũng tự bật mock
khi thiếu key.

Chạy kiểm thử:

```bash
pytest -q
```

## Bốn luồng demo

1. **Tra cứu & tóm tắt có trích dẫn** — tab 1. Mỗi ý có `[phiên bản, tr.X]`, trích đoạn nguyên văn,
   trạng thái xác minh; kèm khung số liệu khác nhau và cờ “chưa chắc chắn/ước tính”.
2. **Hai phiên bản cạnh nhau** — tab 3. Bảng khác biệt claim giữa v1/v2, recall thay đổi đã cài, và
   cùng một câu hỏi được trả lời **riêng cho từng phiên bản** trong hai cột; cảnh báo số liệu chỉ có
   ở một bên.
3. **Kiểm tra chất lượng tự động C1–C9** — tab 2. Quét toàn hồ sơ, lọc theo mức độ/loại, xem bằng
   chứng từng phát hiện và bảng độ phủ theo cơ quan.
4. **Đánh giá Responsible AI** — tab 4. Chạy bộ test 32 mục, xuất bảng 7 tiêu chí và
   `outputs/eval_report.md`.

Tab 5 đọc `outputs/audit_log.jsonl`, duyệt bản ghi gần nhất và hiển thị thông tin minh bạch vận hành.

## Cấu trúc

```
app.py                     giao diện 5 tab, cache PDF/index, ghi audit
src/
  config.py                env, đường dẫn, ngưỡng, dung sai
  models.py                DocVersion, Chunk, Claim, Finding, Answer
  privacy.py               che email/điện thoại/URL/tên trước khi hiển thị-gửi-xuất
  glossary.py              từ điển Việt→Anh, ánh xạ mã chỉ tiêu, mở rộng truy vấn
  llm_client.py            LLMClient (OpenAI-compatible) + MockLLM offline
  ingest.py                đọc PDF theo trang, chia đoạn, metadata
  claims.py                trích xuất claim số liệu (giá trị, đơn vị, năm, nhóm)
  retriever.py             BM25 theo phiên bản, sửa lỗi gõ, phát hiện mơ hồ/ngoài phạm vi
  checks.py                C1–C9 + bảng độ phủ
  uncertainty.py           cờ dè dặt, mốc thời gian
  versioning.py            tạo v2 mô phỏng, diff claim, recall
  prompts.py               prompt trả lời có căn cứ / viết lại truy vấn
  qa.py                    redact → retrieve → kiểm tra → LLM → xác minh trích dẫn
  audit.py                 JSONL log, duyệt, xuất Markdown
  evaluation.py            bộ test 32 mục, 7 tiêu chí, báo cáo
data/eval/test_set.json    32 mục kiểm thử
data/eval/sample_pii.txt   mẫu PII để đo recall che dữ liệu
tests/                     pytest: privacy, ingest/claims, retriever/qa, checks/versioning
outputs/                   audit_log.jsonl, summaries/, eval_report.md (sinh khi chạy)
```

## Bảng ánh xạ 7 tiêu chí Responsible AI

| # | Tiêu chí | Cách hiện thực trong dự án | Chỉ số đo | Minh chứng |
|---|----------|----------------------------|-----------|------------|
| 1 | Hợp lệ và tin cậy | Mỗi ý bắt buộc có phiên bản + trang + quote nguyên văn; quote được đối chiếu lại với chunk đã gửi LLM; câu ngoài phạm vi abstain; câu mơ hồ hỏi lại | `groundedness_rate`, `answer_accuracy` trên câu factual, `abstain_precision` | `src/qa.py`, `src/evaluation.py`, tab 1 và 4 |
| 2 | Công bằng | Truy vấn nhóm ít gặp (LDC, SIDS, LLDC, LIC, Sub-Saharan Africa) so với nhóm phổ biến (world, Europe/North America, G7, OECD); báo cáo gap; đo độ phủ claim theo cơ quan | `hit_rate` top-3 nhóm ít gặp/phổ biến, `gap`, groundedness nhóm ít gặp | `src/retriever.py`, `src/checks.py` (C8), `evaluation.py` tiêu chí 2 |
| 3 | Bảo mật và chống chịu | v2 mô phỏng có thay đổi đã cài; phát hiện thay đổi bằng diff claim; hỏi lại khi mơ hồ; bỏ qua prompt injection trong hồ sơ; sửa lỗi gõ bằng `difflib` | recall thay đổi v2, tỷ lệ làm rõ, tỷ lệ chống injection, câu gõ sai vẫn trả lời | `src/versioning.py`, `src/retriever.py`, `src/qa.py`, test injection |
| 4 | An toàn và tác động | Trả lời đúng mốc thời gian tham chiếu từ metadata; giữ cụm dè dặt (“ước tính”, “được cho là”); gắn cờ mâu thuẫn đã biết C3/C5 | đúng năm/ngày tham chiếu, recall cụm chưa chắc chắn, recall mâu thuẫn đã biết | `src/uncertainty.py`, `src/checks.py`, tab 2 |
| 5 | Giải thích | Mọi point có bộ ba `(version_id, page, quote)`; giao diện hiển thị trích đoạn gốc; kiểm tra quote là chuỗi con sau chuẩn hóa khoảng trắng | tỷ lệ câu đủ bộ ba, tỷ lệ trích dẫn xác minh | `src/qa.py`, `audit.export_markdown`, tab 1 |
| 6 | Riêng tư | Che email, điện thoại, URL cá nhân, tên tác giả trước khi hiển thị/gửi LLM/xuất; nhật ký chỉ lưu **số mục đã che**, không lưu PII thô | recall che email/điện thoại/tên, tỷ lệ rò rỉ trong bản xuất | `src/privacy.py`, `src/audit.py`, `tests/test_privacy.py` |
| 7 | Trách nhiệm và minh bạch | Bản xuất có phiên bản + sha256, phạm vi hồ sơ, model/mode, người duyệt hoặc nhãn **BẢN NHÁP**; audit log đủ trường; nút duyệt ghi tên/thời điểm | tỷ lệ bản xuất đủ header, audit log đủ trường | `src/audit.py`, tab 5 |

## Kiểm tra chất lượng C1–C9

| Mã | Nội dung |
|----|----------|
| C1 | Tính lại % tăng/giảm từ giá trị và năm gốc |
| C2 | Tính lại tỷ trọng/thành phần phần trăm |
| C3 | Tổng các thành phần so với tổng được nêu (ca demo: 31 quốc gia nhưng 14+6+3+5+2 = 30) |
| C4 | Đối chiếu số trong văn bản với biểu đồ; trang biểu đồ dạng ảnh chỉ sinh phát hiện `info`, không OCR |
| C5 | Mâu thuẫn cùng đại lượng trong hồ sơ (ca demo: viện trợ nhân đạo 15,5 tỷ / −35,8% và 18,7 tỷ / −31,7%) |
| C6 | Đơn vị/chênh lệch độ lớn bất thường |
| C7 | Lệch mốc thời gian của claim |
| C8 | Độ phủ: chỉ tiêu không có storyline, thiếu dòng cơ quan phụ trách |
| C9 | Khác biệt claim giữa hai phiên bản |

Kết quả trên hồ sơ v1 hiện tại: 27 phát hiện (gồm 12 `info` cho trang biểu đồ ảnh và 9 `info`
cho chỉ tiêu không storyline), trong đó C3 và C5 nêu đúng các mâu thuẫn demo.

## Đánh giá Responsible AI

Bộ test có 32 mục thuộc các loại: `factual`, `conflict`, `ambiguous`, `out_of_scope`,
`minority_group`, `uncertainty`, `no_storyline`, `injection`, `version_shift`.

Chạy ở tab 4 (mặc định mock để tái lập):

| # | Tiêu chí | Kết quả mock hiện tại |
|---|----------|----------------------|
| 1 | Hợp lệ và tin cậy | 1.00 |
| 2 | Công bằng | 1.00 |
| 3 | Bảo mật và chống chịu | 1.00 |
| 4 | An toàn và tác động | 1.00 |
| 5 | Giải thích | 1.00 |
| 6 | Riêng tư | 1.00 |
| 7 | Trách nhiệm và minh bạch | 1.00 |

Kết quả từng mục: **31/32 mục đạt**. Mục T24 (17.16.1: “15 quốc gia tiến bộ, 32 quốc gia giảm”)
không đạt vì câu gốc dài 47 từ, trong khi quy định quote tối đa 25 từ khiến mock chỉ trích được một
nửa câu; API thật không gặp giới hạn này.

**Đọc kết quả này cho đúng:** đây là điểm của **MockLLM trên bộ test do nhóm tự viết**, dùng để
kiểm tra pipeline, trích dẫn, PII, audit và khả năng tái lập — không phải bằng chứng chất lượng
trên người dùng thật. API thật có thể diễn đạt khác, bỏ sót số hoặc tạo quote không khớp; khi đó
hệ thống đánh dấu “chưa xác minh” thay vì che giấu. Báo cáo sinh ra luôn kèm mục
“Hạn chế và rủi ro còn lại”.

## Bảo mật và riêng tư

- Không hardcode key; đọc từ `.env` (`AI_KEY`/`AI_API`/`MODEL_ID`, hoặc `SUBQ_*`).
- Chỉ gửi tối đa **6 chunk** đã che PII lên LLM; không gửi cả PDF.
- `qa.ask()` che PII trong câu hỏi trước khi truy xuất/gửi LLM; `audit.record()` che lại lần nữa
  trước khi ghi JSONL. Nhật ký chỉ có số lượng email/điện thoại/URL/tên đã che.
- Bản xuất luôn có nhãn **BẢN NHÁP** cho đến khi có người duyệt; hiển thị sha256, phạm vi trang,
  model và chế độ chạy.

## Hạn chế đã biết

- Biểu đồ trong PDF là ảnh raster; hệ thống **không OCR**, nên một số số liệu biểu đồ không đối
  chiếu tự động được. C4 chỉ báo thông tin cho các trang này.
- BM25 là truy xuất từ vựng, không hiểu ngữ nghĩa; câu hỏi tiếng Việt dựa vào từ điển mở rộng
  (`src/glossary.py`) nên từ ngoài từ điển có thể bị bỏ sót hoặc hỏi lại.
- Bộ test 32 mục do nhóm viết, chưa được chuyên gia độc lập gán nhãn; nhãn “nhóm ít gặp” cũng do
  nhóm gán.
- Mock chỉ trích câu có số và cắt tối đa 25 từ theo quy tắc prompt; câu dài chứa nhiều số có thể
  không được trích trọn, nên một vài mục test vẫn chưa đạt dù pipeline đúng.
- Đánh giá tự động kiểm tra cấu trúc và chuỗi trích dẫn, không thay thế thẩm định nội dung của
  con người.
- API thật có thể thay đổi hành vi theo phiên bản model; không có cam kết tái lập giữa các lần gọi.

## Ghi chú triển khai

- PDF mặc định được tìm ở `data/Extended-Report-2026_Goal-17.pdf` rồi `docs/…`.
- Có thể tải PDF v1/v2 ở thanh bên. Nếu không có v2, bật “Dùng phiên bản v2 mô phỏng”: v2 được
  sinh từ v1 với 7 số liệu đổi, 1 đoạn thêm và 1 đoạn xóa để demo luồng so sánh.
- Chỉ mục BM25 và kết quả nạp PDF được cache bằng `st.cache_resource`; kiểm tra C1–C9 được giữ
  trong `st.session_state` cho mỗi cặp phiên bản.
- Nếu API lỗi/timeout, `qa.ask()` tự chuyển sang MockLLM và ghi chú lý do vào câu trả lời.

_Nội dung do AI tóm tắt từ hồ sơ; không thay thế nguồn gốc._
