"""RAGAS scores for the saved end-to-end answers (run e2e_eval.py first).

RAGAS uses an LLM as a judge:
- faithfulness: share of the answer's claims that the retrieved passages support
- answer relevancy: does the answer address the question (questions generated back from the
  answer are compared with the real one using embeddings)
- context precision: are the useful passages ranked above the useless ones (needs a reference)
- context recall: do the passages contain everything the reference answer needs

Only document questions that were answered are scored (data answers come from SQL, not from
passages). The judge is Gemini by default, through its OpenAI-compatible endpoint, so the app's
Groq quota is not used. Embeddings for answer relevancy are the local bge-small model.

Run: cd backend && uv run --group eval python ../eval/ragas_eval.py [--judge groq]
"""

import argparse
import asyncio
import json
import statistics
import time
from typing import Any

import instructor
from evalkit import RESULTS_DIR, write_json
from openai import AsyncOpenAI
from ragas.embeddings.base import BaseRagasEmbedding
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    AnswerRelevancy,
    ContextPrecisionWithReference,
    ContextRecall,
    Faithfulness,
)

from askdocs.config import get_settings
from askdocs.embeddings import FastEmbedEmbedder

GEMINI_OPENAI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
GROQ_OPENAI_URL = "https://api.groq.com/openai/v1"


class LocalEmbeddings(BaseRagasEmbedding):
    """Our own bge-small model, wrapped for RAGAS (no extra API calls)."""

    def __init__(self, embedder: FastEmbedEmbedder) -> None:
        super().__init__()
        self._embedder = embedder

    def embed_text(self, text: str, **kwargs: Any) -> list[float]:
        return self._embedder.embed_documents([text])[0]

    async def aembed_text(self, text: str, **kwargs: Any) -> list[float]:
        return await asyncio.to_thread(self.embed_text, text)


async def with_retry(call: Any, attempts: int = 6) -> Any:
    for attempt in range(attempts):
        try:
            return await call()
        except Exception as exc:
            text = str(exc).lower()
            if "429" not in text and "rate" not in text and "exhausted" not in text:
                raise
            wait = 15 * (attempt + 1)
            print(f"    rate limited, waiting {wait} s", flush=True)
            await asyncio.sleep(wait)
    return await call()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--judge", choices=("gemini", "groq"), default="gemini")
    parser.add_argument("--model", help="judge model (default: the app's main model)")
    parser.add_argument("--input", default="e2e.json")
    parser.add_argument("--pause", type=float, default=4.0, help="seconds between questions")
    args = parser.parse_args()

    settings = get_settings()
    if args.judge == "gemini":
        if not settings.gemini_api_key:
            raise SystemExit("GEMINI_API_KEY is not set")
        client = AsyncOpenAI(
            base_url=GEMINI_OPENAI_URL, api_key=settings.gemini_api_key.get_secret_value()
        )
        model = args.model or settings.gemini_model
    else:
        if not settings.groq_api_key:
            raise SystemExit("GROQ_API_KEY is not set")
        client = AsyncOpenAI(
            base_url=GROQ_OPENAI_URL, api_key=settings.groq_api_key.get_secret_value()
        )
        model = args.model or settings.groq_model
    llm = llm_factory(model, provider="openai", client=client, mode=instructor.Mode.JSON)
    embeddings = LocalEmbeddings(FastEmbedEmbedder(cache_dir=settings.models_cache_dir))
    metrics = {
        "faithfulness": Faithfulness(llm=llm),
        "answer_relevancy": AnswerRelevancy(llm=llm, embeddings=embeddings),
        "context_precision": ContextPrecisionWithReference(llm=llm),
        "context_recall": ContextRecall(llm=llm),
    }

    data = json.loads((RESULTS_DIR / args.input).read_text(encoding="utf-8"))
    rows = [
        r
        for r in data["rows"]
        if r["type"] == "document" and not r["refused"] and r["contexts"] and r["reference"]
    ]
    print(f"Scoring {len(rows)} answered document questions with {args.judge}:{model}")

    scored = []
    for n, row in enumerate(rows, start=1):
        started = time.perf_counter()
        inputs = {
            "faithfulness": {
                "user_input": row["question"],
                "response": row["answer"],
                "retrieved_contexts": row["contexts"],
            },
            "answer_relevancy": {"user_input": row["question"], "response": row["answer"]},
            "context_precision": {
                "user_input": row["question"],
                "reference": row["reference"],
                "retrieved_contexts": row["contexts"],
            },
            "context_recall": {
                "user_input": row["question"],
                "retrieved_contexts": row["contexts"],
                "reference": row["reference"],
            },
        }
        result: dict[str, Any] = {"id": row["id"]}
        for name, metric in metrics.items():
            try:
                score = await with_retry(lambda m=metric, i=inputs[name]: m.ascore(**i))
                result[name] = float(score.value) if score.value is not None else None
            except Exception as exc:
                print(f"    {name} failed: {type(exc).__name__}: {str(exc)[:160]}", flush=True)
                result[name] = None
        scored.append(result)
        print(
            f"[{n}/{len(rows)}] {row['id']} "
            + " ".join(
                f"{k}={v:.2f}" if isinstance(v, float) else f"{k}=-"
                for k, v in result.items()
                if k != "id"
            )
            + f" ({time.perf_counter() - started:.0f} s)",
            flush=True,
        )
        await asyncio.sleep(args.pause)

    averages = {
        name: statistics.mean(v for r in scored if (v := r.get(name)) is not None)
        if any(r.get(name) is not None for r in scored)
        else None
        for name in metrics
    }
    path = write_json(
        "ragas.json",
        {
            "judge": f"{args.judge}:{model}",
            "questions": len(scored),
            "averages": averages,
            "rows": scored,
        },
    )
    print(json.dumps(averages, indent=2))
    print(f"Saved {path}")


if __name__ == "__main__":
    asyncio.run(main())
