from askdocs.ingestion.cleaning import clean_text


def test_joins_hyphenated_line_breaks() -> None:
    assert clean_text("employ-\nment contract") == "employment contract"


def test_collapses_spaces_and_blank_lines() -> None:
    assert clean_text("a   b\t c\n\n\n\nd  \n  e") == "a b c\n\nd\ne"


def test_removes_nul_and_normalizes_ligatures() -> None:
    assert clean_text("pro\x00ﬁt") == "profit"
