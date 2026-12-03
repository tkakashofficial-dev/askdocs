"""API tests: real FastAPI app + real Postgres, fake embedder and fake LLM."""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatResult

from askdocs.api.app import create_app
from askdocs.config import Settings
from askdocs.llm import RATE_LIMIT_MESSAGE, ChatModel
from askdocs.rag.prompting import REFUSAL
from tests.helpers import FakeEmbedder, make_pdf

pytestmark = pytest.mark.integration

S1 = {"X-Session-ID": "session-one-1234"}
S2 = {"X-Session-ID": "session-two-5678"}

ClientFactory = Callable[..., TestClient]


class FailingChatModel(BaseChatModel):
    """Raises like a provider that is out of free quota."""

    @property
    def _llm_type(self) -> str:
        return "failing"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")


def fake_llm(answer: str) -> ChatModel:
    return GenericFakeChatModel(messages=iter([AIMessage(answer)]))


@pytest.fixture
def make_client(migrated_database_url: str, tmp_path: Path) -> Iterator[ClientFactory]:
    clients: list[TestClient] = []

    def _make(llm: ChatModel | None = None, **overrides: Any) -> TestClient:
        settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            database_url=migrated_database_url,
            upload_dir=tmp_path / "uploads",
            **overrides,
        )
        client = TestClient(create_app(settings, embedder=FakeEmbedder(), llm=llm))
        client.__enter__()  # runs the app's startup (lifespan)
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.__exit__(None, None, None)


def upload(client: TestClient, tmp_path: Path, headers: dict[str, str]) -> dict[str, Any]:
    pdf = make_pdf(
        tmp_path / "law.pdf",
        ["Article 1. Annual leave is 30 days.", "Article 2. Probation is six months."],
    )
    response = client.post(
        "/api/documents",
        files={"file": ("law.pdf", pdf.read_bytes(), "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 202, response.text
    body: dict[str, Any] = response.json()
    return body


def chat_events(client: TestClient, question: str, headers: dict[str, str]) -> list[Any]:
    body = {
        "id": "chat-1",
        "messages": [{"id": "m1", "role": "user", "parts": [{"type": "text", "text": question}]}],
    }
    with client.stream("POST", "/api/chat", json=body, headers=headers) as response:
        assert response.status_code == 200
        assert response.headers["x-vercel-ai-ui-message-stream"] == "v1"
        lines = [line[6:] for line in response.iter_lines() if line.startswith("data: ")]
    assert lines[-1] == "[DONE]"
    return [json.loads(line) for line in lines[:-1]]


def test_health(make_client: ClientFactory) -> None:
    assert make_client().get("/api/health").json() == {"status": "ok"}


def test_session_header_is_required_and_validated(make_client: ClientFactory) -> None:
    client = make_client()
    assert client.get("/api/documents").status_code == 422
    assert client.get("/api/documents", headers={"X-Session-ID": "bad id!"}).status_code == 400


def test_upload_is_processed_in_background_and_isolated_per_session(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    client = make_client()
    created = upload(client, tmp_path, S1)
    assert created["status"] == "processing"

    # TestClient finishes background tasks before returning, so the document is ready now.
    document = client.get(f"/api/documents/{created['id']}", headers=S1).json()
    assert document["status"] == "ready"
    assert document["page_count"] == 2
    assert [d["id"] for d in client.get("/api/documents", headers=S1).json()] == [created["id"]]

    # Another session cannot see or delete it.
    assert client.get("/api/documents", headers=S2).json() == []
    assert client.get(f"/api/documents/{created['id']}", headers=S2).status_code == 404
    assert client.delete(f"/api/documents/{created['id']}", headers=S2).status_code == 404

    assert client.delete(f"/api/documents/{created['id']}", headers=S1).status_code == 204
    assert client.get("/api/documents", headers=S1).json() == []
    assert not any((tmp_path / "uploads").iterdir())  # uploaded file was deleted after processing


def test_upload_rejects_bad_files(make_client: ClientFactory) -> None:
    client = make_client(max_upload_mb=1)

    def post(name: str, data: bytes) -> int:
        files = {"file": (name, data, "application/pdf")}
        return client.post("/api/documents", files=files, headers=S1).status_code

    assert post("notes.txt", b"%PDF-1.7 hello") == 415
    assert post("fake.pdf", b"MZ this is not a pdf") == 415
    assert post("big.pdf", b"%PDF-1.7" + b"0" * (2 * 2**20)) == 413


def test_broken_pdf_is_marked_failed_with_a_clear_message(make_client: ClientFactory) -> None:
    client = make_client()
    files = {"file": ("broken.pdf", b"%PDF-1.4 not really a pdf", "application/pdf")}
    created = client.post("/api/documents", files=files, headers=S1).json()

    document = client.get(f"/api/documents/{created['id']}", headers=S1).json()
    assert document["status"] == "failed"
    assert document["error"] == "This file is not a valid PDF."


def test_chat_streams_answer_with_sources_and_checked_citations(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    answer = "Annual leave is 30 days [1]. Probation is six months [7]."
    client = make_client(llm=fake_llm(answer))
    upload(client, tmp_path, S1)

    events = chat_events(client, "How long is annual leave?", S1)
    types = [e["type"] for e in events]

    assert types[0] == "start"
    assert types[-1] == "finish"
    sources = next(e for e in events if e["type"] == "data-sources")["data"]["sources"]
    assert sources and sources[0]["filename"] == "law.pdf" and sources[0]["id"] == 1
    streamed = "".join(e["delta"] for e in events if e["type"] == "text-delta")
    assert streamed == answer
    citations = next(e for e in events if e["type"] == "data-citations")["data"]
    assert citations == {"cited": [1], "invalid": [7], "refused": False}


def test_chat_refuses_without_calling_the_llm_when_nothing_is_found(
    make_client: ClientFactory,
) -> None:
    client = make_client(llm=FailingChatModel())  # would produce an error event if it were called

    events = chat_events(client, "How long is annual leave?", S1)

    assert "error" not in [e["type"] for e in events]
    assert "".join(e["delta"] for e in events if e["type"] == "text-delta") == REFUSAL
    citations = next(e for e in events if e["type"] == "data-citations")["data"]
    assert citations["refused"] is True


def test_chat_shows_a_friendly_message_when_quota_is_used_up(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    client = make_client(llm=FailingChatModel())
    upload(client, tmp_path, S1)

    events = chat_events(client, "How long is annual leave?", S1)

    assert events[-1] == {"type": "error", "errorText": RATE_LIMIT_MESSAGE}


def test_chat_rejects_a_request_without_a_user_question(make_client: ClientFactory) -> None:
    client = make_client()
    body = {
        "messages": [{"id": "m1", "role": "assistant", "parts": [{"type": "text", "text": "Hi"}]}]
    }
    assert client.post("/api/chat", json=body, headers=S1).status_code == 400
