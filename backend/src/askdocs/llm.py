"""Chat model setup: Gemini (default) and Groq (backup), both free tiers.

`primary.with_fallbacks([backup])` is LangChain's built-in failover: if the first model raises
(for example a 429 "quota exceeded"), the same request is sent to the next one.
"""

from typing import Any

from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq

from askdocs.config import Settings

ChatModel = Runnable[LanguageModelInput, Any]

RATE_LIMIT_MESSAGE = (
    "The free AI quota is used up for the moment. Please wait a minute and try again."
)
OVERLOADED_MESSAGE = "The AI service is very busy right now. Please try again in a moment."
GENERIC_LLM_ERROR = "The AI model could not answer right now. Please try again."


class LLMNotConfiguredError(RuntimeError):
    pass


def _gemini(settings: Settings) -> BaseChatModel | None:
    if not settings.gemini_api_key or not settings.gemini_api_key.get_secret_value():
        return None
    # No temperature: Gemini 3.x Flash models use fixed sampling settings.
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        api_key=settings.gemini_api_key,
        thinking_level=settings.gemini_thinking_level,
        max_retries=2,
    )


def _groq(settings: Settings) -> BaseChatModel | None:
    if not settings.groq_api_key or not settings.groq_api_key.get_secret_value():
        return None
    return ChatGroq(
        model=settings.groq_model, api_key=settings.groq_api_key, temperature=0, max_retries=1
    )


def build_chat_model(settings: Settings) -> ChatModel:
    builders = {"gemini": _gemini, "groq": _groq}
    order = [settings.llm_provider, *(name for name in builders if name != settings.llm_provider)]
    models = [model for name in order if (model := builders[name](settings)) is not None]
    if not models:
        raise LLMNotConfiguredError("Set GEMINI_API_KEY or GROQ_API_KEY in .env")
    primary, *backups = models
    return primary.with_fallbacks(backups) if backups else primary


def is_rate_limit_error(exc: BaseException) -> bool:
    """True for 429 / quota errors from any provider (they use different exception classes)."""
    for attr in ("status_code", "code", "status"):
        if getattr(exc, attr, None) in (429, "429", "RESOURCE_EXHAUSTED"):
            return True
    text = str(exc).lower()
    return "429" in text or "resource_exhausted" in text or "rate limit" in text


def is_overloaded_error(exc: BaseException) -> bool:
    """True for 503 "model is experiencing high demand" (seen on the Gemini free tier)."""
    for attr in ("status_code", "code", "status"):
        if getattr(exc, attr, None) in (503, "503", "UNAVAILABLE"):
            return True
    text = str(exc).lower()
    return "503" in text or "unavailable" in text or "high demand" in text


def user_facing_error(exc: BaseException) -> str:
    if is_rate_limit_error(exc):
        return RATE_LIMIT_MESSAGE
    if is_overloaded_error(exc):
        return OVERLOADED_MESSAGE
    return GENERIC_LLM_ERROR
