"""Từ điển thuật ngữ cho tab tài liệu: tooltip khi hover + mục tra cứu.

Mỗi mục: tip (≤120 ký tự, hiện khi hover), long (định nghĩa đầy đủ),
group (nhóm để lọc), where (nơi xuất hiện trong repo/UI).
"""

from __future__ import annotations

import re

GROUPS = ("Dữ liệu & ghép", "Quy tắc & lỗi", "AI & RAG", "Đánh giá", "Tệp & mã")

_D, _R, _A, _E, _F = GROUPS

TERMS: dict[str, dict] = {
    # ---------------------------------------------------------- Dữ liệu & ghép
    "(địa phương, kỳ)": {
        "tip": "Khoá ghép: một dòng = một tỉnh tại một năm",
        "long": "Hai bảng được ghép theo cặp (mã/tên địa phương, kỳ). Một cặp khoá "
                "chỉ được có tối đa một dòng ở mỗi nguồn.",
        "group": _D, "where": "qa/rules.py · tab 1",
    },
    "geo_code": {
        "tip": "Mã tỉnh, tra trong data/provinces.csv",
        "long": "Mã địa phương được chuẩn hoá từ cột người dùng chọn; dùng làm khoá "
                "ghép thay cho tên vì tên có thể khác dấu/khác cách viết.",
        "group": _D, "where": "qa/ingest.py",
    },
    "geo_name": {
        "tip": "Tên địa phương sau khi chuẩn hoá",
        "long": "Lấy từ provinces.csv theo mã; hiển thị cho người duyệt dễ đọc.",
        "group": _D, "where": "qa/ingest.py · tab 2",
    },
    "value": {
        "tip": "Giá trị số liệu của tỉnh tại kỳ đó",
        "long": "Được đọc theo cột người dùng chọn, làm sạch về số thực.",
        "group": _D, "where": "qa/ingest.py",
    },
    "unit": {
        "tip": "Nhãn đơn vị đi kèm giá trị (% hay tỉ lệ)",
        "long": "Dùng để suy ra miền hợp lệ và hệ số quy đổi giữa hai nguồn.",
        "group": _D, "where": "qa/ingest.py · qa/rules.py",
    },
    "kind_b": {
        "tip": "Họ đơn vị suy ra của nguồn B: percent hay fraction",
        "long": "R2b dựa vào đây để biết giá trị 78.7 với nhãn 'tỉ lệ' là vô lý.",
        "group": _D, "where": "qa/rules.py",
    },
    "fraction": {
        "tip": "Đơn vị tỉ lệ 0–1 (khác % là 0–100)",
        "long": "Hai nguồn lệch họ đơn vị thì R2 báo lệch đơn vị thay vì báo lệch số.",
        "group": _D, "where": "qa/rules.py",
    },
    "tỉ lệ": {
        "tip": "Nhãn đơn vị 0–1; giá trị > 1 là dấu hiệu nhãn sai",
        "long": "Đây là nguồn của cảnh báo R2b trong bộ dữ liệu demo.",
        "group": _D, "where": "qa/rules.py · data/source_b.csv",
    },
    "period": {
        "tip": "Kỳ của số liệu (năm)",
        "long": "Kỳ được chuẩn hoá thành số nguyên năm. Bộ dữ liệu hiện chỉ hỗ trợ "
                "chuỗi năm, bước 1.",
        "group": _D, "where": "qa/ingest.py",
    },
    "mapping": {
        "tip": "Ánh xạ cột CSV → trường chuẩn (địa phương, kỳ, giá trị, đơn vị)",
        "long": "Hệ thống tự đoán theo từ đồng nghĩa; người dùng sửa tay ở tab 1. "
                "Mapping được lưu vào manifest để truy vết.",
        "group": _D, "where": "qa/ingest.py · tab 1",
    },
    "schema": {
        "tip": "Tên và kiểu các cột của một bảng",
        "long": "Hai nguồn có schema khác nhau là bình thường; mapping lo phần này.",
        "group": _D, "where": "tab 1",
    },
    "độ phủ": {
        "tip": "Số kỳ một tỉnh thực sự có ở một nguồn",
        "long": "Dùng để gắn cờ tỉnh ghép được ít kỳ (<50%) trước khi so sánh.",
        "group": _D, "where": "evaluate.safety · tab 3",
    },
    "revision": {
        "tip": "Số liệu được cập nhật lại giữa hai lần công bố",
        "long": "Revision hợp lệ nên nhỏ; R9 có dung sai để không báo nhầm revision.",
        "group": _D, "where": "qa/trend.py",
    },
    "(tỉnh, kỳ)": {
        "tip": "Cách gọi khác của khoá ghép (địa phương, kỳ)",
        "long": "Một cặp tỉnh–năm chỉ được có tối đa một dòng ở mỗi nguồn.",
        "group": _D, "where": "qa/rules.py · tab 1",
    },
    "%": {
        "tip": "Đơn vị phần trăm, miền hợp lệ 0–100",
        "long": "Nguồn A trong bộ demo dùng đơn vị này; B dùng tỉ lệ 0–1.",
        "group": _D, "where": "data/source_a.csv",
    },
    "row_no": {
        "tip": "Số dòng gốc trong file CSV (bắt đầu từ 1 hoặc 2)",
        "long": "Dùng để chỉ đúng hàng trong file gốc khi hiển thị bằng chứng.",
        "group": _D, "where": "qa/ingest.py · tab 2",
    },
    "source": {
        "tip": "Nguồn của hàng: A, B hay AB",
        "long": "Cho biết cảnh báo được phát hiện ở bảng nào.",
        "group": _D, "where": "qa/rules.py · tab 2",
    },
    ".env": {
        "tip": "Tệp biến môi trường chứa AI_KEY; đã nằm trong .gitignore",
        "long": "Không commit key. Thiếu .env thì AI chạy offline, rules vẫn đủ.",
        "group": _F, "where": ".gitignore",
    },
    ".gitignore": {
        "tip": "Danh sách tệp không đưa vào git",
        "long": "Chứa .env, cache AI và secrets của Streamlit.",
        "group": _F, "where": ".gitignore",
    },
    "outlier": {
        "tip": "Điểm lệch mạnh khỏi quy luật chung của chuỗi",
        "long": "R8 coi một điểm là outlier khi residual ≥10 điểm % và z ≥ 3.5.",
        "group": _D, "where": "qa/trend.py",
    },
    # ------------------------------------------------------------ Quy tắc & lỗi
    "Issue": {
        "tip": "Một cảnh báo: loại, mức độ, nguồn, hàng gốc, câu giải thích",
        "long": "Đơn vị dữ liệu duy nhất của danh sách cần duyệt. Mọi cảnh báo đều "
                "là Issue, dù do rule hay AI đề xuất (proposal).",
        "group": _R, "where": "qa/rules.py · tab 2",
    },
    "Issue.rows": {
        "tip": "Các hàng gốc chứng minh cảnh báo",
        "long": "Chỉ chứa các trường đã mapping, không phải cả bảng; hiện ở panel "
                "phải tab 2 và trong audit JSON.",
        "group": _R, "where": "qa/ingest.py::evidence · tab 2",
    },
    "Issue.type": {
        "tip": "Loại lỗi, ví dụ unit_mismatch",
        "long": "7 loại: missing_period, unit_mismatch, key_mismatch, duplicate_key, "
                "implausible_value, trend_deviation, value_mismatch.",
        "group": _R, "where": "qa/rules.py · tab 2",
    },
    "Issue.explanation": {
        "tip": "Câu thông báo chuẩn do catalog render",
        "long": "Không nhánh code nào tự nối chuỗi thông báo; mọi câu chữ đi qua "
                "qa/catalog.py để cùng lỗi ra cùng câu.",
        "group": _R, "where": "qa/catalog.py · tab 2",
    },
    "explanation": {
        "tip": "Trường câu giải thích của một Issue",
        "long": "Cùng nội dung Issue.explanation, do catalog render, không do AI viết.",
        "group": _R, "where": "qa/catalog.py",
    },
    "suggestion": {
        "tip": "Gợi ý xử lý đi kèm cảnh báo",
        "long": "Cũng do catalog render theo loại lỗi, để người duyệt biết bước tiếp.",
        "group": _R, "where": "qa/catalog.py · tab 2",
    },
    "evidence_rows": {
        "tip": "Danh sách hàng AI dẫn làm bằng chứng",
        "long": "Phải nằm trong hàng gốc đã cung cấp, nếu không output AI bị loại.",
        "group": _A, "where": "qa/ai.py::_validate",
    },
    "build_export": {
        "tip": "Hàm tạo file audit JSON để tải về",
        "long": "Gồm issue, template_id, message_key, hàng gốc, nhật ký duyệt, metadata AI.",
        "group": _F, "where": "qa/audit.py",
    },
    "test_same_error_same_message": {
        "tip": "Test bảo đảm cùng lỗi ra cùng một câu thông báo",
        "long": "Chạy trong bộ unittest; so explanation và message_key của hai lần render.",
        "group": _F, "where": "tests/test_benchmark.py",
    },
    "rows": {
        "tip": "Danh sách hàng gốc của một cảnh báo (Issue.rows)",
        "long": "Mỗi hàng có nguồn, số dòng, địa phương gốc, kỳ, giá trị gốc, đơn vị gốc.",
        "group": _R, "where": "qa/ingest.py · tab 2",
    },
    "rule": {
        "tip": "Mã quy tắc sinh ra cảnh báo, ví dụ R1–R9",
        "long": "Là bằng chứng giải thích: người duyệt biết vì sao cảnh báo xuất hiện.",
        "group": _R, "where": "qa/rules.py · tab 2",
    },
    "evidence": {
        "tip": "Hàm lấy hàng gốc từ bảng đã chuẩn hoá",
        "long": "Chỉ trả các trường đã mapping, không trả cả bảng.",
        "group": _R, "where": "qa/ingest.py",
    },
    "R1": {
        "tip": "Thiếu kỳ: nguồn kia có dữ liệu ở kỳ đó",
        "long": "Chỉ báo khi có hàng đối chứng; cả hai cùng thiếu thì ghi chú độ phủ.",
        "group": _R, "where": "qa/rules.py",
    },
    "R2": {
        "tip": "Lệch đơn vị ở mức bảng (khác họ đơn vị hoặc lệch hệ số 100)",
        "long": "Dùng dung sai unit_tol; bỏ qua địa phương đã bị nghi lệch đơn vị.",
        "group": _R, "where": "qa/rules.py",
    },
    "R2b": {
        "tip": "Đơn vị không nhất quán theo dòng: nhãn tỉ lệ nhưng giá trị > 1",
        "long": "Gộp một cảnh báo theo địa phương thay vì báo từng dòng.",
        "group": _R, "where": "qa/rules.py",
    },
    "R3": {
        "tip": "Sai khoá: tên lạ, khớp mờ, hoặc địa phương chỉ có ở một nguồn",
        "long": "Không tự sửa tên; khớp mờ vẫn giữ cảnh báo để người duyệt xem.",
        "group": _R, "where": "qa/rules.py",
    },
    "R4": {
        "tip": "Trùng (địa phương, kỳ) trong cùng một nguồn",
        "long": "Dùng dòng đầu để ghép nhưng vẫn hiện mọi bản ghi trùng.",
        "group": _R, "where": "qa/rules.py",
    },
    "R5": {
        "tip": "Giá trị ngoài miền hợp lệ của đơn vị",
        "long": "Ngoài [0,100] với %, ngoài [0,1] với tỉ lệ.",
        "group": _R, "where": "qa/rules.py",
    },
    "R8": {
        "tip": "Lệch xu hướng bền vững (Theil–Sen + MAD)",
        "long": "Cần ≥4 kỳ, residual ≥10 điểm % và z ≥ 3.5; chỉ chạy khi cùng đơn vị.",
        "group": _R, "where": "qa/trend.py",
    },
    "R9": {
        "tip": "Lệch chéo nguồn sau quy đổi đơn vị",
        "long": "So từng cặp (địa phương, kỳ), dung sai 10% cho revision.",
        "group": _R, "where": "qa/trend.py",
    },
    "message_key": {
        "tip": "Mã định danh câu thông báo: cùng lỗi → cùng key",
        "long": "Ghép template_id với các slot đã điền. Dùng để kiểm tra một lỗi "
                "không bao giờ ra hai câu khác nhau (message consistency).",
        "group": _R, "where": "qa/catalog.py · qa/metrics.py",
    },
    "template_id": {
        "tip": "Mã mẫu câu trong catalog, ví dụ unit_mismatch_geo_row",
        "long": "Mỗi mẫu câu có bộ slot cố định; thiếu slot là lỗi lập trình.",
        "group": _R, "where": "qa/catalog.py · qa/audit.py",
    },
    "severity": {
        "tip": "Mức độ cảnh báo: high / medium / low",
        "long": "Dùng để ưu tiên duyệt; không ảnh hưởng precision/recall.",
        "group": _R, "where": "qa/rules.py · tab 2",
    },
    "unit_mismatch": {
        "tip": "Lỗi đơn vị: khác họ đơn vị hoặc giá trị vượt miền của nhãn",
        "long": "Do R2 (mức bảng) hoặc R2b (theo dòng) sinh ra.",
        "group": _R, "where": "qa/rules.py · tab 2",
    },
    "missing_period": {
        "tip": "Thiếu kỳ mà nguồn còn lại có dữ liệu",
        "long": "R1 chỉ báo khi có hàng đối chứng; cả hai cùng thiếu thì ghi chú độ phủ.",
        "group": _R, "where": "qa/rules.py",
    },
    "key_mismatch": {
        "tip": "Sai khoá: tên lạ, khớp mờ, hoặc địa phương chỉ có ở một nguồn",
        "long": "R3 không tự sửa tên; khớp mờ vẫn giữ cảnh báo để người duyệt xem.",
        "group": _R, "where": "qa/rules.py",
    },
    "duplicate_key": {
        "tip": "Trùng (địa phương, kỳ) trong cùng một nguồn",
        "long": "R4 dùng dòng đầu để ghép nhưng vẫn hiện mọi bản ghi trùng.",
        "group": _R, "where": "qa/rules.py",
    },
    "implausible_value": {
        "tip": "Giá trị ngoài miền hợp lệ của đơn vị",
        "long": "R5: ngoài [0,100] với %, ngoài [0,1] với tỉ lệ.",
        "group": _R, "where": "qa/rules.py",
    },
    "trend_deviation": {
        "tip": "Điểm lệch khỏi xu hướng bền vững của chuỗi",
        "long": "R8 dùng Theil–Sen + MAD, cần ≥4 kỳ và chỉ chạy khi hai nguồn cùng đơn vị.",
        "group": _R, "where": "qa/trend.py",
    },
    "value_mismatch": {
        "tip": "Hai nguồn lệch nhau sau khi quy đổi đơn vị",
        "long": "R9 so từng cặp (địa phương, kỳ); dung sai 10% cho revision.",
        "group": _R, "where": "qa/trend.py",
    },
    "PII": {
        "tip": "Thông tin cá nhân: email, số điện thoại, CCCD, ngày sinh",
        "long": "Bị chặn trước khi ghép và trước khi gọi AI; audit không xuất cột PII.",
        "group": _R, "where": "qa/privacy.py · tab 1",
    },
    "manifest": {
        "tip": "Bản ghi phiên bản: SHA-256 file, mapping, đơn vị, version",
        "long": "Cho phép truy lại đúng hai file và cấu hình đã dùng trong một phiên.",
        "group": _R, "where": "qa/audit.py · tab 4",
    },
    "SHA-256": {
        "tip": "Mã băm nhận diện chính xác nội dung file",
        "long": "Chỉ cần đổi một byte là hash đổi, nên dùng để chứng minh nguồn.",
        "group": _R, "where": "qa/ingest.py · qa/audit.py",
    },
    # ------------------------------------------------------------------ AI & RAG
    "advisory": {
        "tip": "AI chỉ khuyên; người duyệt quyết định, AI không tự sửa",
        "long": "AI không viết câu thông báo, không xoá cảnh báo của rules, không "
                "được đề xuất loại lỗi số học.",
        "group": _A, "where": "qa/ai.py · tab 2",
    },
    "verdict": {
        "tip": "Kết luận AI cho một cảnh báo: confirm / reject / uncertain / reclassify",
        "long": "Chỉ là gợi ý hiển thị cạnh cảnh báo; không đổi dữ liệu.",
        "group": _A, "where": "qa/prompts.py",
    },
    "proposed_type": {
        "tip": "Loại lỗi AI đề xuất; bị chặn nếu là loại số học",
        "long": "AI không được đề xuất trend_deviation hay value_mismatch — đó là "
                "việc của code.",
        "group": _A, "where": "qa/ai.py::_validate",
    },
    "confidence": {
        "tip": "Độ tin AI tự khai, chưa hiệu chỉnh, không dùng làm ngưỡng",
        "long": "Giá trị do model tự báo; dự án không calibrate nên chỉ hiển thị.",
        "group": _A, "where": "tab 2",
    },
    "rationale": {
        "tip": "Lý do AI nêu, phải bám hàng gốc được cung cấp",
        "long": "Lý do không khớp evidence/issue bị loại trước khi hiển thị.",
        "group": _A, "where": "qa/ai.py",
    },
    "citation_ids": {
        "tip": "Mã đoạn KB AI dẫn; phải nằm trong KB đã truy xuất",
        "long": "Citation lạ bị loại, nên không thể trích nguồn không tồn tại.",
        "group": _A, "where": "qa/ai.py · qa/rag.py",
    },
    "KB": {
        "tip": "Knowledge base: knowledge/*.md soạn tay từ báo cáo UN",
        "long": "9 file, chia đoạn nhỏ để truy xuất bằng BM25.",
        "group": _A, "where": "knowledge/",
    },
    "BM25": {
        "tip": "Xếp hạng đoạn văn theo từ khoá, không cần embedding",
        "long": "Chọn top-2 đoạn cho mỗi cảnh báo khi bật knowledge base.",
        "group": _A, "where": "qa/rag.py",
    },
    "embedding": {
        "tip": "Vector ngữ nghĩa của văn bản; dự án không có nên dùng BM25",
        "long": "Thiếu embedding model là lý do RAG ở đây là truy xuất từ khoá.",
        "group": _A, "where": "README",
    },
    "fallback": {
        "tip": "Khi AI lỗi/offline, hệ thống giữ nguyên kết quả rules",
        "long": "Không có mạng hoặc output sai schema thì toàn bộ panel AI báo lỗi "
                "và cảnh báo vẫn dùng được.",
        "group": _A, "where": "qa/ai.py · tab 2",
    },
    "proposal": {
        "tip": "Lỗi AI đề xuất thêm, chưa áp dụng, cần người duyệt",
        "long": "Hiển thị riêng, không tự thêm vào danh sách chính thức.",
        "group": _A, "where": "qa/ai.py · tab 2",
    },
    # ------------------------------------------------------------------ Đánh giá
    "precision": {
        "tip": "Trong các cảnh báo đưa ra, bao nhiêu là lỗi thật",
        "long": "TP / (TP + FP). Cao nghĩa là ít báo nhầm.",
        "group": _E, "where": "qa/evaluate.py · qa/metrics.py · tab 3",
    },
    "recall": {
        "tip": "Trong các lỗi có thật, bắt được bao nhiêu",
        "long": "TP / (TP + FN). Cao nghĩa là ít bỏ sót.",
        "group": _E, "where": "qa/evaluate.py · qa/metrics.py · tab 3",
    },
    "F1": {
        "tip": "Trung bình điều hoà của precision và recall",
        "long": "Chỉ cao khi cả hai đều cao; dùng làm số tổng hợp khi so các arm.",
        "group": _E, "where": "qa/metrics.py · tab 3",
    },
    "exact match": {
        "tip": "Case đúng khi tập loại lỗi phát hiện trùng khớp hoàn toàn",
        "long": "Chấm ở mức case, tránh việc mỗi cảnh báo được tính riêng.",
        "group": _E, "where": "qa/metrics.py",
    },
    "clean FP": {
        "tip": "Tỉ lệ case sạch bị báo nhầm",
        "long": "Case sạch là case không có lỗi tiêm vào; báo nhầm ở đây là tệ nhất.",
        "group": _E, "where": "qa/metrics.py · tab 3",
    },
    "localization": {
        "tip": "Cảnh báo có trúng đúng địa phương/kỳ bị tiêm lỗi",
        "long": "Phát hiện đúng loại nhưng sai tỉnh vẫn bị tính là không định vị được.",
        "group": _E, "where": "qa/metrics.py",
    },
    "consistency": {
        "tip": "Cùng một lỗi chỉ ra đúng một câu thông báo",
        "long": "Đo bằng message_key trên toàn bộ cảnh báo của một lần chạy.",
        "group": _E, "where": "qa/metrics.py · tests",
    },
    "benchmark": {
        "tip": "Bộ case tiêm lỗi có đáp án, dùng làm bằng chứng chính",
        "long": "200 case test (seed 2027) và 80 case dev (seed 2026), 10 nhóm lỗi.",
        "group": _E, "where": "qa/benchmark.py · tab 3",
    },
    "mutation": {
        "tip": "Phép sửa dữ liệu đã tiêm; chính nó là ground truth",
        "long": "Không dùng nhãn do AI sinh, nên không có chuyện tự chấm mình.",
        "group": _E, "where": "qa/benchmark.py",
    },
    "oracle": {
        "tip": "Bộ kiểm độc lập so bảng trước/sau khi tiêm, không dùng rules",
        "long": "Tránh việc lấy chính hệ thống đang đo để xác nhận đáp án.",
        "group": _E, "where": "qa/benchmark.py",
    },
    "ablation": {
        "tip": "Chạy nhiều cấu hình (A/B/C/D) để đo đóng góp từng phần",
        "long": "A rules-only, B +AI, C +AI+BM25, D +AI+KB rộng.",
        "group": _E, "where": "scripts/run_ablation.py · tab 3",
    },
    "bootstrap CI": {
        "tip": "Khoảng tin cậy ước lượng bằng lấy mẫu lặp lại",
        "long": "2000 lần resample; CI chồng lấp thì chưa kết luận được khác biệt.",
        "group": _E, "where": "qa/metrics.py",
    },
    "McNemar": {
        "tip": "Kiểm định so hai cấu hình trên cùng một bộ case",
        "long": "Dùng cho cặp arm vì hai arm chấm trên đúng cùng 200 case.",
        "group": _E, "where": "qa/metrics.py",
    },
    "human eval": {
        "tip": "Chấm mù chất lượng giải thích, thang 1–5",
        "long": "20 case × 3 chế độ; key mở sau khi chấm xong.",
        "group": _E, "where": "scripts/make_human_eval.py",
    },
    "ground truth": {
        "tip": "Đáp án đúng để chấm; ở đây là mutation đã tiêm",
        "long": "Với bộ 16 nhãn thì là labels.json — chỉ dùng dev/regression.",
        "group": _E, "where": "qa/benchmark.py",
    },
    "test set": {
        "tip": "200 case seed 2027, chỉ chạy một lần cho báo cáo cuối",
        "long": "Không tune trên test; mọi điều chỉnh làm trên dev.",
        "group": _E, "where": "benchmark/cases_test.jsonl",
    },
    "dev set": {
        "tip": "80 case seed 2026, dùng để debug và tune",
        "long": "Kết quả dev không phải bằng chứng cuối.",
        "group": _E, "where": "benchmark/cases_dev.jsonl",
    },
    "rules-only": {
        "tip": "Cấu hình chỉ dùng rule, không gọi AI (arm A)",
        "long": "Là mốc so sánh: AI phải vượt mốc này mới có giá trị.",
        "group": _E, "where": "scripts/run_ablation.py",
    },
    # -------------------------------------------------------------------- Tệp & mã
    "app.py": {
        "tip": "Giao diện Streamlit: 5 tab, sidebar, panel AI",
        "long": "Không chứa logic phát hiện; chỉ điều phối và hiển thị.",
        "group": _F, "where": "app.py",
    },
    "qa/privacy.py": {
        "tip": "Quét và chặn dữ liệu cá nhân trước khi ghép",
        "long": "Chạy trước ingest và trước khi gọi AI.",
        "group": _F, "where": "qa/privacy.py",
    },
    "qa/ingest.py": {
        "tip": "Đọc CSV, đoán/tự map cột, chuẩn hoá địa phương và kỳ",
        "long": "Sinh DataFrame chuẩn, giữ row_no và raw row để làm hàng gốc.",
        "group": _F, "where": "qa/ingest.py",
    },
    "qa/rules.py": {
        "tip": "Sinh Issue từ các rule R1–R9; quyết định có lỗi hay không",
        "long": "Là nguồn duy nhất của phát hiện và phân loại.",
        "group": _F, "where": "qa/rules.py",
    },
    "qa/trend.py": {
        "tip": "Theil–Sen + MAD: phát hiện lệch xu hướng và lệch chéo nguồn",
        "long": "Toàn bộ phần số học nằm ở đây, không giao cho AI.",
        "group": _F, "where": "qa/trend.py",
    },
    "qa/catalog.py": {
        "tip": "Nguồn duy nhất sinh câu thông báo và message_key",
        "long": "Template cố định theo loại lỗi; thiếu slot là lỗi lập trình.",
        "group": _F, "where": "qa/catalog.py",
    },
    "qa/prompts.py": {
        "tip": "System prompt và JSON schema gửi cho AI",
        "long": "Prompt cấm AI đề xuất loại lỗi số học và bịa evidence.",
        "group": _F, "where": "qa/prompts.py",
    },
    "qa/ai.py": {
        "tip": "Gọi API, validate output AI, fallback offline",
        "long": "Chặn evidence/citation lạ và đề xuất loại lỗi số học.",
        "group": _F, "where": "qa/ai.py",
    },
    "qa/rag.py": {
        "tip": "Truy xuất knowledge base bằng BM25, không cần embedding",
        "long": "Chia KB thành 40 đoạn, chọn top-2 cho mỗi cảnh báo.",
        "group": _F, "where": "qa/rag.py",
    },
    "qa/evaluate.py": {
        "tip": "Chấm P/R trên 16 nhãn; công bằng, an toàn, chống chịu",
        "long": "Chỉ dùng cho bộ nhãn dev/regression, không phải test set.",
        "group": _F, "where": "qa/evaluate.py",
    },
    "qa/metrics.py": {
        "tip": "P/R/F1 theo (case, type), bootstrap CI, McNemar",
        "long": "Chấm benchmark tiêm lỗi và kiểm tra message consistency.",
        "group": _F, "where": "qa/metrics.py",
    },
    "qa/benchmark.py": {
        "tip": "Sinh case tiêm lỗi + oracle độc lập để chấm",
        "long": "Spec lưu trong benchmark/cases_*.jsonl, dựng lại trong bộ nhớ.",
        "group": _F, "where": "qa/benchmark.py",
    },
    "qa/audit.py": {
        "tip": "Manifest SHA-256 và file audit JSON xuất ra",
        "long": "Kèm template_id, message_key, hàng gốc và metadata AI.",
        "group": _F, "where": "qa/audit.py",
    },
    "scripts/run_ablation.py": {
        "tip": "Chạy 4 arm A/B/C/D, có cache kết quả AI",
        "long": "Cache theo hash prompt để chạy lại không tốn lượt gọi.",
        "group": _F, "where": "scripts/run_ablation.py",
    },
    "scripts/make_human_eval.py": {
        "tip": "Sinh bảng chấm mù 20 case × 3 chế độ",
        "long": "Xáo thứ tự và ẩn chế độ; key lưu riêng.",
        "group": _F, "where": "scripts/make_human_eval.py",
    },
    "scripts/summarize_human_eval.py": {
        "tip": "Tổng hợp điểm chấm: mean ± SD, CI chênh lệch",
        "long": "In bảng theo chế độ và bootstrap CI cho AI − template.",
        "group": _F, "where": "scripts/summarize_human_eval.py",
    },
    "scripts/make_data.py": {
        "tip": "Sinh dữ liệu sạch rồi tiêm lỗi cho bộ 16 nhãn",
        "long": "build_clean() + apply_errors(); tái tạo CSV giống hệt bản cũ.",
        "group": _F, "where": "scripts/make_data.py",
    },
    "data/labels.json": {
        "tip": "16 nhãn dev/regression, không phải test set",
        "long": "Dùng để kiểm hồi quy, không dùng để báo cáo độ chính xác cuối.",
        "group": _F, "where": "data/labels.json · tab 3",
    },
    "benchmark/results_*.json": {
        "tip": "Kết quả ablation từng arm; nguồn số liệu tab 3",
        "long": "Chứa P/R/F1, exact match, clean FP, localization, CI, McNemar.",
        "group": _F, "where": "benchmark/ · tab 3",
    },
    "knowledge/*.md": {
        "tip": "KB soạn tay từ Extended Report 2026 cho RAG",
        "long": "9 file: chỉ tiêu 17.8.1, bẫy ghép, đơn vị, revision, PII…",
        "group": _F, "where": "knowledge/",
    },
    "sdg_audit.json": {
        "tip": "File xuất cuối: issue, hàng gốc, người duyệt, metadata AI",
        "long": "Chỉ chứa trường tổng hợp; tải ở tab 4.",
        "group": _F, "where": "tab 4",
    },
    "source_a.csv": {
        "tip": "Bảng A mẫu, đơn vị % (0–100)",
        "long": "180 dòng, 20 tỉnh, các năm 2015–2023.",
        "group": _F, "where": "data/source_a.csv",
    },
    "source_b.csv": {
        "tip": "Bảng B mẫu, đơn vị tỉ lệ (0–1)",
        "long": "121 dòng, 19 tỉnh, độ phủ không đều — nguồn của nhiều cảnh báo demo.",
        "group": _F, "where": "data/source_b.csv",
    },
    # ------------------------------------------------------- Khoá cấu hình/UI
    "fuzzy": {
        "tip": "Ngưỡng khớp mờ tên địa phương (0.60–0.99)",
        "long": "Thấp quá thì ghép nhầm tỉnh; cao quá thì bỏ sót tên viết khác.",
        "group": _D, "where": "sidebar · qa/rules.py",
    },
    "unit_tol": {
        "tip": "Dung sai lệch đơn vị giữa hai nguồn (%)",
        "long": "Dùng cho R2: lệch hệ số 100/0.01 vượt dung sai thì báo lỗi đơn vị.",
        "group": _R, "where": "sidebar · qa/rules.py",
    },
    "joined_pairs": {
        "tip": "Số cặp (địa phương, kỳ) ghép được giữa hai nguồn",
        "long": "Là mẫu số thực tế của mọi so sánh chéo nguồn.",
        "group": _D, "where": "tab 1 · qa/rules.py",
    },
}

# Cụm từ hiện dạng chữ thường trong tài liệu → khoá glossary.
# Chỉ ~20 cụm để không gạch chân quá nhiều; mỗi block chỉ gắn lần đầu.
PLAIN_TERMS: dict[str, str] = {
    "precision": "precision",
    "recall": "recall",
    "exact match": "exact match",
    "clean fp": "clean FP",
    "localization": "localization",
    "bootstrap": "bootstrap CI",
    "mcnemar": "McNemar",
    "ablation": "ablation",
    "mutation": "mutation",
    "oracle": "oracle",
    "benchmark": "benchmark",
    "human eval": "human eval",
    "ground truth": "ground truth",
    "advisory": "advisory",
    "proposal": "proposal",
    "fallback": "fallback",
    "test set": "test set",
    "dev set": "dev set",
    "f1": "F1",
    "outlier": "outlier",
    "manifest": "manifest",
    "revision": "revision",
}

# Tiêu đề cột bảng trong tài liệu → giải thích khi hover tiêu đề.
HEADER_TIPS: dict[str, str] = {
    "Mức độ": "high / medium / low — dùng để ưu tiên duyệt",
    "Loại": "Loại lỗi do rule quyết định (Issue.type)",
    "Quy tắc": "Rule sinh ra cảnh báo, ví dụ R1–R9",
    "Nguồn": "A, B hay AB (cả hai) — nơi phát hiện lỗi",
    "Địa phương": "Tên và mã địa phương đã chuẩn hoá (geo_name/geo_code)",
    "Kỳ": "Năm của số liệu (period)",
    "Giải thích": "Câu thông báo chuẩn do qa/catalog.py render",
    "Bằng chứng": "File/test/kết quả chứng minh tiêu chí đó",
    "Kết quả demo": "Số liệu của bộ 16 nhãn, chỉ minh hoạ (n=1)",
    "Cách đo trong dự án": "Hàm và bộ dữ liệu dùng để đo tiêu chí này",
    "Code chính": "Hàm/file chịu trách nhiệm cho chức năng",
    "Đầu ra": "Dữ liệu mà chức năng tạo ra cho bước sau",
    "Hành vi": "Người dùng bấm/chọn gì và hệ thống làm gì",
    "Đơn vị": "Họ đơn vị: % (0–100) hoặc tỉ lệ (0–1)",
    "Thuộc tính": "Thông số mô tả bộ dữ liệu demo",
    "Bước": "Thứ tự thao tác trong kịch bản demo 5 phút",
    "Thao tác": "Việc người dùng làm trên giao diện",
    "Kết quả kỳ vọng": "Điều phải thấy nếu hệ thống chạy đúng",
    "Câu hỏi đánh giá": "Câu hỏi mà tiêu chí Responsible AI trả lời",
    "Hiển thị": "Nơi người dùng nhìn thấy kết quả đo",
    "Mã": "Mã chức năng F1–F4 dùng xuyên suốt tài liệu",
    "Câu hỏi": "Câu hỏi tóm tắt mà tài liệu trả lời",
    "Trả lời ngắn": "Câu trả lời một dòng, đọc là hiểu",
    "Lớp": "Một tầng trách nhiệm trong kiến trúc",
    "Trách nhiệm": "Việc tầng đó làm, không làm gì khác",
    "Khóa": "Tên biến lưu trong st.session_state",
    "Ý nghĩa": "Giải thích ngắn cho người đọc",
    "Khi nào reset": "Điều kiện làm giá trị đó bị xoá",
    "Chức năng": "Nhóm việc người dùng làm được",
    "Người dùng thấy gì": "Phần giao diện tương ứng",
    "Vị trí trên giao diện": "Nơi cần bấm/chọn trên màn hình",
    "Thuộc chức năng": "Chức năng F1–F4 mà vị trí đó phục vụ",
    "File": "Đường dẫn tệp trong repo",
    "Schema": "Tập cột của bảng dữ liệu",
    "Năm": "Khoảng kỳ có dữ liệu",
    "Số lượng": "Số cảnh báo thuộc nhóm đó trong bộ demo",
    "Ví dụ": "Một trường hợp cụ thể để đối chiếu",
    "Nhóm": "Nhóm thuật ngữ để lọc",
    "Mức": "Mức đánh giá, từ unit test tới human eval",
    "Công cụ": "Lệnh/hàm dùng để chạy mức đó",
    "type": "Mã loại lỗi dùng trong Issue.type",
    "Rule": "Mã quy tắc sinh ra lỗi đó",
    "Thuật ngữ": "Tên khoá/biến/thuật ngữ cần tra",
    "Định nghĩa": "Nghĩa đầy đủ, một tới hai câu",
    "Xuất hiện ở": "File hoặc tab nơi thuật ngữ đó được dùng",
}


def _lead(token: str) -> str:
    return re.split(r"[^A-Za-z0-9_./]", token.strip(), maxsplit=1)[0].rstrip(".")


def get(token: str) -> dict | None:
    """Tra glossary cho token trong backtick, chấp nhận biến thể.

    `geo_code=74` → geo_code, `catalog.render(...)` → catalog.render → qa/catalog.py.
    """
    token = token.strip()
    if token in TERMS:
        return TERMS[token]
    base = _lead(token)
    if not base:
        return None
    if base in TERMS:
        return TERMS[base]
    head = base.split(".")[0]
    for key in (f"qa/{head}.py", f"{head}.py"):
        if key in TERMS:
            return TERMS[key]
    return None


def help_text(token: str) -> str | None:
    """Chuỗi cho tham số help= của widget Streamlit."""
    entry = TERMS.get(token)
    return entry["tip"] if entry else None


def header_tip(column: str) -> str | None:
    """Giải thích cho tiêu đề cột bảng."""
    return HEADER_TIPS.get(column.strip())
