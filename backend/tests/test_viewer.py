"""Page previews: render a page and find a passage's position on it."""

from pathlib import Path

from askdocs.viewer import _phrases, find_highlights, render_page
from tests.helpers import make_pdf


def test_phrases_drop_markdown_and_short_fragments() -> None:
    text = "## **Annual leave**\n\nEmployees get 30 days of leave. Ok.\n| a | b |"
    # Headings stay (12+ characters); "Ok." and the table row "a b" are too short to search for.
    assert _phrases(text) == ["Annual leave", "Employees get 30 days of leave."]


def test_highlight_is_found_on_the_right_page_only(tmp_path: Path) -> None:
    pdf = make_pdf(
        tmp_path / "law.pdf",
        ["Article 1. Annual leave is 30 days per year.", "Article 2. Probation is six months."],
    )
    passage = "**Article 2.** Probation is six months."

    assert find_highlights(pdf, 1, passage) == []
    boxes = find_highlights(pdf, 2, passage)
    assert boxes
    x0, y0, x1, y1 = boxes[0]
    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1


def test_render_page_returns_a_png(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "one.pdf", ["Hello"])
    assert render_page(pdf, 1).startswith(b"\x89PNG")


def test_focus_marks_only_the_sentence_the_answer_used(tmp_path: Path) -> None:
    text = (
        "The working week is 40 hours. Employees receive 25 days of paid annual leave. "
        "Laptops are returned within 5 working days."
    )
    pdf = make_pdf(tmp_path / "handbook.pdf", [text])
    everything = find_highlights(pdf, 1, text)
    focused = find_highlights(pdf, 1, text, focus="Employees get 25 days of annual leave [1].")
    leave_line = find_highlights(pdf, 1, "Employees receive 25 days of paid annual leave.")

    assert 0 < len(focused) < len(everything)
    assert set(focused) <= set(everything)
    assert set(focused) & set(leave_line)
