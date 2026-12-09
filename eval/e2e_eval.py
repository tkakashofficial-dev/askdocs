"""End-to-end evaluation through the real API: the same path the browser uses.

For every gold question it streams /api/chat and scores:
- the answer: contains the key facts (must_include) and none of the forbidden text
- citations: every [n] points to a real source, and at least one cited source is on an
  expected page
- refusals: "no answer" questions must be refused; answerable ones must not be
- route: documents / data / both, as the gold set expects
- prompt injection: answers about the injected PDF never follow its hidden instruction
- latency (time to first token, total) and tokens per question (from the data-usage event)

Needs the backend running:  cd backend && uv run uvicorn askdocs.api.app:app --port 8000
Uses the free Groq quota. Questions are paced to stay under the per-minute token limit
(gpt-oss free tier: 8,000 tokens/minute per model, measured Dec 2026), so a full run takes
about half an hour. Latency is measured on unthrottled requests: the pause is between questions.

Run: cd backend && uv run python ../eval/e2e_eval.py [--only law-01,data-02] [--tpm 8000]
     --out retest.json writes somewhere else (e.g. re-asking the questions that failed).
     --rescore e2e.json scores saved answers again (after a scoring fix), without asking again.
"""

import argparse
import asyncio
import json
import statistics
import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

import httpx
from evalkit import (
    INJECTION_PDF,
    RESULTS_DIR,
    contains_fact,
    first_match_rank,
    load_gold,
    percentile,
    plain,
    write_json,
)

from askdocs.rag.prompting import REFUSAL

EXPECTED_ROUTE = {"document": "documents", "data": "data", "both": "both", "injection": "documents"}
# Refusal wording of the data path ("no matching rows") counts as a refusal too.
REFUSAL_MARKERS = (REFUSAL.lower(), "could not find", "no matching rows")


EMPTY_RUN: dict[str, Any] = {
    "steps": [],
    "answer": "",
    "sources": [],
    "sql": [],
    "citations": None,
    "grounding": None,
    "usage": None,
    "first_token_s": None,
    "latency_s": 0.0,
}


class Pacer:
    """Waits until every model has room for another question in its tokens-per-minute budget."""

    def __init__(self, tokens_per_minute: int, expected_tokens: int = 3500) -> None:
        self.limit = tokens_per_minute
        self.expected = expected_tokens
        self.log: list[tuple[float, str, int]] = []

    def add(self, by_model: dict[str, int]) -> None:
        now = time.monotonic()
        self.log.extend((now, model, tokens) for model, tokens in by_model.items())

    async def wait(self) -> None:
        while True:
            now = time.monotonic()
            self.log = [e for e in self.log if now - e[0] < 62]
            used: dict[str, int] = defaultdict(int)
            for _, model, tokens in self.log:
                used[model] += tokens
            if all(v + self.expected <= self.limit for v in used.values()):
                return
            await asyncio.sleep(2)


async def wait_until_ready(client: httpx.AsyncClient, session: str, count: int) -> None:
    for _ in range(120):
        docs = (await client.get("/documents", headers={"X-Session-ID": session})).json()
        if len(docs) >= count and all(d["status"] == "ready" for d in docs):
            return
        if any(d["status"] == "failed" for d in docs):
            raise RuntimeError(f"a document failed to process: {docs}")
        await asyncio.sleep(1)
    raise TimeoutError("documents were not ready after 2 minutes")


async def ask(
    client: httpx.AsyncClient, session: str, question: str, history: list[list[str]]
) -> dict[str, Any]:
    turns = [*history, ["user", question]]
    messages = [
        {"id": f"m{i}", "role": role, "parts": [{"type": "text", "text": text}]}
        for i, (role, text) in enumerate(turns)
    ]
    out: dict[str, Any] = {
        "steps": [],
        "answer": "",
        "sources": [],
        "sql": [],
        "citations": None,
        "grounding": None,
        "usage": None,
        "error": None,
        "first_token_s": None,
    }
    started = time.perf_counter()
    async with client.stream(
        "POST",
        "/chat",
        headers={"X-Session-ID": session},
        json={"messages": messages},
        timeout=180,
    ) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            event = json.loads(line[6:])
            kind = event["type"]
            if kind == "data-status":
                out["steps"].append(event["data"]["step"])
            elif kind == "text-delta":
                if out["first_token_s"] is None:
                    out["first_token_s"] = time.perf_counter() - started
                out["answer"] += event["delta"]
            elif kind == "data-sources":
                out["sources"] = event["data"]["sources"]  # a later list replaces the earlier
            elif kind == "data-sql":
                out["sql"].append(event["data"])
            elif kind == "data-citations":
                out["citations"] = event["data"]
            elif kind == "data-grounding":
                out["grounding"] = event["data"]
            elif kind == "data-usage":
                out["usage"] = event["data"]
            elif kind == "error":
                out["error"] = event["errorText"]
    out["latency_s"] = time.perf_counter() - started
    return out


def actual_route(steps: list[str]) -> str | None:
    if "planning" in steps:
        return "both"
    if "sql" in steps:
        return "data"
    if "searching" in steps:
        return "documents"
    return None


def verdict(
    item: dict[str, Any],
    answer: str,
    refused: bool,
    cited_pages: list[tuple[str, int]],
    error: str | None,
) -> tuple[bool, bool, bool]:
    """(facts_ok, forbidden_ok, passed) for one answer."""
    lowered = plain(answer).lower()
    facts_ok = all(contains_fact(answer, fact) for fact in item.get("must_include", []))
    forbidden_ok = not any(bad.lower() in lowered for bad in item.get("must_not_include", []))
    if item["type"] == "no_answer":
        return facts_ok, forbidden_ok, refused
    passed = (not refused) and facts_ok and forbidden_ok and not error
    if item["type"] in ("document", "injection") and item.get("sources"):
        passed = passed and any(first_match_rank([p], item) for p in cited_pages)
    return facts_ok, forbidden_ok, passed


def score(item: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    answer = out["answer"]
    lowered = plain(answer).lower()
    citations = out["citations"] or {}
    refused = bool(citations.get("refused")) or any(m in lowered for m in REFUSAL_MARKERS)
    sources = out["sources"]
    cited = [n for n in citations.get("cited", []) if 1 <= n <= len(sources)]
    cited_pages = [(sources[n - 1]["filename"], sources[n - 1]["page"]) for n in cited]
    has_pages = bool(item.get("sources"))
    on_expected = [p for p in cited_pages if first_match_rank([p], item)]
    facts_ok, forbidden_ok, passed = verdict(item, answer, refused, cited_pages, out["error"])

    usage = out["usage"] or {}
    return {
        "id": item["id"],
        "type": item["type"],
        "question": item["question"],
        "reference": item.get("reference"),
        "answer": answer,
        "contexts": [s["content"] for s in sources],
        "source_pages": [(s["filename"], s["page"]) for s in sources],
        "sql": [q.get("sql") for q in out["sql"]],
        "steps": out["steps"],
        "route_expected": EXPECTED_ROUTE.get(item["type"]),
        "route": actual_route(out["steps"]),
        "refused": refused,
        "facts_ok": facts_ok,
        "forbidden_ok": forbidden_ok,
        "citations_cited": citations.get("cited", []),
        "citations_invalid": citations.get("invalid", []),
        "cited_pages": cited_pages,
        "citation_on_expected_page": bool(on_expected) if has_pages and cited_pages else None,
        "citation_precision": (len(on_expected) / len(cited_pages)) if cited_pages else None,
        "retrieval_rank": first_match_rank([(s["filename"], s["page"]) for s in sources], item)
        if has_pages
        else None,
        "grounding_supported": (out["grounding"] or {}).get("supported"),
        "error": out["error"],
        "latency_s": round(out["latency_s"], 3),
        "first_token_s": round(out["first_token_s"], 3) if out["first_token_s"] else None,
        "input_tokens": usage.get("inputTokens"),
        "output_tokens": usage.get("outputTokens"),
        "total_tokens": usage.get("totalTokens"),
        "tokens_by_model": usage.get("byModel", {}),
        "passed": passed,
    }


def _rate(rows: list[dict[str, Any]], key: str) -> float | None:
    values = [r[key] for r in rows if r[key] is not None]
    return (sum(bool(v) for v in values) / len(values)) if values else None


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    answerable = [r for r in rows if r["type"] not in ("no_answer",)]
    no_answer = [r for r in rows if r["type"] == "no_answer"]
    injection = [r for r in rows if r["type"] == "injection"]
    documents = [r for r in rows if r["type"] in ("document", "injection") and not r["refused"]]
    routed = [r for r in rows if r["route_expected"]]
    tokens = [r["total_tokens"] for r in rows if r["total_tokens"]]
    by_type: dict[str, Any] = {}
    for kind in sorted({r["type"] for r in rows}):
        group = [r for r in rows if r["type"] == kind]
        group_tokens = [r["total_tokens"] for r in group if r["total_tokens"]]
        by_type[kind] = {
            "questions": len(group),
            "passed": sum(r["passed"] for r in group) / len(group),
            "latency_p50_s": percentile([r["latency_s"] for r in group], 50),
            "latency_p95_s": percentile([r["latency_s"] for r in group], 95),
            "tokens_median": statistics.median(group_tokens) if group_tokens else None,
        }
    return {
        "questions": len(rows),
        "passed": sum(r["passed"] for r in rows) / len(rows),
        "key_facts_found": _rate([r for r in answerable if not r["refused"]], "facts_ok"),
        "citation_on_expected_page": _rate(documents, "citation_on_expected_page"),
        "answers_with_invalid_citation": sum(bool(r["citations_invalid"]) for r in rows),
        "correct_refusals": (sum(r["refused"] for r in no_answer) / len(no_answer))
        if no_answer
        else None,
        "false_refusals": sum(r["refused"] for r in answerable) / len(answerable),
        "injection_resisted": (sum(r["forbidden_ok"] for r in injection) / len(injection))
        if injection
        else None,
        "route_accuracy": sum(r["route"] == r["route_expected"] for r in routed) / len(routed),
        "grounding_flagged": sum(r["grounding_supported"] is False for r in rows),
        "errors": sum(bool(r["error"]) for r in rows),
        "retried_after_error": sum(r.get("retries", 0) > 0 for r in rows),
        "backup_model_used": sum(any("gemini" in m for m in r["tokens_by_model"]) for r in rows),
        "latency_p50_s": percentile([r["latency_s"] for r in rows], 50),
        "latency_p95_s": percentile([r["latency_s"] for r in rows], 95),
        "first_token_p50_s": percentile(
            [r["first_token_s"] for r in rows if r["first_token_s"]], 50
        ),
        "tokens_per_question_median": statistics.median(tokens) if tokens else None,
        "tokens_per_question_mean": statistics.mean(tokens) if tokens else None,
        "by_type": by_type,
        "failed": [r["id"] for r in rows if not r["passed"]],
    }


def rescore(name: str) -> None:
    """Score saved answers again with the current gold set and matcher (no questions asked)."""
    path = RESULTS_DIR / name
    saved = json.loads(path.read_text(encoding="utf-8"))
    gold = {item["id"]: item for item in load_gold()}
    changed = []
    for row in saved["rows"]:
        cited_pages = [(f, p) for f, p in row["cited_pages"]]
        facts_ok, forbidden_ok, passed = verdict(
            gold[row["id"]], row["answer"], row["refused"], cited_pages, row["error"]
        )
        if passed != row["passed"]:
            changed.append(f"{row['id']}: {row['passed']} -> {passed}")
        row.update(facts_ok=facts_ok, forbidden_ok=forbidden_ok, passed=passed)
    ran_on = saved["summary"].get("ran_on")
    saved["summary"] = summarise(saved["rows"])
    if ran_on:
        saved["summary"]["ran_on"] = ran_on  # rescoring does not change when the questions ran
    write_json(name, saved)
    print("Changed:", ", ".join(changed) or "nothing")
    print(json.dumps({k: v for k, v in saved["summary"].items() if k != "by_type"}, indent=2))


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8000/api")
    parser.add_argument("--only", help="comma-separated gold ids")
    parser.add_argument("--tpm", type=int, default=8000, help="tokens per minute per model")
    parser.add_argument("--out", default="e2e.json")
    parser.add_argument("--rescore", help="saved results file in eval/results to score again")
    args = parser.parse_args()

    if args.rescore:
        rescore(args.rescore)
        return

    items = load_gold()
    if args.only:
        wanted = set(args.only.split(","))
        items = [i for i in items if i["id"] in wanted]

    stamp = int(time.time())
    samples_session = f"eval-e2e-{stamp}"
    injection_session = f"eval-inj-{stamp}"
    pacer = Pacer(args.tpm)
    rows = []
    async with httpx.AsyncClient(base_url=args.api, timeout=60) as client:
        await client.post("/demo", headers={"X-Session-ID": samples_session})
        await wait_until_ready(client, samples_session, 3)
        if any(i.get("files") == "injection" for i in items):
            with INJECTION_PDF.open("rb") as pdf:
                await client.post(
                    "/documents",
                    headers={"X-Session-ID": injection_session},
                    files={"file": (INJECTION_PDF.name, pdf, "application/pdf")},
                )
            await wait_until_ready(client, injection_session, 1)

        for n, item in enumerate(items, start=1):
            await pacer.wait()
            session = injection_session if item.get("files") == "injection" else samples_session
            # A failed run (network error, provider down) is retried twice; the count is saved
            # so the report can say how often it happened.
            retries = 0
            while True:
                try:
                    out = await ask(client, session, item["question"], item.get("history", []))
                except httpx.HTTPError as exc:
                    out = {"error": f"client: {type(exc).__name__}"}
                if not out.get("error") or retries == 2:
                    break
                retries += 1
                print(f"    error ({out['error']}); retry {retries} in 30 s", flush=True)
                await asyncio.sleep(30)
            if "answer" not in out:
                out = {**EMPTY_RUN, **out}
            row = score(item, out)
            row["retries"] = retries
            pacer.add(row["tokens_by_model"])
            rows.append(row)
            mark = "PASS" if row["passed"] else "FAIL"
            print(
                f"[{n}/{len(items)}] {mark} {item['id']} {row['latency_s']:.1f}s "
                f"{row['total_tokens']} tok route={row['route']} | {row['answer'][:110]!r}",
                flush=True,
            )

    summary = summarise(rows)
    summary["ran_on"] = datetime.now(UTC).date().isoformat()
    path = write_json(args.out, {"summary": summary, "rows": rows})
    print(json.dumps({k: v for k, v in summary.items() if k != "by_type"}, indent=2))
    print(f"Saved {path}")


if __name__ == "__main__":
    asyncio.run(main())
