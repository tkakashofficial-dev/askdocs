from pathlib import Path

from askdocs.ingestion.pdf_parser import parse_pdf, set_layout
from tests.helpers import make_pdf


def test_parses_each_page_with_its_number(tmp_path: Path) -> None:
    pdf = make_pdf(
        tmp_path / "law.pdf",
        ["Article 1. Annual leave is 30 days.", "Article 2. Probation is six months."],
    )

    pages = parse_pdf(pdf)

    assert [p.page_number for p in pages] == [1, 2]
    assert "Annual leave is 30 days" in pages[0].text
    assert "Probation is six months" in pages[1].text


def test_plain_parser_keeps_page_numbers(tmp_path: Path) -> None:
    # PDF_LAYOUT=false (small free host): the plain parser names the page key differently.
    pdf = make_pdf(
        tmp_path / "law.pdf",
        ["Article 1. Annual leave is 30 days.", "Article 2. Probation is six months."],
    )

    set_layout(False)
    try:
        pages = parse_pdf(pdf)
    finally:
        set_layout(True)

    assert [p.page_number for p in pages] == [1, 2]
    assert "Annual leave is 30 days" in pages[0].text
    assert "Probation is six months" in pages[1].text
