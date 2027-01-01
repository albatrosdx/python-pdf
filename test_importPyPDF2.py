import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from itertools import count, product
from pathlib import Path
from tempfile import TemporaryDirectory

import pdfplumber
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas

from importPyPDF2 import save_page, split_pdf


# 合成した氏名と番号、期待する出力名の先頭部分。CはAと同じ番号、Bと同じ氏名。
CASES = {
    "A": ("ALPHA", "101", "101_ALPHA"),
    "B": ("BETA", "202", "202_BETA"),
    "C": ("BETA", "101", "101_BETA"),
    "N": ("ALPHA", None, None),
    "I": (None, "202", None),
    "M": (None, None, None),
}


def create_input(path, rows):
    canvas = Canvas(str(path))
    for page, (name, number) in enumerate(rows, start=1):
        canvas.setFont("HeiseiMin-W3", 13)
        if name is not None:
            canvas.drawString(50, 735, "氏名: " + name)
        if number is not None:
            canvas.drawString(50, 695, "従業員番号: " + number)
        canvas.setFont("Helvetica", 13)
        canvas.drawString(50, 650, f"MARK{page}")
        canvas.showPage()
    canvas.save()


class SplitPdfTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pdfmetrics.registerFont(UnicodeCIDFont("HeiseiMin-W3"))

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "input.pdf"

    def assert_page(self, path, page):
        with pdfplumber.open(path) as pdf:
            self.assertEqual(len(pdf.pages), 1)
            self.assertEqual(pdf.pages[0].extract_text().splitlines()[-1], f"MARK{page}")

    def test_all_258_sequences_preserve_every_page_once(self):
        for length in (1, 2, 3):
            for keys in product(CASES, repeat=length):
                with self.subTest(keys=keys):
                    output = self.root / "".join(keys)
                    create_input(self.source, [CASES[key][:2] for key in keys])
                    with redirect_stdout(StringIO()) as log:
                        split_pdf(self.source, output)
                    expected = {}
                    for i, key in enumerate(keys, start=1):
                        stem = CASES[key][2] or f"page_{i}"
                        occurrence = keys[:i].count(key)
                        if CASES[key][2] and occurrence > 1:
                            stem += f" ({occurrence})"
                        expected[stem + ".pdf"] = i

                    self.assertEqual({p.name for p in output.iterdir()}, set(expected))
                    for filename, page in expected.items():
                        self.assert_page(output / filename, page)
                    self.assertEqual(log.getvalue().count("要確認"), sum(k in "NIM" for k in keys))

    def test_existing_files_and_previous_run_untouched(self):
        output = self.root / "output_pages"
        output.mkdir()
        existing = ["101_ALPHA.pdf", "101_ALPHA (2).pdf", "page_2.pdf"]
        for name in existing:
            (output / name).write_bytes(b"keep")
        create_input(self.source, [("ALPHA", "101"), (None, None)])
        with redirect_stdout(StringIO()):
            split_pdf(self.source, output)
            first = {p.name: p.read_bytes() for p in output.iterdir()}
            split_pdf(self.source, output)
        for name in existing:
            self.assertEqual(first[name], b"keep")
        self.assertEqual(len(list(output.iterdir())), 7)
        for name, data in first.items():
            self.assertEqual((output / name).read_bytes(), data)
        for run in (2, 3):
            self.assert_page(output / f"101_ALPHA ({run + 1}).pdf", 1)
            self.assert_page(output / f"page_2 ({run}).pdf", 2)

    def test_empty_fields_and_path_characters_require_review(self):
        rows = [("", "101"), ("ALPHA", ""), ("A/B", "1"), ("A\\B", "2"), ("A:B", "3")]
        create_input(self.source, rows)
        output = self.root / "output_pages"
        with redirect_stdout(StringIO()) as log:
            split_pdf(self.source, output)
        self.assertEqual(log.getvalue().count("要確認"), len(rows))
        for page in range(1, len(rows) + 1):
            self.assert_page(output / f"page_{page}.pdf", page)

    def test_concurrent_creators_preserve_each_other(self):
        def write_one(i):
            class Writer:
                def write(self, file):
                    file.write(bytes([i]))

            return save_page(Writer(), self.root, "101_ALPHA", count(1))

        with ThreadPoolExecutor(max_workers=4) as pool:
            paths = list(pool.map(write_one, range(8)))
        self.assertEqual(len(set(paths)), 8)
        self.assertEqual([p.read_bytes() for p in paths], [bytes([i]) for i in range(8)])

    def test_writer_failure_cleans_up_only_its_own_partial_file(self):
        class BrokenWriter:
            def write(self, file):
                file.write(b"partial")
                raise OSError("write failed")

        existing = self.root / "101_ALPHA.pdf"
        existing.write_bytes(b"keep")
        with self.assertRaisesRegex(OSError, "write failed"):
            save_page(BrokenWriter(), self.root, "101_ALPHA", count(1))
        self.assertEqual(list(self.root.iterdir()), [existing])
        self.assertEqual(existing.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
