import importlib.util
import unittest

from samples.make_pdf import PLAN, make
from whopays import engine, pdf, search
from whopays.documents import Document


class Reading(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf is not installed")
    def test_pdf_keeps_pages(self):
        pages = pdf.read_pages(make(PLAN), pdf.parse)
        self.assertEqual(len(pages), 3)
        document = Document("up-1", "Plan", tuple(pages))
        self.assertTrue(engine.quote_is_real(document, engine.Quote(3, "include the police report number.")))
        self.assertIn("2.2", [c.section for c in document.clauses()])

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf is not installed")
    def test_too_many_pages_and_no_text(self):
        with self.assertRaisesRegex(pdf.Unreadable, "61 pages"):
            pdf.read_pages(make([["x"]] * 61), pdf.parse)
        with self.assertRaisesRegex(pdf.Unreadable, "Scanned"):
            pdf.read_pages(make([[""]]), pdf.parse)

    def test_split_words_are_joined(self):
        self.assertEqual(pdf.tidy("acci-\ndental  damage"), "accidental damage")


class Rows(unittest.TestCase):
    def test_ids_are_unique_and_nothing_is_dropped(self):
        long = "word " * 1000
        document = Document("up-1", "Plan", (f"1.1 {long}\n1.1 Same number again",))
        rows = search.rows_for(document)
        self.assertEqual(len({r["_id"] for r in rows}), len(rows))
        self.assertEqual(sum(r["text"].count("word") for r in rows), 1000)


if __name__ == "__main__":
    unittest.main()
