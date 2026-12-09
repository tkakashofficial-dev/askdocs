# Deployment (all free, no card)

```
 Browser ──► Vercel (Next.js, ask.klivia.in) ──► Render free (FastAPI in Docker) ──► Neon (Postgres + pgvector)
                                                        ├──► Cloudflare Workers AI (embeddings + reranker)
                                                        └──► Groq (answers), Gemini (backup)
```

## Why this shape

With its two ONNX models in memory (bge-small embeddings, ms-marco-MiniLM reranker) the API
needs about 0.75 GB: measured in Docker, 454 MB after start and 724 MB at the peak while it
processed the 38-page sample PDF. A 512 MB container was killed for running out of memory, with
or without the reranker. Free hosts with 1 GB or more now need a paid plan or a card (Hugging
Face Docker Spaces on free CPU need PRO since September 2026).

So the public demo runs a light version of the same code:

- `EMBEDDING_PROVIDER=cloudflare`: the same model, bge-small-en-v1.5, run by Cloudflare
  Workers AI (`pooling: cls`, like FastEmbed). Chunks are still sized with the local tokenizer.
- `RERANK_PROVIDER=cloudflare`: bge-reranker-base on Workers AI. Measured on Workers AI with
  the sample files: hit rate@5 100%, MRR@5 0.91, median search 545 ms including both network
  calls (the local default, ms-marco-MiniLM: 100%, 0.95). Workers AI's bge-small vectors match
  FastEmbed's (cosine similarity 0.9998 on a test question).
- `WARM_MODELS=false`: the image has no model files; the ONNX runtime is never imported.
- `PDF_LAYOUT=false`: visitor PDFs use pymupdf4llm's plain parser. Measured on the 38-page
  sample law: 58 CPU-seconds with the layout model, 9.7 with the plain parser, and at 0.1 CPU
  the layout model had not finished the file after 16 minutes. Retrieval changes a little: with
  local models, hit rate@5 100% and MRR@5 0.94 (layout model: 100%, 0.95); with Workers AI, 98%
  and 0.88 (one handbook question missed; layout model: 100%, 0.91).
- The sample PDFs are processed once on a PC (`backend/scripts/prepare_samples.py`, with the
  layout model and Workers AI embeddings) and stored in Neon, so the free server only copies them
  for each visitor.

Measured in Docker with Render's free limits (`--memory=512m --cpus=0.1`): the light image, a
local Postgres with the sample templates already stored, Groq for answers, and a local stand-in
for Workers AI with the same JSON format (so Workers AI's own response time is not included).

| Step | Result | Memory in use |
|---|---|---|
| Start, until `/api/health` answers | 47 to 82 s | 169 MB |
| "Try sample files" | all 3 files ready in 4 s | 170 MB |
| A question comparing both PDFs | correct, 10.8 s (first word at 9.1 s) | |
| A SQL question on the CSV | correct, 3.6 s | 174 MB |
| A visitor uploads the 38-page PDF (plain parser) | ready in 114 s | 199 MB (216 MB highest, page cache included) |

Before the sample templates were stored in advance, the same container was still parsing the
first sample PDF with the layout model after 16 minutes.

Free tiers used:

| Part | Host | Free tier notes |
|---|---|---|
| Frontend | Vercel (Hobby) | builds from GitHub on every push to `main`; custom domain `ask.klivia.in` |
| API | Render free web service (Docker) | 512 MB, 0.1 CPU; sleeps after 15 min without visits (the next visit waits about a minute; the UI says so); 750 free hours a month **per workspace** |
| Database | Neon (Free) | Postgres 17 with pgvector; pauses when idle (the first query after a pause is slower) |
| Embeddings, reranker | Cloudflare Workers AI (Free) | 10,000 neurons a day. Estimated from token counts and the price list: a question about 1 neuron (reranking 20 passages), embedding the 38-page PDF about 61 |
| LLM | Groq, Gemini | free API tiers; the daily question cap protects them (`DAILY_QUESTION_CAP`, default 300) |

## 1. Database: Neon

1. New project `askdocs`, Postgres 17, region **AWS Europe Central 1 (Frankfurt)** (the same
   region as the Render service).
2. Copy the connection string. Any form works: `config.normalise_database_url` switches it to
   asyncpg, turns `sslmode=require` into `ssl=require`, drops `channel_binding` and uses the
   direct host instead of `-pooler` (PgBouncer transaction mode breaks asyncpg's prepared
   statements).
3. Put it in the `.env` file at the repo root as `NEON_DATABASE_URL=...` (for step 3).
   The tables are created by step 3 and by the container on start (`alembic upgrade head`; the
   first migration runs `CREATE EXTENSION IF NOT EXISTS vector`).

## 2. Embeddings and reranker: Cloudflare Workers AI

1. Cloudflare dashboard → **Workers AI** → **Use REST API**.
2. Copy the **Account ID**.
3. **Create a Workers AI API Token** (the template has the right permissions:
   Workers AI Read and Edit). Copy the token; Cloudflare shows it once.
4. Put both in the `.env` file at the repo root:
   `CLOUDFLARE_ACCOUNT_ID=...` and `CLOUDFLARE_API_TOKEN=...`

## 3. Sample files: processed once, from your PC

```bash
cd backend
uv run python scripts/prepare_samples.py
```

It creates the tables in Neon, parses the sample PDFs with the layout model, embeds them on
Workers AI and stores them as templates (measured on the dev PC: 33 s, 203 chunks). Run it again
with `--rebuild` after changing the chunker or the sample files.

## 4. API: Render

Use a workspace of its own: free hours are counted per workspace, and if they run out Render
stops every free service in it until the next month.

1. Render → new workspace → **New** → **Blueprint** → connect GitHub → pick this repository.
2. Render reads [`render.yaml`](../render.yaml) and asks for the secret values:

   | Key | Value |
   |---|---|
   | `DATABASE_URL` | the Neon connection string |
   | `GROQ_API_KEY`, `GEMINI_API_KEY` | your API keys |
   | `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | from step 2 |
   | `CORS_ORIGINS` | `["https://ask.klivia.in"]` plus the Vercel address, e.g. `["https://ask.klivia.in","https://askdocs.vercel.app"]` |

3. Apply. The first deploy builds the image. The sample files are already in Neon (step 3).
4. Check: `https://<service>.onrender.com/api/health` returns `{"status":"ok"}`.

The disk is wiped on every restart. Uploaded files are temporary anyway (24-hour cleanup).
The sample PDFs are restored from `backend/demo` at startup (`samples.repair_templates`), and a
visitor who is faster than that gets the file straight from `backend/demo` (`samples.clone_pdf`).

## 5. Frontend: Vercel

1. Vercel → **Add New** → **Project** → import the GitHub repo.
2. Root directory: `frontend`. Framework: Next.js (detected).
3. Environment variable: `NEXT_PUBLIC_API_URL=https://<service>.onrender.com`
4. Deploy.

## 6. Domain: ask.klivia.in

1. Vercel → the project → **Settings** → **Domains** → add `ask.klivia.in`.
2. Vercel shows one DNS record (a CNAME for `ask`). Add exactly that record where the DNS for
   klivia.in is managed. Only add it: the other records serve the Klivia app.
3. When Vercel shows "Valid Configuration", HTTPS is ready.

## Measure the live setup

With `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` in `.env`:

```bash
cd backend
uv run python ../eval/retrieval_eval.py --only "Live demo: Workers AI bge-small + bge-reranker-base;Live demo uploads: Workers AI + fast PDF parser"
uv run python ../eval/report.py
```

## Guardrails in production

- Per-IP limits: `RATE_LIMIT_CHAT` (default 10/minute), `RATE_LIMIT_UPLOAD` (30/hour).
- `DAILY_QUESTION_CAP` (default 300, all visitors together) keeps the free LLM quotas safe.
- Uploads: 10 MB, 300 pages, file signatures checked; files and their chunks are deleted after 24 hours.
- Logs and `chat_events` hold no question text, no answers, no session ids and no IP addresses.

## Other hosts

The full image (models inside, `WARM_MODELS=true`) runs anywhere with about 1 GB of memory.
`backend/scripts/deploy_hf_space.py` deploys it to a Hugging Face Space (needs a PRO account
since September 2026).
