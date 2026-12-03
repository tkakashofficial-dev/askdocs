"""Clean raw PDF text before chunking."""

import re
import unicodedata


def clean_text(text: str) -> str:
    # Postgres TEXT columns cannot store NUL characters.
    text = text.replace("\x00", "")
    # NFKC turns look-alike characters into plain ones, e.g. the ligature "ﬁ" -> "fi".
    text = unicodedata.normalize("NFKC", text)
    # Join words split across lines: "employ-\nment" -> "employment".
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    # Collapse runs of spaces/tabs, trim spaces around line breaks, keep at most one blank line.
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
