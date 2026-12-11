"""Kiểm thử tab tài liệu: parse đủ nội dung, tooltip an toàn, glossary đủ trường."""

from __future__ import annotations

import re
import unittest

from qa import doc_ui, glossary

_PATHISH = re.compile(r"^[\w./-]+\.(py|json|md|csv)$")


class ParseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = doc_ui.doc_text()
        cls.doc = doc_ui.parse(cls.text)

    def test_doc_readable(self):
        self.assertTrue(self.text, "không đọc được docs/HE_THONG_VA_DANH_GIA_RAI.md")
        self.assertIn("Responsible AI", self.doc["title"])

    def test_all_sections_parsed(self):
        headings = [line[3:].strip() for line in self.text.splitlines()
                    if line.startswith("## ")]
        self.assertGreaterEqual(len(headings), 7)
        self.assertEqual([s["title"] for s in self.doc["sections"]], headings)

    def test_every_section_has_blocks(self):
        for section in self.doc["sections"]:
            self.assertTrue(doc_ui.blocks(section["lines"]), section["title"])

    def test_every_mermaid_and_table_parsed(self):
        mermaid = tables = 0
        for section in self.doc["sections"]:
            for kind, payload in doc_ui.blocks(section["lines"]):
                if kind == "code":
                    mermaid += payload[0] == "mermaid"
                elif kind == "table":
                    tables += 1
        self.assertEqual(mermaid, self.text.count("```mermaid"))
        self.assertEqual(tables, 13)

    def test_text_lines_survive(self):
        """Không dòng chữ nào bị parser nuốt mất."""
        for section in self.doc["sections"]:
            hay = []
            for kind, payload in doc_ui.blocks(section["lines"]):
                if kind == "text":
                    hay.append(payload)
                elif kind == "code":
                    hay.append(payload[1])
            joined = "\n".join(hay)
            for line in section["lines"]:
                stripped = line.strip()
                if (not stripped or stripped == "---" or stripped.startswith("|")
                        or stripped.startswith("```")):
                    continue
                self.assertIn(stripped, joined, section["title"])

    def test_short_titles_are_unique(self):
        labels = [doc_ui.short_title(s["title"]) for s in self.doc["sections"]]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertEqual(doc_ui.short_title("4. Demo “hai bảng”"), "Demo")

    def test_full_markdown_has_glossary_appendix(self):
        text = doc_ui.full_markdown()
        self.assertIn("## 8. Thuật ngữ", text)
        self.assertIn("message_key", text)
        self.assertGreater(len(text), len(self.text))


class TooltipTests(unittest.TestCase):
    def test_html_is_escaped(self):
        out = doc_ui.tipify("<script>alert(1)</script> `qa/rules.py`")
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertIn('class="qa-tip"', out)

    def test_unknown_token_stays_plain_code(self):
        self.assertIn("<code>khong_ton_tai_xyz</code>",
                      doc_ui.tipify("`khong_ton_tai_xyz`"))

    def test_plain_term_linked_once_per_block(self):
        out = doc_ui.tipify("precision rồi precision nữa")
        self.assertEqual(out.count('class="qa-tip"'), 1)

    def test_markdown_kept_for_text_block(self):
        self.assertIn("**đậm**", doc_ui.tipify("**đậm**"))


class GlossaryTests(unittest.TestCase):
    def test_every_term_complete(self):
        for term, entry in glossary.TERMS.items():
            self.assertIn(entry["group"], glossary.GROUPS, term)
            self.assertTrue(entry["tip"], term)
            self.assertLessEqual(len(entry["tip"]), 120, term)
            self.assertTrue(entry["long"], term)
            self.assertTrue(entry["where"], term)

    def test_plain_terms_resolve(self):
        for phrase, key in glossary.PLAIN_TERMS.items():
            self.assertIn(key, glossary.TERMS, phrase)

    def test_header_tips_are_strings(self):
        for column, tip in glossary.HEADER_TIPS.items():
            self.assertTrue(column and tip)

    def test_where_points_to_existing_file(self):
        root = doc_ui.DOC_PATH.parent.parent
        for term, entry in glossary.TERMS.items():
            token = entry["where"].split("·")[0].strip().split("::")[0]
            if _PATHISH.match(token):
                self.assertTrue((root / token).exists(), f"{term} -> {token}")


if __name__ == "__main__":
    unittest.main()
