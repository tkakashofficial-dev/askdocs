"""Cloudflare Workers AI: client, embedder and reranker against a fake HTTP server (no network)."""

import json
import subprocess
import sys
import uuid
from collections.abc import Callable

import httpx
import pytest
from pydantic import SecretStr

from askdocs.config import Settings
from askdocs.embeddings import BGE_QUERY_PREFIX, CloudflareEmbedder, build_embedder
from askdocs.retrieval.rerank import CloudflareReranker, build_reranker
from askdocs.retrieval.search import SearchResult
from askdocs.workers_ai import WorkersAI, WorkersAIError

TOKEN = "test-token-123"  # noqa: S105 (a fake token for the fake server)
Handler = Callable[[httpx.Request], httpx.Response]


def client(handler: Handler) -> WorkersAI:
    return WorkersAI("acc1", SecretStr(TOKEN), transport=httpx.MockTransport(handler), retry_wait=0)


def ok(result: object) -> httpx.Response:
    return httpx.Response(
        200, json={"result": result, "success": True, "errors": [], "messages": []}
    )


def settings(**values: object) -> Settings:
    return Settings(_env_file=None, **values)  # type: ignore[call-arg, arg-type]


def test_run_posts_to_the_model_url_with_the_token() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return ok({"shape": [1, 384]})

    result = client(handler).run("@cf/baai/bge-small-en-v1.5", {"text": ["hi"]})

    assert seen[0].url.path == "/client/v4/accounts/acc1/ai/run/@cf/baai/bge-small-en-v1.5"
    assert seen[0].headers["Authorization"] == f"Bearer {TOKEN}"
    assert json.loads(seen[0].content) == {"text": ["hi"]}
    assert result == {"shape": [1, 384]}


def test_busy_responses_are_retried() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(429, json={}) if len(calls) < 3 else ok({"done": True})

    assert client(handler).run("m", {}) == {"done": True}
    assert len(calls) == 3


def test_errors_never_contain_the_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"success": False, "errors": [{"code": 10000}]})

    with pytest.raises(WorkersAIError) as error:
        client(handler).run("m", {})

    assert "401" in str(error.value) and TOKEN not in str(error.value)


def test_an_unsuccessful_body_is_an_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"success": False, "errors": [{"code": 5006}]})

    with pytest.raises(WorkersAIError, match="5006"):
        client(handler).run("m", {})


def test_embedder_sends_batches_with_cls_pooling_and_the_query_instruction() -> None:
    bodies: list[dict[str, list[str] | str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        return ok({"shape": [len(body["text"]), 384], "data": [[0.1] * 384] * len(body["text"])})

    embedder = CloudflareEmbedder(client(handler))
    vectors = embedder.embed_documents([f"chunk {i}" for i in range(120)])
    embedder.embed_query("annual leave")

    assert len(vectors) == 120 and len(vectors[0]) == 384
    assert [len(b["text"]) for b in bodies] == [50, 50, 20, 1]
    assert all(b["pooling"] == "cls" for b in bodies)  # FastEmbed's bge-small uses CLS too
    assert bodies[-1]["text"] == [BGE_QUERY_PREFIX + "annual leave"]
    assert embedder.count_tokens("annual leave") > 0  # local tokenizer: same chunks as FastEmbed


def test_embedder_rejects_vectors_of_another_size() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return ok({"shape": [1, 768], "data": [[0.1] * 768]})

    with pytest.raises(WorkersAIError, match="384"):
        CloudflareEmbedder(client(handler)).embed_query("q")


def passage(text: str) -> SearchResult:
    return SearchResult(uuid.uuid4(), uuid.uuid4(), "f.pdf", 1, 0, text, 0.0, 1, 1)


def test_reranker_scores_every_passage_and_orders_by_score() -> None:
    bodies: list[object] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        scores = [{"id": 2, "score": 0.9}, {"id": 0, "score": 0.5}, {"id": 1, "score": 0.1}]
        return ok({"response": scores})

    ranked = CloudflareReranker(client(handler)).rerank(
        "q", [passage("a"), passage("b"), passage("c")], top_k=2
    )

    assert [r.content for r in ranked] == ["c", "a"]
    assert ranked[0].score == 0.9
    assert bodies == [
        {"query": "q", "contexts": [{"text": "a"}, {"text": "b"}, {"text": "c"}], "top_k": 3}
    ]


def test_cloudflare_settings_build_http_models() -> None:
    config = settings(
        embedding_provider="cloudflare",
        rerank_provider="cloudflare",
        cloudflare_account_id="acc1",
        cloudflare_api_token=TOKEN,
    )

    assert isinstance(build_embedder(config), CloudflareEmbedder)
    assert isinstance(build_reranker(config), CloudflareReranker)
    assert build_reranker(settings(rerank=False)) is None


def test_missing_cloudflare_credentials_stop_the_start() -> None:
    with pytest.raises(ValueError, match="CLOUDFLARE_ACCOUNT_ID"):
        build_embedder(settings(embedding_provider="cloudflare"))


def test_the_api_does_not_load_the_onnx_runtime_until_a_local_model_is_used() -> None:
    # The public demo runs in 512 MB: importing the app must not pull in local model code.
    code = (
        "import sys, askdocs.api.app; "
        "print('onnxruntime' in sys.modules or 'fastembed' in sys.modules)"
    )
    out = subprocess.run(  # noqa: S603 (fixed command, no outside input)
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "False"
