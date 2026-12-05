"""Request and response models. C# comparison: DTOs with validation attributes."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # build from an ORM object

    id: uuid.UUID
    filename: str
    kind: str  # "pdf" or "table"
    status: str
    page_count: int | None
    table_name: str | None
    row_count: int | None
    error: str | None
    created_at: datetime


class HighlightsOut(BaseModel):
    """Where a cited chunk sits on its page: boxes are (x0, y0, x1, y1) fractions of the page."""

    page: int
    page_count: int
    boxes: list[tuple[float, float, float, float]]


class UIMessagePart(BaseModel):
    model_config = ConfigDict(extra="allow")  # parts carry other fields we don't need

    type: str
    text: str | None = None


class UIMessage(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    role: Literal["system", "user", "assistant"]
    parts: list[UIMessagePart]

    def text(self) -> str:
        return "".join(p.text or "" for p in self.parts if p.type == "text").strip()


class ChatRequest(BaseModel):
    """The body the AI SDK's useChat (DefaultChatTransport) sends."""

    model_config = ConfigDict(extra="allow")

    id: str | None = None
    messages: list[UIMessage]
