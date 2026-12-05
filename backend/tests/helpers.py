"""Test helpers: tiny PDFs and a fake embedder (fast, no model download)."""

import hashlib
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any, TypeVar

import pymupdf
from langchain_core.messages import AIMessage, BaseMessage
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


def make_pdf(path: Path, pages: Sequence[str]) -> Path:
    """Write a PDF with one page per string."""
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_textbox(pymupdf.Rect(72, 72, 540, 770), text, fontsize=11)
    doc.save(path)
    doc.close()
    return path


class FakeEmbedder:
    """Deterministic vectors from a hash. Counts tokens as words."""

    dim = 384

    def _vector(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode()).digest()
        return [digest[i % len(digest)] / 255 for i in range(self.dim)]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    def count_tokens(self, text: str) -> int:
        return len(text.split())


def one_hot(index: int, dim: int = 384, value: float = 1.0) -> list[float]:
    """A vector with `value` at one position and 0 elsewhere."""
    vector = [0.0] * dim
    vector[index] = value
    return vector


class StubEmbedder(FakeEmbedder):
    """Returns a fixed query vector, so tests control the vector ranking exactly."""

    def __init__(self, query_vector: list[float]) -> None:
        self.query_vector = query_vector

    def embed_query(self, text: str) -> list[float]:
        return self.query_vector


class FakeLLM:
    """Scripted LLM: `answers` are streamed in order; `outputs` are returned by structured();
    `tool_turns` are the agent's replies to call_tools(), in order."""

    def __init__(
        self,
        answers: Sequence[str] = (),
        outputs: Sequence[object] = (),
        tool_turns: Sequence[AIMessage] = (),
    ) -> None:
        self.answers = list(answers)
        self.outputs = list(outputs)
        self.tool_turns = list(tool_turns)
        # ("stream", messages) / (schema name, messages) / ("tools", messages)
        self.calls: list[tuple[str, object]] = []

    async def call_tools(
        self, messages: Sequence[BaseMessage], tools: Sequence[dict[str, Any]]
    ) -> AIMessage:
        self.calls.append(("tools", list(messages)))
        if not self.tool_turns:
            raise AssertionError("FakeLLM has no tool turn left")
        return self.tool_turns.pop(0)

    async def stream_text(self, messages: Sequence[object]) -> AsyncIterator[str]:
        self.calls.append(("stream", messages))
        text = self.answers.pop(0)
        for i, word in enumerate(text.split(" ")):
            yield word if i == 0 else " " + word

    async def structured(self, messages: Sequence[object], schema: type[T]) -> T:
        self.calls.append((schema.__name__, messages))
        for i, item in enumerate(self.outputs):
            if isinstance(item, schema):
                self.outputs.pop(i)
                return item
        raise AssertionError(f"FakeLLM has no {schema.__name__} output left")

    def called(self, name: str) -> int:
        return sum(1 for kind, _ in self.calls if kind == name)


class FailingLLM(FakeLLM):
    """Fails like a provider that is out of free quota."""

    async def stream_text(self, messages: Sequence[object]) -> AsyncIterator[str]:
        raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
        yield ""  # pragma: no cover  (makes this an async generator)

    async def structured(self, messages: Sequence[object], schema: type[T]) -> T:
        raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
