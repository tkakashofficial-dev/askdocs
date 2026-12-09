"""API tests: real FastAPI app + real Postgres, fake embedder and fake LLM."""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from askdocs.agent.schemas import GroundingVerdict, RouteDecision
from askdocs.api.app import create_app
from askdocs.config import Settings
from askdocs.ingestion import pdf_parser
from askdocs.llm import LLM, RATE_LIMIT_MESSAGE
from askdocs.rag.prompting import REFUSAL
from askdocs.samples import TEMPLATE_SESSION_ID
from tests.helpers import FailingLLM, FakeEmbedder, FakeLLM, make_pdf

pytestmark = pytest.mark.integration

S1 = {"X-Session-ID": "session-one-1234"}
S2 = {"X-Session-ID": "session-two-5678"}

ClientFactory = Callable[..., TestClient]


def fake_llm(answer: str) -> FakeLLM:
    return FakeLLM(answers=[answer], outputs=[GroundingVerdict(supported=True)])


@pytest.fixture
def make_client(migrated_database_url: str, tmp_path: Path) -> Iterator[ClientFactory]:
    clients: list[TestClient] = []

    def _make(llm: LLM | None = None, **overrides: Any) -> TestClient:
        settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            database_url=migrated_database_url,
            upload_dir=tmp_path / "uploads",
            pdf_dir=tmp_path / "pdfs",
            tables_dir=tmp_path / "tables",
            **{"rerank": False, **overrides},  # no 80 MB model download in unit tests
        )
        client = TestClient(
            create_app(settings, embedder=FakeEmbedder(), llm=llm, background_jobs=False)
        )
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

    # The original PDF is kept for the page viewer, and deleted together with the document.
    stored = tmp_path / "pdfs" / f"{created['id']}.pdf"
    assert stored.exists()
    assert client.delete(f"/api/documents/{created['id']}", headers=S1).status_code == 204
    assert client.get("/api/documents", headers=S1).json() == []
    assert not stored.exists()


def test_plain_pdf_parser_setting_is_applied_at_startup(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    # PDF_LAYOUT=false on the 0.1-CPU free host: uploads still work, with page numbers.
    try:
        client = make_client(pdf_layout=False)
        assert pdf_parser._layout is False
        created = upload(client, tmp_path, S1)
        document = client.get(f"/api/documents/{created['id']}", headers=S1).json()
        assert document["status"] == "ready"
        assert document["page_count"] == 2
    finally:
        pdf_parser.set_layout(True)  # the parser choice is global to the process


def test_upload_rejects_bad_files(make_client: ClientFactory) -> None:
    client = make_client(max_upload_mb=1)

    def post(name: str, data: bytes) -> int:
        files = {"file": (name, data, "application/pdf")}
        return client.post("/api/documents", files=files, headers=S1).status_code

    assert post("notes.txt", b"%PDF-1.7 hello") == 415
    assert post("fake.pdf", b"MZ this is not a pdf") == 415
    assert post("big.pdf", b"%PDF-1.7" + b"0" * (2 * 2**20)) == 413


def test_broken_pdf_is_marked_failed_with_a_clear_message(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    client = make_client()
    files = {"file": ("broken.pdf", b"%PDF-1.4 not really a pdf", "application/pdf")}
    created = client.post("/api/documents", files=files, headers=S1).json()

    document = client.get(f"/api/documents/{created['id']}", headers=S1).json()
    assert document["status"] == "failed"
    assert document["error"] == "This file is not a valid PDF."
    assert not (tmp_path / "pdfs" / f"{created['id']}.pdf").exists()  # failed files are not kept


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
    client = make_client(llm=FailingLLM())  # would produce an error event if it were called

    events = chat_events(client, "How long is annual leave?", S1)

    assert "error" not in [e["type"] for e in events]
    assert "".join(e["delta"] for e in events if e["type"] == "text-delta") == REFUSAL
    citations = next(e for e in events if e["type"] == "data-citations")["data"]
    assert citations["refused"] is True


def test_chat_shows_a_friendly_message_when_quota_is_used_up(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    client = make_client(llm=FailingLLM())
    upload(client, tmp_path, S1)

    events = chat_events(client, "How long is annual leave?", S1)

    assert events[-1] == {"type": "error", "errorText": RATE_LIMIT_MESSAGE}


def test_chat_rejects_a_request_without_a_user_question(make_client: ClientFactory) -> None:
    client = make_client()
    body = {
        "messages": [{"id": "m1", "role": "assistant", "parts": [{"type": "text", "text": "Hi"}]}]
    }
    assert client.post("/api/chat", json=body, headers=S1).status_code == 400


def upload_csv(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    csv = b"region,amount\nNorth,100\nSouth,80\nNorth,120\n"
    response = client.post(
        "/api/documents", files={"file": ("Sales 2024.csv", csv, "text/csv")}, headers=headers
    )
    assert response.status_code == 202, response.text
    body: dict[str, Any] = response.json()
    return body


def test_csv_upload_becomes_a_queryable_table(make_client: ClientFactory) -> None:
    from askdocs.agent.schemas import SqlQuery

    llm = FakeLLM(
        answers=["North sold 220 in total."],
        outputs=[
            SqlQuery(sql="SELECT region, SUM(amount) AS total FROM sales_2024 GROUP BY region")
        ],
    )
    client = make_client(llm=llm)
    created = upload_csv(client, S1)
    assert created["kind"] == "table"

    document = client.get(f"/api/documents/{created['id']}", headers=S1).json()
    assert (document["status"], document["table_name"], document["row_count"]) == (
        "ready",
        "sales_2024",
        3,
    )

    events = chat_events(client, "Total sales per region?", S1)
    sql = next(e for e in events if e["type"] == "data-sql")["data"]
    assert sorted(sql["rows"]) == [["North", 220], ["South", 80]]

    # Deleting the document drops the DuckDB table too.
    assert client.delete(f"/api/documents/{created['id']}", headers=S1).status_code == 204
    assert client.get("/api/documents", headers=S1).json() == []


def test_tables_are_isolated_per_session(make_client: ClientFactory) -> None:
    client = make_client(llm=FakeLLM())
    upload_csv(client, S1)

    # Session 2 has no documents and no tables: it gets the refusal, never session 1's data.
    events = chat_events(client, "Total sales per region?", S2)
    assert "data-sql" not in [e["type"] for e in events]
    assert "".join(e["delta"] for e in events if e["type"] == "text-delta") == REFUSAL


def test_fake_xlsx_is_rejected(make_client: ClientFactory) -> None:
    files = {"file": ("report.xlsx", b"not a zip file", "application/octet-stream")}
    assert make_client().post("/api/documents", files=files, headers=S1).status_code == 415


def test_page_preview_and_highlight_of_a_cited_passage(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    client = make_client(llm=fake_llm("Annual leave is 30 days [1]."))
    created = upload(client, tmp_path, S1)
    doc_id = created["id"]

    page = client.get(f"/api/documents/{doc_id}/pages/1", headers=S1)
    assert page.status_code == 200
    assert page.headers["content-type"] == "image/png"
    assert page.content.startswith(bytes.fromhex("89504e47"))  # PNG signature

    # A source from the chat answer carries chunkId: the viewer asks where it is on the page.
    events = chat_events(client, "How long is annual leave?", S1)
    source = next(e for e in events if e["type"] == "data-sources")["data"]["sources"][0]
    url = f"/api/documents/{doc_id}/highlights?chunk_id={source['chunkId']}"
    highlights = client.get(url, headers=S1).json()
    assert highlights["page"] == source["page"]
    assert highlights["page_count"] == 2
    assert highlights["boxes"], "the cited sentence should be found on its page"
    assert all(0 <= v <= 1 for box in highlights["boxes"] for v in box)

    # Other sessions and pages that don't exist get 404.
    assert client.get(f"/api/documents/{doc_id}/pages/1", headers=S2).status_code == 404
    assert client.get(url, headers=S2).status_code == 404
    assert client.get(f"/api/documents/{doc_id}/pages/3", headers=S1).status_code == 404


def small_sample_files(folder: Path) -> Path:
    """Stand-ins for the sample files (the real law PDF has 38 pages: slow for unit tests)."""
    folder.mkdir()
    make_pdf(folder / "uae-labour-law.pdf", ["Article 29. Annual leave is 30 days.", "Gratuity."])
    make_pdf(folder / "brightline-handbook.pdf", ["Annual leave is 25 days."])
    (folder / "brightline-leave-records.csv").write_text("employee,days\nAna,3\n", encoding="utf-8")
    return folder


def test_sample_files_load_once_per_session(make_client: ClientFactory, tmp_path: Path) -> None:
    client = make_client(demo_dir=small_sample_files(tmp_path / "samples"))
    created = client.post("/api/demo", headers=S1)
    assert created.status_code == 202
    assert sorted(d["filename"] for d in created.json()) == [
        "brightline-handbook.pdf",
        "brightline-leave-records.csv",
        "uae-labour-law.pdf",
    ]
    documents = client.get("/api/documents", headers=S1).json()
    assert {d["status"] for d in documents} == {"ready"}

    # Clicking again does not add duplicates; other sessions are not affected.
    assert client.post("/api/demo", headers=S1).json() == []
    assert client.get("/api/documents", headers=S2).json() == []


def test_sample_pdfs_are_copied_ready_from_a_template(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    llm = FakeLLM(
        answers=["Annual leave is 30 days [1]."],
        outputs=[RouteDecision(route="documents", reason="."), GroundingVerdict(supported=True)],
    )
    client = make_client(llm, demo_dir=small_sample_files(tmp_path / "samples"))
    client.post("/api/demo", headers=S1)  # the first visitor also builds the templates

    second = client.post("/api/demo", headers=S2).json()

    pdfs = {d["filename"]: d for d in second if d["kind"] == "pdf"}
    assert {d["status"] for d in pdfs.values()} == {"ready"}  # copied: ready in the response
    law = pdfs["uae-labour-law.pdf"]
    assert law["page_count"] == 2
    assert client.get(f"/api/documents/{law['id']}/pages/1", headers=S2).status_code == 200
    # The copy is searchable in the new session (its chunks were copied with their embeddings).
    events = chat_events(client, "How long is annual leave?", S2)
    sources = next(e for e in events if e["type"] == "data-sources")
    assert any("30 days" in s["content"] for s in sources["data"]["sources"])
    # Nobody can open the template session: its id is not a valid browser session id.
    templates = client.get("/api/documents", headers={"X-Session-ID": TEMPLATE_SESSION_ID})
    assert templates.status_code == 400


# ----------------------------------------------------------------------------- guardrails, stats


def _ask(client: TestClient, question: str = "How long is annual leave?") -> Any:
    message = {"id": "m1", "role": "user", "parts": [{"type": "text", "text": question}]}
    body = {"messages": [message]}
    return client.post("/api/chat", json=body, headers=S1)


def test_chat_is_counted_in_stats_without_storing_the_question(
    make_client: ClientFactory,
) -> None:
    client = make_client(llm=FailingLLM())  # no documents: refused without an LLM call
    assert client.get("/api/stats").json()["questions"] == 0

    chat_events(client, "My secret question about Akash", S1)

    stats = client.get("/api/stats").json()
    assert stats["questions"] == 1
    assert stats["questionsToday"] == 1
    assert stats["refused"] == 1
    assert stats["routes"] == {"documents": 1}
    assert stats["latencyP50Ms"] is not None
    assert "secret" not in json.dumps(stats)


def test_chat_rate_limit_per_visitor(make_client: ClientFactory) -> None:
    client = make_client(llm=FailingLLM(), rate_limit_chat="2/minute")
    assert _ask(client).status_code == 200
    assert _ask(client).status_code == 200
    blocked = _ask(client)
    assert blocked.status_code == 429
    assert "Too many requests" in blocked.json()["detail"]


def test_daily_question_cap_protects_the_free_quota(make_client: ClientFactory) -> None:
    client = make_client(llm=FailingLLM(), daily_question_cap=1)
    assert _ask(client).status_code == 200
    blocked = _ask(client)
    assert blocked.status_code == 429
    assert "daily question limit" in blocked.json()["detail"]
