# Kiểm tra chất lượng dữ liệu SDG khi ghép nhiều nguồn

Nguyên mẫu phát hiện lỗi khi ghép hai bảng chỉ số SDG 17.8.1 (*tỷ lệ người dùng
Internet*), phân loại lỗi, và giải thích từng cảnh báo bằng nguồn + quy tắc + hàng gốc.

Điểm cốt lõi:

- **Rules quyết định phát hiện.** Toàn bộ kiểm tra số học (khoảng giá trị, đơn vị,
  xu hướng, lệch chéo nguồn) do code làm.
- **AI là advisory.** AI chỉ nhận định lại ứng viên, phân loại lại khi ngữ nghĩa mơ hồ,
  và giải thích có dẫn chứng. AI **không** viết câu thông báo hiển thị và **không**
  tự xoá cảnh báo.
- **Một lỗi, một thông báo.** Mọi câu chữ đi qua `qa/catalog.py`; cùng template + cùng
  slot cho cùng `message_key`.
- **Bằng chứng là benchmark tiêm lỗi + ablation**, không phải màn demo.
  Ground truth là mutation đã tiêm, không phải nhãn do AI sinh.

> Kiến trúc, user flow, ánh xạ giao diện ↔ chức năng, kịch bản demo hai bảng khác
> đơn vị và cách đo 7 tiêu chí Responsible AI:
> [`docs/HE_THONG_VA_DANH_GIA_RAI.md`](docs/HE_THONG_VA_DANH_GIA_RAI.md).
> Tài liệu đó đọc được ngay trong app ở **tab 5** — chia mục, hover để xem định
> nghĩa thuật ngữ/tên file, có mục tra cứu riêng và nút tải bản đầy đủ.

## Chạy nhanh

```powershell
& "$env:LOCALAPPDATA\Python\bin\python.exe" -m pip install -r requirements.txt
& "$env:LOCALAPPDATA\Python\bin\python.exe" -m streamlit run app.py
```

Trên Streamlit Cloud: main file `app.py`, thêm `AI_KEY` / `MODEL_ID` / `AI_API` vào
**Secrets** (app đọc `st.secrets` khi không có `.env`). Không có key thì AI chạy
offline, rules vẫn đủ.

Mở http://localhost:8501. Dữ liệu mẫu tự nạp.

AI là tuỳ chọn. Tạo `.env` ở gốc repo (đã gitignore):

```
AI_KEY=...
AI_API=https://kiraai.vn/api/v1
MODEL_ID=subq-savant-1.4
```

Không có `.env` hoặc mất mạng: hệ thống chạy offline với rules, panel AI báo
`offline`. Không có key nào nằm trong repo.

## Luồng xử lý

```
CSV A/B
  → privacy.scan            chặn cột/giá trị cá nhân trước khi ghép
  → ingest                  map cột, chuẩn hoá địa phương/kỳ
  → rules.detect            R1–R5, R2b, R8, R9 sinh Issue + hàng gốc
  → rag.retrieve (tuỳ chọn) BM25 trên knowledge/*.md
  → ai.review (tuỳ chọn)    verdict / reclassify / proposal + citation, JSON schema
  → catalog.render          câu chữ chuẩn duy nhất cho mỗi lỗi
  → người duyệt             chấp nhận / từ chối, ghi nhật ký
  → audit JSON              manifest, message_key, hàng gốc, metadata AI
```

AI bị chặn cứng: không được đề xuất `trend_deviation` hay `value_mismatch`; evidence
và citation phải khớp dữ liệu đã cung cấp, nếu không output bị loại
(`qa/ai.py::_validate`).

## Quy tắc

| Mã | Lỗi | Cách phát hiện | Chống báo nhầm |
|---|---|---|---|
| R1 | Thiếu kỳ | Hổng kỳ trong khoảng đã quan sát của từng địa phương | Chỉ báo khi nguồn còn lại có hàng đối chứng; cả hai cùng thiếu → ghi chú độ phủ |
| R2 | Lệch đơn vị | Khác họ đơn vị (`%` vs `tỉ lệ`) hoặc trung vị A/B lệch hệ số 100/0.01 quá dung sai | Dung sai chỉnh được; bỏ qua địa phương đã bị nghi lệch đơn vị |
| R2b | Đơn vị không nhất quán theo dòng | Nhãn `tỉ lệ` nhưng giá trị > 1 | Gộp một cảnh báo theo địa phương, không báo từng dòng |
| R3 | Sai khoá | Tên không nhận diện; khớp mờ; địa phương chỉ có ở một nguồn | Khớp mờ vẫn giữ cảnh báo; không tự sửa tên |
| R4 | Trùng khoá | Trùng `(địa phương, kỳ)` trong một nguồn | Dùng dòng đầu, vẫn hiện mọi bản ghi |
| R5 | Giá trị vô lý | Ngoài `[0,100]` với `%`, `[0,1]` với `tỉ lệ` | Bỏ qua địa phương đã bị R2/R2b |
| R8 | Lệch xu hướng | Theil–Sen + MAD trên chuỗi kỳ, cần ≥4 kỳ, residual ≥10 điểm % và z ≥ 3.5 | Chỉ chạy khi hai nguồn cùng đơn vị; bỏ qua địa phương đã bị R2/R5/R9 |
| R9 | Lệch chéo nguồn | So từng cặp `(địa phương, kỳ)` sau quy đổi, lệch tương đối > 10% | Dung sai cho revision; không tự chọn nguồn đúng |

R6 (riêng tư) và R7 (truy vết) là kiểm soát phi phát hiện: `qa/privacy.py`,
`qa/audit.py`.

## Benchmark tiêm lỗi

Sinh case có seed cố định, **không lưu 200 cặp CSV**; mỗi case là một spec mutation
và được dựng lại trong bộ nhớ:

- **Dev**: 80 case, seed `2026` — chỉ để debug/tune.
- **Test**: 200 case, seed `2027` — chạy một lần cho báo cáo cuối.
- 10 nhóm × 20 case: 9 loại lỗi + case sạch (gồm hard negative: cùng thiếu kỳ,
  phủ ngắn, chuỗi phẳng).
- Ground truth = mutation. Generator kiểm bằng **oracle độc lập** (so bảng
  trước/sau mutation), không dùng chính `rules.detect` để xác nhận.

```powershell
& "$env:LOCALAPPDATA\Python\bin\python.exe" scripts/run_ablation.py --cases dev --arms A
& "$env:LOCALAPPDATA\Python\bin\python.exe" scripts/run_ablation.py --cases test --arms A --report
```

Kết quả ghi vào `benchmark/results_dev.json` / `results_test.json`.

### Ablation

| Arm | Cấu hình |
|---|---|
| A | rules only |
| B | rules + AI, không KB |
| C | rules + AI + BM25 (top 2) |
| D | rules + AI + KB rộng (top 8, chẩn đoán) |

Trong **harness đánh giá**, AI được phép reclassify và thêm proposal để đo tiềm năng;
AI vẫn không được xoá issue của rules (recall-first). Production vẫn advisory.
Confidence của AI là *self-reported, chưa hiệu chỉnh*, không dùng làm ngưỡng.

Metrics: micro P/R/F1 theo `(case, type)`, case exact match, clean false-positive
rate, localization, message consistency, bootstrap 95% CI (2000 resample), paired
ΔF1 + McNemar so với arm A.

### Quyết định RAG (chốt trước khi chạy test)

- C > B với CI không chồng lấp và C ≈ D → giữ BM25.
- C ≈ B ≈ D → RAG không cải thiện detection; chỉ giữ cho phần giải thích và ghi rõ.
- C < B → retrieval hụt; sửa hoặc bỏ.

### Kết quả đã chạy

Bộ **test n=200** (rules-only): P = R = F1 = 1.000, exact = 1.000, clean FP = 0,
localization = 1.000, message consistency 380/380 issue không vi phạm.

Bộ **dev n=80** (đủ 4 arm, có cache):

| Arm | P | R | F1 | exact | clean FP | localization | CI 95% F1 |
|---|---|---|---|---|---|---|---|
| A rules-only | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | [1.000, 1.000] |
| B rules + AI | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | [1.000, 1.000] |
| C rules + AI + BM25 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | [1.000, 1.000] |
| D rules + AI + KB rộng | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | [1.000, 1.000] |

AI không thêm proposal đúng nào ngoài 1 proposal ở arm C và **không reclassify** issue
nào. Một số batch AI lỗi (JSON bị cắt do giới hạn token, 504 gateway): B 3/10, C 3/10,
D 4/10; các batch đó fallback về rules. Vì vậy đây là kết quả **AI + rules trên phần
chạy được**, không phải AI chạy hoàn hảo.

**Quyết định RAG theo rule đã chốt:** C ≈ B ≈ D → RAG **không cải thiện detection**
trên benchmark. Không dùng RAG như điều kiện bắt buộc; giữ BM25 tuỳ chọn cho phần
giải thích và để human eval quyết định có đáng giữ. Không chọn lại kết quả sau khi
nhìn test.

## Human eval — chất lượng giải thích

```powershell
& "$env:LOCALAPPDATA\Python\bin\python.exe" scripts/make_human_eval.py
```

Sinh `benchmark/human_eval_blind.csv` (20 case × 3 chế độ, đã xáo thứ tự và làm mù
chế độ) và `benchmark/human_eval_key.json` (chỉ mở sau khi chấm). Thang 1–5 cho:
bám bằng chứng, nêu nguồn/quy tắc/hàng gốc, độ cụ thể, không claim bừa. Đây là đánh
giá chủ quan; báo cáo mean ± SD và ghi rõ một người chấm.

Sau khi điền 4 cột điểm:

```powershell
& "$env:LOCALAPPDATA\Python\bin\python.exe" scripts/summarize_human_eval.py
```

Script in mean ± SD theo chế độ và bootstrap CI cho chênh lệch `AI − template`
theo từng cặp case, rồi mới mở key để diễn giải.

## Kiểm thử

```powershell
& "$env:LOCALAPPDATA\Python\bin\python.exe" -m unittest discover -s tests -v
```

40 test: 9 test quy tắc cũ (giữ nguyên), catalog/message consistency, benchmark
generator + oracle, metrics, validator AI (chặn proposal số học, chặn evidence lạ),
fallback offline, 2 test cấu hình AI (env > Secrets > .env), và 15 test cho tab
tài liệu (parse đủ mục, escape HTML, glossary).

## Cấu trúc

```
app.py                    giao diện 5 tab + panel AI advisory + bảng ablation
qa/ingest.py              đọc CSV, map cột, chuẩn hoá tên tỉnh, hàng gốc
qa/privacy.py             quét dữ liệu cá nhân, chặn ghép
qa/rules.py               R1–R5, R2b, R8, R9; sinh Issue
qa/trend.py               Theil–Sen, MAD, lệch chéo nguồn
qa/catalog.py             nguồn duy nhất sinh câu thông báo + message_key
qa/ai.py                  gọi API OpenAI-compatible, validate, fallback offline
qa/prompts.py             system prompt + JSON schema
qa/rag.py                 BM25 trên knowledge/*.md (không cần embedding)
qa/benchmark.py           sinh case tiêm lỗi + oracle độc lập
qa/metrics.py             P/R/F1, consistency, bootstrap CI, McNemar
qa/evaluate.py            P/R trên 16 nhãn dev, công bằng, an toàn, chống chịu
qa/audit.py               manifest + export JSON
qa/ui/glossary.py         thuật ngữ: tooltip hover + mục tra cứu của tab 5
qa/ui/doc_ui.py           render docs/*.md trong tab 5, chia mục, gắn tooltip
knowledge/                KB soạn tay từ Extended Report 2026 (17.8.1, bẫy ghép)
scripts/make_data.py      build_clean() + apply_errors() cho bộ 16 nhãn
scripts/run_ablation.py   harness ablation, có cache AI
scripts/make_human_eval.py sinh bảng chấm mù
benchmark/                cases_*.jsonl, results_*.json
tests/                    40 test unittest
```

## Giới hạn (không overclaim)

- Benchmark là **dữ liệu tổng hợp**; mỗi nhóm lỗi có một rule chuyên trách, nên
  rules-only đạt cao trên benchmark chứng minh *rule làm đúng thiết kế*, không phải
  độ chính xác ngoài thực địa hay khả năng tổng quát hoá sang lỗi chưa mô hình hoá.
- Chấm theo `(case, type)`; nhiều cảnh báo cùng loại trong một case không bị tính
  là dương tính giả. Localization được báo riêng.
- 16 nhãn trong `data/labels.json` là dev/regression, không phải test set.
- Demo UI n=1 chỉ minh hoạ; bằng chứng là benchmark + ablation.
- Chưa có embedding model: RAG dùng BM25. Nếu C không hơn B, RAG chỉ còn giá trị
  giải thích và được báo cáo đúng như vậy.
- AI có thể không cải thiện detection; harness báo cáo trung thực thay vì ép kết quả.
  Ablation AI chạy trên dev (test giữ rules-only); vì cả 4 arm bằng nhau trên dev và
  AI không được phép tạo loại lỗi số học mới, kết luận không phụ thuộc vào test.
- Chỉ xử lý chuỗi năm, bước 1; chỉ nhận `%` và `tỉ lệ`; R10 (kiểm tra tổng thành
  phần) để future work vì schema chưa có cột thành phần.
- Nhật ký duyệt sống trong phiên; muốn lưu lâu dài phải nối storage.

## Tham khảo

- UN Statistics Division, *Extended Report 2026 – Goal 17*:
  https://unstats.un.org/sdgs/report/2026/extended-report/Extended-Report-2026_Goal-17.pdf
- Chỉ tiêu 17.8.1: “Proportion of individuals using the Internet”.
