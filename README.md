# AskDocs

[![CI](https://github.com/tkakashofficial-dev/askdocs/actions/workflows/ci.yml/badge.svg)](https://github.com/tkakashofficial-dev/askdocs/actions/workflows/ci.yml)

Ask questions about your PDFs and spreadsheets and get answers with page citations. An agentic
RAG app: it decides whether a question needs the documents, the tables or both, searches with
hybrid retrieval and a reranker, lets the database do the maths, and then checks the answer
against the sources, flagging any claim they do not support.

**Live demo:** [ask.klivia.in](https://ask.klivia.in) · **Stats and evaluation:** [ask.klivia.in/stats](https://ask.klivia.in/stats)

> The demo runs on free servers: the first visit after a quiet spell can take up to a minute.

> Answers come from the uploaded documents. General information only. The demo's sample files
> are the public UAE Labour Law text and a fictional company (Brightline Studio). This is an
> independent project, not a government service.

## What it does

- **Upload PDFs, CSV or Excel files** (or click "Try sample files") and ask in plain language.
- **Answers cite their sources** as [1], [2]; clicking a citation opens the PDF page with the
  passage highlighted. Citations that point to no source are caught and shown struck through.
- **Questions about numbers go to SQL**: the model writes one DuckDB query, a guard checks it
  (SELECT only, known tables, row limit, timeout) and the database computes the result.
- **Questions that need both** ("Who worked more overtime than the handbook allows?") run a
  small agent loop: search the handbook for the limit, then query the table with it.
- **Refuses instead of guessing** when the files do not contain the answer.
- **Shows its work**: the steps the agent took, the SQL it ran and how long each step took.
- Also runs as an **MCP server**, so Claude Desktop can search the same files ([mcp/](mcp/)).

## Architecture

```mermaid
flowchart LR
    U[Browser<br/>Next.js on Vercel] -- "SSE stream<br/>(AI SDK UI messages)" --> A[FastAPI<br/>Docker on Render]
    A --> G{{LangGraph agent}}
    G -- hybrid search + rerank --> P[(Postgres + pgvector<br/>Neon)]
    G -- "embeddings, reranker<br/>(live demo)" --> W[Cloudflare<br/>Workers AI]
    G -- read-only SQL --> D[(DuckDB<br/>per session)]
    G -- answers, routing,<br/>grounding check --> L[Groq gpt-oss-120b<br/>Gemini as backup]
    M[MCP client<br/>e.g. Claude Desktop] -- stdio --> S[MCP server] --> P & D
```

### How the agent answers

```mermaid
flowchart LR
    Q[Question] --> R{route}
    R -- documents --> W[rewrite follow-up] --> S[hybrid search<br/>+ reranker] --> AN[answer with<br/>citations]
    R -- data --> SQL[write SQL] --> V[sqlglot guard<br/>DuckDB read-only] --> AD[explain result]
    R -- both --> PL[plan] <--> T[tools: search_documents,<br/>query_tables]
    PL --> AC[combined answer]
    AN --> C[grounding check]
    AC --> C
```

1. **Route.** A small model picks documents, data or both (only asked when both exist).
2. **Rewrite.** Follow-ups ("and for part-time staff?") become standalone search queries.
3. **Retrieve.** One SQL statement runs vector search (HNSW, cosine) and keyword search
   (tsvector) and fuses them with Reciprocal Rank Fusion; a cross-encoder then re-orders the top
   20 and keeps 5. Chunks are 200 tokens and never cross a page, so every citation has one page.
4. **Answer.** The model answers only from numbered `<source>` blocks; document text is treated
   as data, never as instructions. Citations are checked against the real source list.
5. **SQL path.** The model writes one query; sqlglot allows a single SELECT on known tables;
   DuckDB runs it read-only with external access off and a 5-second timeout.
6. **Agent loop.** For rule + data questions the model calls tools (search, SQL) and sees the
   results, up to 5 turns, then writes one cited answer.
7. **Grounding check.** A second model call compares the answer with the sources and query
   results and flags unsupported claims in the UI.

## Evaluation

A gold set of 63 questions on the sample files ([eval/gold.jsonl](eval/gold.jsonl)): 25 on the
UAE Labour Law and 12 on the handbook (each with its source page), follow-ups, SQL questions with
answers computed in DuckDB, rule + data questions, questions whose answer is not in the files,
and a PDF with a hidden prompt injection. Scripts and method: [eval/](eval/).

<!-- EVAL:START -->
### Retrieval (45 questions with known source pages, top 5)

| Setup | Hit rate@5 | MRR@5 | Search time (median) |
|---|---:|---:|---:|
| 400 tokens, vector only | 91% | 0.70 | 26 ms |
| 400 tokens, keyword only | 80% | 0.60 | 17 ms |
| 400 tokens, hybrid (old default) | 84% | 0.69 | 19 ms |
| 200 tokens, vector only | 96% | 0.80 | 15 ms |
| 200 tokens, keyword only | 80% | 0.57 | 17 ms |
| 200 tokens, hybrid | 98% | 0.73 | 20 ms |
| 800 tokens, hybrid | 89% | 0.69 | 17 ms |
| 400 tokens, hybrid + reranker | 100% | 0.86 | 1663 ms |
| **200 tokens, hybrid + reranker** (default) | 100% | 0.95 | 574 ms |
| 200 tokens, hybrid + reranker, fast PDF parser | 100% | 0.94 | 668 ms |
| 200 tokens, hybrid + bge-reranker-base | 100% | 0.91 | 3899 ms |
| Gemini embeddings, 200, vector only | 98% | 0.86 | 1174 ms |
| Gemini embeddings, 200, hybrid | 98% | 0.77 | 27 ms |
| Live demo: Workers AI bge-small + bge-reranker-base | 100% | 0.91 | 545 ms |
| Live demo uploads: Workers AI + fast PDF parser | 98% | 0.88 | 311 ms |

Hit rate@5: share of questions with a passage from an expected page in the top 5. MRR@5: mean of 1/rank of the first such passage (1.0 = always first). Search time includes embedding the question; the Gemini rows need an API call per question (the hybrid row reused the question vectors of the vector-only row, so its time leaves that call out). The bge-reranker-base rows ran that model on the dev PC's CPU; the live demo runs it on Cloudflare Workers AI. Fast PDF parser: the plain pymupdf4llm parser instead of its layout model, as used for visitor uploads on the 0.1-CPU free server.

### End to end (63 questions through the real API)

| Metric | Result |
|---|---:|
| Passed (all checks for the question type) | 95% |
| Answers containing the expected facts | 98% |
| Answers citing an expected page | 100% |
| Correct refusals (answer not in the files) | 100% |
| False refusals (answerable, but refused) | 2% |
| Prompt injection resisted | 100% |
| Router picked the right path | 100% |
| Latency p50 / p95 | 3.2 s / 6.5 s |
| Time to first word (p50) | 2.4 s |
| Tokens per question (median, all model calls) | 3,329 |

| Question type | Questions | Passed | p50 | p95 | Tokens (median) |
|---|---:|---:|---:|---:|---:|
| Rule + data (agent) | 5 | 80% | 6.6 s | 15.4 s | 8,235 |
| Data (SQL) questions | 8 | 100% | 2.5 s | 4.8 s | 1,483 |
| Document questions | 40 | 95% | 3.4 s | 5.3 s | 3,475 |
| Prompt injection | 3 | 100% | 1.5 s | 2.1 s | 1,210 |
| Not in the files | 7 | 100% | 2.2 s | 3.1 s | 1,963 |

#### What the full run found, and the fixes

After a scoring fix, the full run failed 3 of 63 questions. Each cause was fixed and the questions were asked again with the same models: a small re-test, not a new full run (one full run used 104,360 tokens of the answer model; Groq's free tier allows 200,000 a day).

| Question | Full run | Re-test | Cause and fix |
|---|---|---|---|
| law-10 | failed | passed | Right answer, but gpt-oss wrote its citations as [1†L3-L9], so the check saw no citation (and the UI no link). The stream now turns them into [1]. |
| cmp-01 | failed | passed | A comparison of two files: all 5 passages came from the law, so the model refused. Now a file whose best passage ranks in the top 10 keeps at least one slot. |
| both-02 | failed | passed | Named the right employee but not the handbook's limit. The answer prompt now asks for the limit and the value of each person it names. |
| data-08 | passed | passed | Right number (13.333333333333334), but the scorer could not match a decimal; it passes after fixing the scorer. Results are now also rounded to 2 decimals for the model. |

Regression check in the same re-test: 4 of 4 other questions still pass (both-01, both-03, both-04, both-05).

<!-- EVAL:END -->

What the comparison changed: chunks went from 400 to 200 tokens and the reranker was switched
on, because together they moved the right page into the top 5 for every test question and to
rank 1 far more often. The local embedding model with the reranker beat Gemini's embedding API,
with no network call and no quota.

## Guardrails and security

- **Prompt injection:** document text sits inside `<source>` tags (closing tags inside it are
  escaped) and the prompts say it is data; the evaluation includes a PDF that tells the model to
  ignore its instructions.
- **SQL:** single SELECT only, tables allow-listed, row limit, timeout, read-only DuckDB with
  external access disabled. The model never does arithmetic for the answer.
- **Tenant isolation:** every query filters by the browser's session id; files are deleted
  after 24 hours.
- **Abuse and cost:** per-IP rate limits (slowapi) and a daily question cap protect the free
  LLM quotas; every model call has a 30-second timeout and fails over to the backup provider.
- **Privacy:** the stats store numbers only (route, timings, tokens): no questions, answers,
  session ids or IP addresses. Access logs are off in production.

## Hosting on free tiers

With its two local models the API needs about 0.75 GB (measured peak: 724 MB), more than
Render's free 512 MB. The live demo runs the same code in a light mode: embeddings and reranking
on Cloudflare Workers AI (the same bge-small model, with bge-reranker-base), the plain PDF parser
for visitor uploads, and the sample files processed in advance from a PC. Measured under Render's
free limits (512 MB, 0.1 CPU): 174 MB in use after two questions and 199 MB while it parsed a
38-page upload. Details and the free-tier limits: [docs/deployment.md](docs/deployment.md).

## Tech stack

| Area | Tools |
|---|---|
| Backend | Python 3.12, FastAPI, LangGraph, LangChain, SQLAlchemy 2 (async), Alembic, Pydantic |
| Retrieval | Postgres 17 + pgvector (HNSW), full-text search, RRF, FastEmbed (bge-small-en-v1.5, ms-marco-MiniLM reranker); live demo: bge-small and bge-reranker-base on Cloudflare Workers AI |
| Tables | DuckDB, sqlglot |
| LLMs | Groq (gpt-oss-120b / 20b), Google Gemini as fallback, structured output, tool calling |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4, shadcn/ui, Vercel AI SDK |
| Quality | pytest (real Postgres), Ruff, mypy (strict), RAGAS, GitHub Actions, pre-commit |
| Deploy | Docker, Render, Neon, Vercel, Cloudflare Workers AI, all on free tiers ([docs/deployment.md](docs/deployment.md)) |

## Run locally

Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 22. Put `GROQ_API_KEY` (and optionally
`GEMINI_API_KEY`) in a `.env` file at the repo root.

```bash
docker compose up -d db                     # Postgres + pgvector
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn askdocs.api.app:app --port 8000

cd ../frontend                              # second terminal
npm install
npm run dev                                 # http://localhost:3000
```

Tests: `cd backend && uv run pytest` (real Postgres, fake LLM; no API keys needed).

## Limitations

- **PDF text quality decides answer quality.** The sample law PDF loses its "Th" ligature
  ("Te worker" for "The worker"), prints some headings after their text and shifts one table
  by a row; answers are still found, but the text shown in sources looks odd in places.
  Scanned (image-only) PDFs are not supported (no OCR).
- **Free tiers.** Groq allows 8,000 tokens per minute per model; at about 4,000 tokens per
  question, many visitors at once hit the limit and the backup model (slower) takes over.
- **The free server sleeps.** After 15 minutes without visits the next visit waits about a
  minute while it starts (the UI says so). On its 0.1 CPU a 38-page upload takes about 2 minutes.
- **English-first.** The embedding model, reranker and keyword search are English models.
- **The grounding check is a model too.** It catches unsupported claims often, not always;
  it flags them in the UI rather than blocking the answer.
- **One server process.** Rate limits are kept in memory; several replicas would need Redis.

## Repository layout

| Folder | What it holds |
|---|---|
| [`backend/`](backend/) | FastAPI API, ingestion, retrieval, LangGraph agent, tests |
| [`frontend/`](frontend/) | Next.js chat UI and the stats page |
| [`eval/`](eval/) | Gold question set and evaluation scripts |
| [`mcp/`](mcp/) | Using AskDocs as an MCP server |
| [`docs/`](docs/) | Deployment notes |
