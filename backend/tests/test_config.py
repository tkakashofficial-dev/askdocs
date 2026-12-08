"""Settings load from environment variables, and secrets stay hidden."""

import pytest

from askdocs.config import Settings


def test_env_vars_override_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@db:5432/x")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.llm_provider == "gemini"
    assert settings.database_url == "postgresql+asyncpg://u:p@db:5432/x"


def test_secret_is_not_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-key")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.gemini_api_key is not None
    assert "super-secret-key" not in repr(settings)
    assert settings.gemini_api_key.get_secret_value() == "super-secret-key"


def test_invalid_provider_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "not-a-provider")

    with pytest.raises(ValueError, match="llm_provider"):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_neon_connection_string_is_converted_for_asyncpg() -> None:
    from askdocs.config import normalise_database_url

    neon = (
        "postgresql://app:pw@ep-cool-dew-123-pooler.eu-central-1.aws.neon.tech/askdocs"
        "?sslmode=require&channel_binding=require"
    )
    assert normalise_database_url(neon) == (
        "postgresql+asyncpg://app:pw@ep-cool-dew-123.eu-central-1.aws.neon.tech/askdocs?ssl=require"
    )
    local = "postgresql+asyncpg://askdocs:askdocs@127.0.0.1:5432/askdocs"
    assert normalise_database_url(local) == local
