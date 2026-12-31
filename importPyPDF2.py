import re
from collections import defaultdict
from itertools import count
from pathlib import Path

import pdfplumber
import PyPDF2


def extract_text_from_page(pdf_path, page_number):
    with pdfplumber.open(pdf_path) as pdf:
        return pdf.pages[page_number].extract_text()


def find_name_and_employee_number(text):
    # 空欄の後で次の行の項目を氏名や番号として読まない。
    name_match = re.search(r'氏名[:：][^\S\r\n]*(\S+)', text)
    emp_number_match = re.search(r'従業員番号[:：][^\S\r\n]*(\d+)(?!\S)', text)

    name = name_match.group(1) if name_match else None
    employee_number = emp_number_match.group(1) if emp_number_match else None
    return name, employee_number


def save_page(writer, output_dir, stem, numbers):
    for number in numbers:
        suffix = "" if number == 1 else f" ({number})"
        path = output_dir / f"{stem}{suffix}.pdf"
        try:
            # 存在確認と作成を分けると、同時実行時に他の出力を上書きする。
            output = path.open("xb")
        except FileExistsError:
            continue

        try:
            with output:
                writer.write(output)
        except BaseException:
            # 作成済みの別ファイルには触れず、今回の書きかけだけを除く。
            path.unlink(missing_ok=True)
            raise
        return path


def split_pdf(input_pdf_path, output_dir):
    pdf_reader = PyPDF2.PdfReader(str(input_pdf_path))
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    numbers = defaultdict(lambda: count(1))

    for i, page in enumerate(pdf_reader.pages):
        text = extract_text_from_page(input_pdf_path, i)
        name, employee_number = find_name_and_employee_number(text)

        if name and employee_number and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
            stem = f"{employee_number}_{name}"
        else:
            stem = f"page_{i + 1}"
            print(f"要確認: {i + 1}ページ目の氏名か従業員番号を確認してください。")

        writer = PyPDF2.PdfWriter()
        writer.add_page(page)
        path = save_page(writer, output_dir, stem, numbers[stem])
        print(f"Saved page {i + 1} as {path.name}")


if __name__ == "__main__":
    split_pdf("input.pdf", "output_pages")
