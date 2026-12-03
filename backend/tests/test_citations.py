from askdocs.rag.citations import check_citations, is_refusal
from askdocs.rag.prompting import REFUSAL


def test_valid_and_invalid_citations_are_separated() -> None:
    check = check_citations("Leave is 30 days [1][2]. Overtime is 125% [2]. See also [9].", 3)
    assert check.cited == [1, 2]
    assert check.invalid == [9]
    assert check.refused is False


def test_refusal_is_detected_even_with_small_changes() -> None:
    assert is_refusal(REFUSAL)
    assert is_refusal("i could not find this in your files")
    assert not is_refusal("Annual leave is 30 days [1].")
    assert check_citations(REFUSAL, 5).refused is True
