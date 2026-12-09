"""Cloudflare Workers AI over HTTP: embeddings and reranking without a model in memory.

Why: the public demo runs on a free 512 MB server. With the embedding model and the reranker
loaded, the API peaked at 724 MB on the 38-page sample PDF (measured in Docker) and a 512 MB
container was killed. Calling the same kind of models on Workers AI (free daily allocation)
leaves the server with only the web app.

    POST {base}/accounts/{account_id}/ai/run/{model}    Authorization: Bearer <token>
    -> {"result": {...model output...}, "success": true, "errors": [], "messages": []}

C# comparison: a typed HttpClient wrapper with a small retry policy (like Polly).
"""

import time
from typing import Any

import httpx
from pydantic import SecretStr

from askdocs.config import Settings

# Busy or rate-limited: wait and try again (1 s, 2 s, then give up).
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3


class WorkersAIError(RuntimeError):
    """A Workers AI call failed. The message never contains the API token."""


class WorkersAI:
    def __init__(
        self,
        account_id: str,
        api_token: SecretStr,
        *,
        base_url: str = "https://api.cloudflare.com/client/v4",
        timeout: float = 30.0,
        retry_wait: float = 1.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._client = httpx.Client(
            base_url=f"{base_url.rstrip('/')}/accounts/{account_id}/ai/run/",
            headers={"Authorization": f"Bearer {api_token.get_secret_value()}"},
            timeout=timeout,
            transport=transport,
        )
        self._retry_wait = retry_wait

    def run(self, model: str, payload: dict[str, Any]) -> Any:
        """Run one model and return its "result"."""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = self._client.post(model, json=payload)
            except httpx.TransportError as exc:
                if attempt == MAX_ATTEMPTS:
                    raise WorkersAIError(f"Workers AI {model}: {type(exc).__name__}") from exc
            else:
                if response.status_code not in RETRY_STATUSES or attempt == MAX_ATTEMPTS:
                    break
            time.sleep(self._retry_wait * attempt)
        if response.status_code >= 400:
            raise WorkersAIError(f"Workers AI {model}: HTTP {response.status_code}")
        body = response.json()
        if not body.get("success", False) or "result" not in body:
            codes = [e.get("code") for e in body.get("errors", []) if isinstance(e, dict)]
            raise WorkersAIError(f"Workers AI {model}: unsuccessful response {codes}")
        return body["result"]


def workers_ai_from_settings(settings: Settings) -> WorkersAI:
    if not settings.cloudflare_account_id or not settings.cloudflare_api_token:
        raise ValueError(
            "Cloudflare Workers AI needs CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN"
        )
    return WorkersAI(
        settings.cloudflare_account_id,
        settings.cloudflare_api_token,
        base_url=settings.cloudflare_api_base,
    )
