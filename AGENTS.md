# Hướng dẫn cho agent — SDG 17 Data Quality Auditor

Ứng dụng Streamlit phát hiện lỗi khi ghép 2 bảng chỉ số SDG 17 (UN SDG + World Bank).
**AI là bộ quyết định phát hiện** (chọn `rule_id` trong `config/rules.yaml` + mức `BLOCK/REVIEW/INFO`);
bộ quy tắc trong `src/rules.py` là phương án dự phòng. AI cũng gợi ý ánh xạ cột lần nạp đầu.

Tài liệu viết bằng tiếng Việt; code/comment dùng tiếng Việt có dấu.

## Lệnh

```powershell
python -m pytest -q                # toàn bộ test (chạy sau mọi thay đổi logic)
streamlit run app.py               # giao diện 6 màn
python scripts/fetch_data.py --check   # kiểm tra snapshot + SHA-256, không cần mạng
python scripts/run_eval.py         # sinh reports/rai_report.md + reports/metrics.json từ data/raw
python scripts/build_samples.py    # sinh lại 4 CSV mẫu UI từ data/raw
python scripts/build_docs.py       # sinh lại static/*.html từ docs/*.md
```

Python 3.11+; venv ở `.venv`. Cấu hình qua `.env` (`AI_KEY`, `AI_API`, `MODEL_ID`) — thiếu key thì vẫn chạy bằng dự phòng.

## Bản đồ repo

| Đường dẫn | Vai trò |
| --- | --- |
| `app.py` | Giao diện Streamlit 6 màn (`screen_load`, `screen_mapping`, `screen_results`, `screen_review`, `screen_evaluation`, `screen_docs`). ~38 KB — chỉ đọc phần cần sửa. |
| `src/ui.py` | Token/CSS theme, nhãn vai trò cột, thanh bước, thẻ cảnh báo, so sánh đơn vị và bảng giá trị gốc dùng chung cho `app.py`. |
| `src/load.py` | Đọc CSV, ánh xạ cột, nạp cặp dữ liệu mẫu. |
| `src/normalize.py` | Chuẩn hoá bảng thô về schema chung. |
| `src/keys.py` | Chuẩn hoá mã/tên quốc gia → ISO3 (M49 đệm 3 số, `pycountry`). |
| `src/merge.py` | Outer join 2 bảng đã chuẩn hoá; không làm nhãn dấu. |
| `src/privacy.py` | Quét & chặn dữ liệu cá nhân trước khi nạp/gửi AI. |
| `src/rules.py` | Bộ phát hiện lỗi thuần quy tắc (fallback); `load_rules()` đọc `config/rules.yaml`. |
| `src/ai.py` | Gọi API AI (OpenAI-compatible): ánh xạ cột, phát hiện, giải thích cảnh báo. |
| `src/ai_detect.py` | Phát hiện lỗi bằng AI + kiểm tra schema/mã/mức/tham chiếu trước khi dùng. |
| `src/inject.py` | Tiêm lỗi nhân tạo kèm ground truth — chỉ dùng cho đánh giá. |
| `src/evaluate.py` | Chạy bộ tiêm lỗi, chấm precision/recall, tổng hợp 7 tiêu chí Responsible AI. |
| `src/audit.py` | Nhật ký SQLite append-only (`data/audit.sqlite3`, không commit). |
| `config/rules.yaml` | Danh mục quy tắc, ngưỡng, mức mặc định, version. **Đổi phải tăng version.** |
| `config/sources.yaml` | Khai báo series/indicator UN & World Bank cho 2 cặp dữ liệu. |
| `data/raw/` | Snapshot đã commit + `manifest.json` (SHA-256, số hàng). Không sửa tay. |
| `data/samples/` | 4 CSV mẫu UI + manifest, do `build_samples.py` sinh. |
| `data/eval/`, `data/ai_cache.json` | Sinh ra khi chạy eval (gitignored). |
| `scripts/` | `fetch_data`, `build_samples`, `run_eval`, `build_docs` (đều là entrypoint mỏng gọi `src/`). |
| `tests/` | `test_rules`, `test_ai`, `test_inject`, `test_app`, `test_fetch`, `test_samples` (pytest). |
| `docs/` | 5 tài liệu Markdown + `README.md` mục lục. Xem bảng dưới. |
| `reports/` | `rai_report.md`, `metrics.json`, `ai_decisions/`, `preexisting_alerts_sample.csv` — do `run_eval.py` sinh. |
| `static/` | HTML tài liệu + `tai-lieu.zip`, sinh bởi `build_docs.py`; không sửa tay. |
| `.opencode/skills/` | Skill thiết kế (UI/banner/...); không liên quan logic dữ liệu. |

## Khi cần đọc thêm

| Câu hỏi | Đọc |
| --- | --- |
| Kiến trúc module, pipeline, hợp đồng dữ liệu, ranh giới AI/riêng tư | `docs/02-kien-truc.md` |
| Chức năng nằm ở đâu, kịch bản demo | `docs/01-chuc-nang-va-demo.md` |
| Luồng 5 màn nghiệp vụ, nhánh lỗi, trạng thái phiên | `docs/03-user-flow.md` |
| Công thức & số liệu 7 tiêu chí Responsible AI | `docs/04-responsible-ai.md`, `reports/rai_report.md` |
| Bộ CSV mẫu gây lỗi, checklist test | `docs/05-huong-dan-test.md` |
| Giới thiệu tổng quan, nguồn dữ liệu, cách chạy | `README.md` |

Không đọc cả `docs/*.md` hay `data/raw/*.csv` trừ khi đúng câu hỏi cần.

## Quy tắc bất biến (không được phá)

- AI **không sửa dữ liệu**, **không duyệt thay người**; mọi kết quả AI phải qua kiểm tra hợp lệ trước khi dùng.
- Thiếu key / API lỗi / timeout / 429 / JSON hỏng / AI trả cảnh báo không hợp lệ → **cả lần chạy** chuyển sang bộ quy tắc, không trộn hai nguồn. Nguồn quyết định (`ai` / `rule_fallback`) luôn ghi rõ.
- Dữ liệu cá nhân (email, SĐT, tên người) bị từ chối trước khi xử lý (`src/privacy.py`).
- Không viết API key vào code; không commit `.env`.
- Bộ phát hiện (kể cả `src/rules.py`) không được import `src/inject.py`; `inject.py` chỉ dùng cho đánh giá.
- Không sửa tay file sinh tự động: `static/*.html`, `reports/*`, `data/raw/*` — chạy script tương ứng.
- Sửa chất lượng dữ liệu, đánh giá, AI: chạy `python -m pytest -q` và (nếu đổi eval) `python scripts/run_eval.py`.
- Thêm module mới vào `src/` hoặc `scripts/`: cập nhật bảng "Bản đồ repo" ở file này.
