"""App settings, loaded from environment variables and the repo's .env file.

C# comparison: this is like binding appsettings.json to a typed options class with IOptions<T>.
Pydantic validates every value when the app starts, so a bad setting fails fast.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# src/askdocs/config.py -> parents[2] is backend/, parents[3] is the repo root.
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_REPO_ROOT = _BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Later files win. Missing files are ignored (e.g. in Docker, where real env vars are used).
        env_file=(_REPO_ROOT / ".env", _BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM (free tiers). The other provider is used as a fallback when the first one fails.
    # Default Groq: measured Dec 2026, Groq (gpt-oss-120b) answered in ~0.8 s, Gemini
    # Flash-Lite took 4-26 s on the free tier. Answer quality is compared in the evaluation.
    llm_provider: Literal["gemini", "groq"] = "groq"
    gemini_api_key: SecretStr | None = None
    # Free-tier limits are per model and per project. Measured from 429 responses (Dec 2026):
    # gemini-3.8-flash allows only 5 requests/minute and 20 requests/day, too few for a public
    # demo, so the default is Flash-Lite. Set GEMINI_MODEL=gemini-3.8-flash for higher quality.
    gemini_model: str = "gemini-3.5-flash-lite"
    # "low" = no hidden reasoning tokens: much faster answers for simple grounded Q&A.
    gemini_thinking_level: Literal["low", "medium", "high"] = "low"
    # Helper steps (route, rewrite, grounding check) use a different model: quotas are per
    # model, so splitting the work roughly doubles the requests we can make.
    gemini_fast_model: str = "gemini-3.1-flash-lite"
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"
    groq_fast_model: str = "openai/gpt-oss-20b"

    # Embeddings
    embedding_provider: Literal["fastembed", "gemini"] = "fastembed"
    # Where downloaded embedding models are kept (default: backend/.cache/models).
    models_cache_dir: Path = _BACKEND_DIR / ".cache" / "models"

    # Database. asyncpg is the async Postgres driver.
    database_url: str = "postgresql+asyncpg://askdocs:askdocs@127.0.0.1:5432/askdocs"

    # Uploads and limits
    upload_dir: Path = _BACKEND_DIR / ".data" / "uploads"
    # Original PDFs, kept for the retention period so the viewer can show the real page.
    pdf_dir: Path = _BACKEND_DIR / ".data" / "pdfs"
    # Sample files for the "Try sample files" button (fictional company, committed to the repo).
    demo_dir: Path = _BACKEND_DIR / "demo"
    max_upload_mb: int = 10
    max_pdf_pages: int = 300
    max_table_rows: int = 200_000
    # Uploaded files and their chunks/tables are deleted after this many hours (0 = never).
    retention_hours: int = 24

    # Tables (CSV / Excel) live in one DuckDB file per session.
    tables_dir: Path = _BACKEND_DIR / ".data" / "tables"
    sql_timeout_seconds: float = 5.0
    sql_max_rows: int = 200

    # Retrieval and chat
    retrieval_k: int = 5
    chat_history_messages: int = 6
    # Ask the model to check the answer against the sources (one extra LLM call per answer).
    grounding_check: bool = True

    # API
    cors_origins: list[str] = ["http://localhost:3000"]

    # Tracing
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "https://cloud.langfuse.com"


@lru_cache
def get_settings() -> Settings:
    """One shared Settings object (like a singleton registered in DI)."""
    return Settings()
