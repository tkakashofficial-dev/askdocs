import pytest
from pydantic import SecretStr

from askdocs.config import Settings
from askdocs.llm import (
    OVERLOADED_MESSAGE,
    RATE_LIMIT_MESSAGE,
    LLMNotConfiguredError,
    build_llm,
    is_overloaded_error,
    is_rate_limit_error,
    structured_options,
    user_facing_error,
)


def settings(**values: object) -> Settings:
    return Settings(_env_file=None, **values)  # type: ignore[call-arg, arg-type]


def test_no_api_key_raises_a_clear_error() -> None:
    with pytest.raises(LLMNotConfiguredError, match="GEMINI_API_KEY"):
        build_llm(settings())


def test_primary_provider_comes_first_with_the_other_as_fallback() -> None:
    keys = {"gemini_api_key": SecretStr("g-key"), "groq_api_key": SecretStr("q-key")}
    gemini_first = build_llm(settings(llm_provider="gemini", **keys))
    assert [type(m).__name__ for m in gemini_first.models] == [
        "ChatGoogleGenerativeAI",
        "ChatGroq",
    ]
    assert [type(m).__name__ for m in build_llm(settings(llm_provider="groq", **keys)).models] == [
        "ChatGroq",
        "ChatGoogleGenerativeAI",
    ]


def test_single_provider_has_no_fallback() -> None:
    llm = build_llm(settings(llm_provider="groq", groq_api_key=SecretStr("q-key")))
    assert [type(m).__name__ for m in llm.models] == ["ChatGroq"]


def test_groq_uses_json_schema_for_typed_output_and_gemini_the_default() -> None:
    keys = {"gemini_api_key": SecretStr("g-key"), "groq_api_key": SecretStr("q-key")}
    gemini, groq = build_llm(settings(llm_provider="gemini", **keys)).models
    assert structured_options(gemini) == {}
    assert structured_options(groq) == {"method": "json_schema"}


class FakeApiError(Exception):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def test_rate_limit_errors_are_recognised() -> None:
    assert is_rate_limit_error(FakeApiError("Too Many Requests", status_code=429))
    assert is_rate_limit_error(Exception("429 RESOURCE_EXHAUSTED: quota exceeded"))
    assert not is_rate_limit_error(Exception("500 internal error"))
    assert user_facing_error(FakeApiError("x", 429)) == RATE_LIMIT_MESSAGE


def test_overloaded_errors_get_their_own_message() -> None:
    error = Exception("503 UNAVAILABLE: This model is currently experiencing high demand")
    assert is_overloaded_error(error)
    assert user_facing_error(error) == OVERLOADED_MESSAGE
    assert user_facing_error(Exception("something else")) != OVERLOADED_MESSAGE
