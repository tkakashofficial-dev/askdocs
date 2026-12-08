# Deployment (all free tiers)

```
 Browser ──► Vercel (Next.js frontend) ──► Hugging Face Space (FastAPI, Docker) ──► Neon (Postgres + pgvector)
                                                       │
                                                       └──► Groq (main LLM), Gemini (backup LLM)
```

| Part | Host | Free tier notes |
|---|---|---|
| Frontend | Vercel (Hobby) | builds from GitHub on every push to `main` |
| API | Hugging Face Spaces, Docker SDK, CPU basic | 2 vCPU, 16 GB RAM; sleeps after 48 h without visits; disk is wiped on restart |
| Database | Neon (Free) | Postgres 17 with pgvector; compute pauses when idle (first query after a pause is slower) |
| LLM | Groq, Gemini | free API tiers; the daily question cap protects them (`DAILY_QUESTION_CAP`, default 300) |

All four opened from the UAE when checked on 2026-12-08 (huggingface.co, hf.space, neon.tech,
vercel.com, vercel.app, api.groq.com).

## 1. Database: Neon

1. Create a project (Postgres 17, region close to the Space, e.g. AWS Europe).
2. Copy the connection string into the repo's `.env` as `NEON_DATABASE_URL=...`.
   Any form works: `config.normalise_database_url` switches it to asyncpg, turns
   `sslmode=require` into `ssl=require`, drops `channel_binding` and uses the direct host
   instead of `-pooler` (PgBouncer transaction mode breaks asyncpg's prepared statements).
3. Nothing else: the container runs `alembic upgrade head` on start, and the first migration
   runs `CREATE EXTENSION IF NOT EXISTS vector`.

## 2. API: Hugging Face Space

1. Create a Hugging Face access token with **write** permission and put it in `.env` as `HF_TOKEN`.
2. `cd backend && uv run python scripts/deploy_hf_space.py --frontend-url https://<app>.vercel.app`

The script creates `<user>/askdocs-api`, stores `DATABASE_URL`, `GROQ_API_KEY` and
`GEMINI_API_KEY` as Space secrets, sets `CORS_ORIGINS`, and uploads only what the image needs.
The image (`backend/Dockerfile`) downloads the embedding and reranker models at build time,
runs as user 1000 on port 7860, and starts uvicorn with `--proxy-headers` (real client IPs for
rate limits) and `--no-access-log` (no IPs or URLs in logs).

Check: `https://<user>-askdocs-api.hf.space/api/health` returns `{"status":"ok"}`.

The disk is wiped on every restart. Uploaded files are temporary anyway (24-hour cleanup);
the sample-file templates repair themselves at startup (`samples.repair_templates`).

## 3. Frontend: Vercel

1. vercel.com → Add New → Project → import the GitHub repo.
2. Root directory: `frontend`. Framework: Next.js (detected).
3. Environment variable: `NEXT_PUBLIC_API_URL=https://<user>-askdocs-api.hf.space`
4. Deploy. If the Vercel URL differs from the one given to the Space, run the deploy script
   again with the right `--frontend-url` (it only updates `CORS_ORIGINS` and the files).

## Guardrails in production

- Per-IP limits: `RATE_LIMIT_CHAT` (default 10/minute), `RATE_LIMIT_UPLOAD` (30/hour).
- `DAILY_QUESTION_CAP` (default 300, all visitors together) keeps the free LLM quotas safe.
- Uploads: 10 MB, 300 pages, file signatures checked; files and their chunks are deleted after 24 hours.
- Logs and `chat_events` hold no question text, no answers, no session ids and no IP addresses.
