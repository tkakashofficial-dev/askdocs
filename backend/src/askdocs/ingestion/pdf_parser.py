"""Read a PDF page by page as Markdown, keeping the page number of every page."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf4llm  # type: ignore[import-untyped]

# pymupdf4llm keeps the parser choice in a global, so it is set for the whole process.
_layout = True  # pymupdf4llm's default when pymupdf-layout is installed (a dependency)


@dataclass(frozen=True, slots=True)
class PageText:
    """The text of one PDF page. page_number is 1-based, as people count pages."""

    page_number: int
    text: str


def set_layout(enabled: bool) -> None:
    """Choose the PDF parser for the whole process (call once at startup, before any parsing).

    - True: pymupdf4llm's layout model. Better headings and tables, but CPU heavy: about 58
      CPU-seconds for the 38-page sample law on the dev PC.
    - False: the plain text parser. About 10 CPU-seconds for the same PDF, for small free hosts
      (0.1 CPU). eval/retrieval_eval.py measures how much retrieval quality this costs.
    """
    global _layout
    pymupdf4llm.use_layout(enabled)
    _layout = enabled


def parse_pdf(path: Path) -> list[PageText]:
    """Parse a PDF into one PageText per page.

    Layout mode only (the plain parser ignores these options and warns):
    - header/footer=True keeps text the layout model labels as page header/footer. Its labels can be
      wrong (a page with one short line was labelled "page-footer" in a test), and losing real
      content is worse than a little repeated header text. The evaluation decides if this changes.
    - use_ocr=False: scanned PDFs (images only) are not supported yet; they produce no text.
    """
    options: dict[str, Any] = {"page_chunks": True, "show_progress": False}
    if _layout:
        options |= {"header": True, "footer": True, "use_ocr": False}
    pages: list[dict[str, Any]] = pymupdf4llm.to_markdown(str(path), **options)
    return [PageText(page_number=_page_number(page), text=str(page["text"])) for page in pages]


def _page_number(page: dict[str, Any]) -> int:
    # The layout parser calls it "page_number", the plain parser "page" (both 1-based).
    metadata = page["metadata"]
    return int(metadata["page_number"] if "page_number" in metadata else metadata["page"])
