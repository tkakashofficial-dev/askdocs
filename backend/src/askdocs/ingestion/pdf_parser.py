"""Read a PDF page by page as Markdown, keeping the page number of every page."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf4llm  # type: ignore[import-untyped]


@dataclass(frozen=True, slots=True)
class PageText:
    """The text of one PDF page. page_number is 1-based, as people count pages."""

    page_number: int
    text: str


def parse_pdf(path: Path) -> list[PageText]:
    """Parse a PDF into one PageText per page.

    - header/footer=True keeps text the layout model labels as page header/footer. Its labels can be
      wrong (a page with one short line was labelled "page-footer" in a test), and losing real
      content is worse than a little repeated header text. The evaluation decides if this changes.
    - use_ocr=False: scanned PDFs (images only) are not supported yet; they produce no text.
    """
    pages: list[dict[str, Any]] = pymupdf4llm.to_markdown(
        str(path),
        page_chunks=True,
        header=True,
        footer=True,
        use_ocr=False,
        show_progress=False,
    )
    return [
        PageText(page_number=int(page["metadata"]["page_number"]), text=str(page["text"]))
        for page in pages
    ]
