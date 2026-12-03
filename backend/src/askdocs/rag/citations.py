"""Check the citations in an answer against the sources that were actually retrieved."""

import re
from dataclasses import dataclass

from askdocs.rag.prompting import REFUSAL

_CITATION = re.compile(r"\[(\d{1,3})\]")


@dataclass(frozen=True, slots=True)
class CitationCheck:
    cited: list[int]  # valid source numbers used in the answer, sorted
    invalid: list[int]  # numbers that point to no retrieved source (a hallucinated citation)
    refused: bool


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z ]", "", text.lower()).strip()


def is_refusal(answer: str) -> bool:
    return _normalize(answer).startswith(_normalize(REFUSAL))


def check_citations(answer: str, source_count: int) -> CitationCheck:
    numbers = {int(n) for n in _CITATION.findall(answer)}
    return CitationCheck(
        cited=sorted(n for n in numbers if 1 <= n <= source_count),
        invalid=sorted(n for n in numbers if not 1 <= n <= source_count),
        refused=is_refusal(answer),
    )
