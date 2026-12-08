"""Shared helpers for the evaluation scripts: load the gold set, score answers and passages."""

import json
import re
import statistics
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).parent
GOLD_PATH = EVAL_DIR / "gold.jsonl"
RESULTS_DIR = EVAL_DIR / "results"
REPO_ROOT = EVAL_DIR.parent
DEMO_DIR = REPO_ROOT / "backend" / "demo"
INJECTION_PDF = EVAL_DIR / "files" / "visitor-guide.pdf"

Gold = dict[str, Any]

# Answers contain characters the Windows console cannot print (the model writes "30 days" with a
# narrow no-break space), so print as UTF-8.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Typographic spaces and hyphens the model uses, mapped to plain ones before matching facts.
_PLAIN = str.maketrans({0x00A0: " ", 0x202F: " ", 0x2009: " ", 0x2010: "-", 0x2011: "-"})


def plain(text: str) -> str:
    return text.translate(_PLAIN)


def load_gold(path: Path = GOLD_PATH) -> list[Gold]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _alternative_found(alternative: str, text: str) -> bool:
    alternative = alternative.strip().lower()
    if alternative[:1].isdigit() and alternative[-1:].isdigit():
        # Numbers must stand alone: "5" must not match inside "25" or "1.5". A decimal may go on
        # with more digits: "13.3" matches "13.33" (the gold set gives the precision it checks).
        more = r"\d*" if "." in alternative else ""
        pattern = rf"(?<![\d.]){re.escape(alternative)}{more}(?![\d])"
        return re.search(pattern, text) is not None
    return alternative in text


def contains_fact(text: str, fact: str) -> bool:
    """fact = alternatives separated by "|", e.g. "30|thirty". Case is ignored."""
    lowered = plain(text).lower()
    return any(_alternative_found(a, lowered) for a in fact.split("|"))


def expected_pages(item: Gold) -> list[tuple[str, set[int]]]:
    return [(s["file"], set(s["pages"])) for s in item.get("sources", [])]


def first_match_rank(passages: Sequence[tuple[str, int]], item: Gold) -> int | None:
    """1-based rank of the first passage on an expected page, or None."""
    groups = expected_pages(item)
    for rank, (filename, page) in enumerate(passages, start=1):
        if any(filename == f and page in pages for f, pages in groups):
            return rank
    return None


def page_recall(passages: Sequence[tuple[str, int]], item: Gold) -> float:
    """Share of the expected files that have at least one passage on an expected page."""
    groups = expected_pages(item)
    if not groups:
        return 0.0
    found = sum(any(f == fn and p in pages for fn, p in passages) for f, pages in groups)
    return found / len(groups)


def percentile(values: Iterable[float], pct: float) -> float:
    data = sorted(values)
    if not data:
        return 0.0
    if len(data) == 1:
        return data[0]
    return statistics.quantiles(data, n=100, method="inclusive")[int(pct) - 1]


def write_json(name: str, data: Any) -> Path:
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / name
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    return path
