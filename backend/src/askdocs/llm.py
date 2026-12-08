"""Chat models: Groq (default) and Gemini (backup), both free tiers. LLM_PROVIDER picks the order.

The rest of the app talks to the small `LLM` interface below, not to LangChain directly:
- stream_text(): stream an answer token by token
- structured(): get a validated Pydantic object back (router decision, grounding verdict, SQL)
- call_tools(): one agent turn: the model may ask for tool calls (AIMessage.tool_calls)
Tests plug in a fake LLM with the same three methods.

Failover: LangChain's `with_fallbacks` sends the same request to the next model if the first
raises (for example 429 quota exceeded or 503 high demand).
"""

from collections.abc import AsyncIterator, Sequence
from typing import Any, Protocol, TypeVar, cast

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from pydantic import BaseModel

from askdocs.config import Settings

T = TypeVar("T", bound=BaseModel)

RATE_LIMIT_MESSAGE = (
    "The free AI quota is used up for the moment. Please wait a minute and try again."
)
OVERLOADED_MESSAGE = "The AI service is very busy right now. Please try again in a moment."
GENERIC_LLM_ERROR = "The AI model could not answer right now. Please try again."

# Seconds per model call. Without a limit, a network hang (seen in the evaluation: a DNS lookup
# that never returned) kept an answer waiting for minutes; with it, the backup model takes over.
REQUEST_TIMEOUT = 30


class LLMNotConfiguredError(RuntimeError):
    pass


class LLM(Protocol):
    def stream_text(self, messages: Sequence[BaseMessage]) -> AsyncIterator[str]: ...

    async def structured(self, messages: Sequence[BaseMessage], schema: type[T]) -> T: ...

    async def call_tools(
        self, messages: Sequence[BaseMessage], tools: Sequence[dict[str, Any]]
    ) -> AIMessage: ...


class LangChainLLM:
    """LLM backed by one or more LangChain chat models, tried in order."""

    def __init__(self, models: Sequence[BaseChatModel]) -> None:
        if not models:
            raise LLMNotConfiguredError("At least one chat model is required")
        self.models = list(models)
        primary, *backups = self.models
        self._chat: Any = primary.with_fallbacks(backups) if backups else primary

    async def stream_text(self, messages: Sequence[BaseMessage]) -> AsyncIterator[str]:
        async for chunk in self._chat.astream(list(messages)):
            text = str(chunk.text)
            if text:
                yield text

    async def structured(self, messages: Sequence[BaseMessage], schema: type[T]) -> T:
        primary, *backups = (
            m.with_structured_output(schema, **structured_options(m)) for m in self.models
        )
        runnable = primary.with_fallbacks(backups) if backups else primary
        return cast(T, await runnable.ainvoke(list(messages)))

    async def call_tools(
        self, messages: Sequence[BaseMessage], tools: Sequence[dict[str, Any]]
    ) -> AIMessage:
        # bind_tools sends the tool schemas with the request; the model decides whether to call
        # one (tool_choice "auto"). Each provider gets its own binding, so failover still works.
        primary, *backups = (m.bind_tools(list(tools)) for m in self.models)
        runnable = primary.with_fallbacks(backups) if backups else primary
        return await runnable.ainvoke(list(messages))


def structured_options(model: BaseChatModel) -> dict[str, Any]:
    """How each provider returns typed output.

    Groq: JSON-schema mode. The default (a forced tool call) sometimes fails with gpt-oss models:
    the model answers in plain text and Groq returns 400 "tool_use_failed" (seen in testing).
    Gemini: the default works.
    """
    if isinstance(model, ChatGroq):
        return {"method": "json_schema"}
    return {}


def _gemini(settings: Settings, fast: bool) -> BaseChatModel | None:
    if not settings.gemini_api_key or not settings.gemini_api_key.get_secret_value():
        return None
    # No temperature: Gemini 3.x Flash models use fixed sampling settings.
    if fast:
        return ChatGoogleGenerativeAI(
            model=settings.gemini_fast_model,
            api_key=settings.gemini_api_key,
            max_retries=1,
            timeout=REQUEST_TIMEOUT,
        )
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        api_key=settings.gemini_api_key,
        thinking_level=settings.gemini_thinking_level,
        max_retries=1,
        timeout=REQUEST_TIMEOUT,
    )


def _groq(settings: Settings, fast: bool) -> BaseChatModel | None:
    if not settings.groq_api_key or not settings.groq_api_key.get_secret_value():
        return None
    model = settings.groq_fast_model if fast else settings.groq_model
    return ChatGroq(
        model=model,
        api_key=settings.groq_api_key,
        temperature=0,
        max_retries=1,
        timeout=REQUEST_TIMEOUT,
    )


def build_llm(settings: Settings, *, fast: bool = False) -> LangChainLLM:
    """fast=True builds the lighter helper model (routing, rewriting, grounding checks)."""
    builders = {"gemini": _gemini, "groq": _groq}
    order = [settings.llm_provider, *(name for name in builders if name != settings.llm_provider)]
    models = [m for name in order if (m := builders[name](settings, fast)) is not None]
    if not models:
        raise LLMNotConfiguredError("Set GEMINI_API_KEY or GROQ_API_KEY in .env")
    return LangChainLLM(models)


def _status_matches(exc: BaseException, values: tuple[object, ...]) -> bool:
    return any(getattr(exc, attr, None) in values for attr in ("status_code", "code", "status"))


def is_rate_limit_error(exc: BaseException) -> bool:
    """True for 429 / quota errors from any provider (they use different exception classes)."""
    if _status_matches(exc, (429, "429", "RESOURCE_EXHAUSTED")):
        return True
    text = str(exc).lower()
    return "429" in text or "resource_exhausted" in text or "rate limit" in text


def is_overloaded_error(exc: BaseException) -> bool:
    """True for 503 "model is experiencing high demand" (seen on the Gemini free tier)."""
    if _status_matches(exc, (503, "503", "UNAVAILABLE")):
        return True
    text = str(exc).lower()
    return "503" in text or "unavailable" in text or "high demand" in text


def user_facing_error(exc: BaseException) -> str:
    if is_rate_limit_error(exc):
        return RATE_LIMIT_MESSAGE
    if is_overloaded_error(exc):
        return OVERLOADED_MESSAGE
    return GENERIC_LLM_ERROR
