"""App settings, loaded from environment variables and the repo's .env file.

C# comparison: this is like binding appsettings.json to a typed options class with IOptions<T>.
Pydantic validates every value when the app starts, so a bad setting fails fast.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import SecretStr, field_validator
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

    # Embeddings. "gemini" uses Google's embedding API cut to 384 numbers (same vector column).
    # "cloudflare" runs the same bge-small model on Cloudflare Workers AI, so the server holds no
    # model (that is how the public demo fits a free 512 MB server).
    # Changing the provider needs a fresh database: vectors from two models cannot be compared.
    embedding_provider: Literal["fastembed", "gemini", "cloudflare"] = "fastembed"
    gemini_embedding_model: str = "gemini-embedding-2"

    # Cloudflare Workers AI (EMBEDDING_PROVIDER / RERANK_PROVIDER = cloudflare). Free plan:
    # 10,000 "neurons" a day; one question uses about 1-2, a 38-page PDF about 90.
    cloudflare_account_id: str | None = None
    cloudflare_api_token: SecretStr | None = None
    cloudflare_api_base: str = "https://api.cloudflare.com/client/v4"
    cloudflare_embedding_model: str = "@cf/baai/bge-small-en-v1.5"
    cloudflare_rerank_model: str = "@cf/baai/bge-reranker-base"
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
    # PDF parser (see ingestion/pdf_parser.py set_layout). True: layout model, best quality.
    # False: plain parser, about 6x less CPU, for the 0.1-CPU free host.
    pdf_layout: bool = True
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
    # Cross-encoder reranking of the search hits (see retrieval/rerank.py). Measured in
    # eval/retrieval_eval.py: with 200-token chunks, MRR@5 went from 0.73 to 0.95.
    rerank: bool = True
    # "local": rerank_model on this machine's CPU. "cloudflare": cloudflare_rerank_model on
    # Workers AI (no model in memory; used by the public demo).
    rerank_provider: Literal["local", "cloudflare"] = "local"
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    rerank_candidates: int = 20

    # API
    cors_origins: list[str] = ["http://localhost:3000"]
    # Guardrails for the public demo (per client IP, in memory; see api/limits.py).
    rate_limit_enabled: bool = True
    rate_limit_chat: str = "10/minute"
    rate_limit_upload: str = "30/hour"
    # All visitors together; protects the free LLM quota (Groq: 1,000 requests/day per model,
    # and one question makes 2-6 requests). 0 = no cap.
    daily_question_cap: int = 300

    # Tracing
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "https://cloud.langfuse.com"

    @field_validator("database_url")
    @classmethod
    def _asyncpg_url(cls, value: str) -> str:
        return normalise_database_url(value)


def normalise_database_url(url: str) -> str:
    """Accept a connection string as the host shows it, e.g. Neon's
    postgresql://user:pw@ep-x-pooler.region.aws.neon.tech/db?sslmode=require&channel_binding=require

    - asyncpg needs the scheme postgresql+asyncpg, calls sslmode "ssl" and has no channel_binding.
    - Neon's "-pooler" host runs PgBouncer in transaction mode, which breaks asyncpg's prepared
      statements. One server process with its own small pool does not need it: use the direct host.
    """
    parts = urlsplit(url)
    scheme = "postgresql+asyncpg" if parts.scheme in ("postgres", "postgresql") else parts.scheme
    query = [
        ("ssl" if key == "sslmode" else key, value)
        for key, value in parse_qsl(parts.query)
        if key != "channel_binding"
    ]
    user, at, host = parts.netloc.rpartition("@")
    netloc = f"{user}{at}{host.replace('-pooler.', '.')}"
    return urlunsplit((scheme, netloc, parts.path, urlencode(query), parts.fragment))


@lru_cache
def get_settings() -> Settings:
    """One shared Settings object (like a singleton registered in DI)."""
    return Settings()
