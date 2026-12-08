# AskDocs

[![CI](https://github.com/tkakashofficial-dev/askdocs/actions/workflows/ci.yml/badge.svg)](https://github.com/tkakashofficial-dev/askdocs/actions/workflows/ci.yml)

Ask questions about your PDFs and spreadsheets and get answers with page citations. An agentic
RAG app: it decides whether a question needs the documents, the tables or both, searches with
hybrid retrieval and a reranker, lets the database do the maths, and checks its own answer
against the sources before you see it.

**Live demo:** _link added after deployment_ · **Stats and evaluation:** `/stats` on the demo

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
    U[Browser<br/>Next.js on Vercel] -- "SSE stream<br/>(AI SDK UI messages)" --> A[FastAPI<br/>Hugging Face Space]
    A --> G{{LangGraph agent}}
    G -- hybrid search + rerank --> P[(Postgres + pgvector<br/>Neon)]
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
| 400 tokens, vector only | 91% | 0.70 | 21 ms |
| 400 tokens, keyword only | 80% | 0.60 | 14 ms |
| 400 tokens, hybrid (old default) | 84% | 0.69 | 16 ms |
| 200 tokens, vector only | 96% | 0.80 | 13 ms |
| 200 tokens, keyword only | 80% | 0.57 | 16 ms |
| 200 tokens, hybrid | 98% | 0.73 | 19 ms |
| 800 tokens, hybrid | 89% | 0.69 | 15 ms |
| 400 tokens, hybrid + reranker | 100% | 0.86 | 1443 ms |
| **200 tokens, hybrid + reranker** (default) | 100% | 0.95 | 644 ms |
| Gemini embeddings, 200, vector only | 98% | 0.86 | 1140 ms |
| Gemini embeddings, 200, hybrid | 98% | 0.77 | 26 ms |

Hit rate@5: share of questions with a passage from an expected page in the top 5. MRR@5: mean of 1/rank of the first such passage (1.0 = always first). Search time includes embedding the question; the Gemini rows need an API call per question (the hybrid row reused the question vectors of the vector-only row, so its time leaves that call out).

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

## Tech stack

| Area | Tools |
|---|---|
| Backend | Python 3.12, FastAPI, LangGraph, LangChain, SQLAlchemy 2 (async), Alembic, Pydantic |
| Retrieval | Postgres 17 + pgvector (HNSW), full-text search, RRF, FastEmbed (bge-small-en-v1.5, ms-marco-MiniLM reranker) |
| Tables | DuckDB, sqlglot |
| LLMs | Groq (gpt-oss-120b / 20b), Google Gemini as fallback, structured output, tool calling |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4, shadcn/ui, Vercel AI SDK |
| Quality | pytest (real Postgres), Ruff, mypy (strict), RAGAS, GitHub Actions, pre-commit |
| Deploy | Docker, Hugging Face Spaces, Neon, Vercel ([docs/deployment.md](docs/deployment.md)) |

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
