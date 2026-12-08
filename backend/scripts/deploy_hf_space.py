"""Deploy the API to a Hugging Face Space (Docker SDK, free CPU).

Reads from the repo's .env (values are never printed):
  HF_TOKEN            a Hugging Face access token with write permission
  NEON_DATABASE_URL   the Neon connection string (any form Neon shows works, see config.py)
  GROQ_API_KEY, GEMINI_API_KEY

What it does:
1. creates the Space <your-user>/askdocs-api if it does not exist (public, Docker SDK)
2. stores the keys as Space secrets (encrypted, not visible in the Space files or logs)
3. uploads only what the Docker image needs (Dockerfile, pyproject.toml, uv.lock, alembic.ini,
   migrations/, demo/, src/) plus a README with the Space settings (sdk: docker, port 7860)

Run: cd backend && uv run python scripts/deploy_hf_space.py --frontend-url https://<app>.vercel.app
"""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from dotenv import dotenv_values
from huggingface_hub import HfApi

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
SPACE_NAME = "askdocs-api"
FILES = ("Dockerfile", "pyproject.toml", "uv.lock", "alembic.ini", ".dockerignore")
FOLDERS = ("migrations", "demo", "src")

SPACE_README = """---
title: AskDocs API
emoji: 📄
colorFrom: indigo
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
short_description: API for AskDocs, agentic RAG with page citations
---

# AskDocs API

Backend of AskDocs: ask questions about PDFs and tables and get answers with page citations.
FastAPI, LangGraph, Postgres + pgvector (Neon), DuckDB. Health check: `/api/health`.

Answers come from the uploaded documents. General information only.
"""


def stage(target: Path) -> None:
    for name in FILES:
        shutil.copy2(BACKEND / name, target / name)
    for name in FOLDERS:
        shutil.copytree(
            BACKEND / name, target / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
        )
    (target / "README.md").write_text(SPACE_README, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frontend-url", required=True, help="allowed browser origin (CORS)")
    args = parser.parse_args()

    env = {**dotenv_values(REPO_ROOT / ".env"), **dotenv_values(BACKEND / ".env")}
    missing = [k for k in ("HF_TOKEN", "NEON_DATABASE_URL", "GROQ_API_KEY") if not env.get(k)]
    if missing:
        raise SystemExit(f"Missing in .env: {', '.join(missing)}")

    api = HfApi(token=env["HF_TOKEN"])
    user = api.whoami()["name"]
    repo_id = f"{user}/{SPACE_NAME}"
    api.create_repo(repo_id, repo_type="space", space_sdk="docker", exist_ok=True)

    secrets = {
        "DATABASE_URL": env["NEON_DATABASE_URL"],
        "GROQ_API_KEY": env["GROQ_API_KEY"],
        "GEMINI_API_KEY": env.get("GEMINI_API_KEY"),
    }
    for key, value in secrets.items():
        if value:
            api.add_space_secret(repo_id, key, value)
    origins = sorted({args.frontend_url.rstrip("/"), "http://localhost:3000"})
    api.add_space_variable(repo_id, "CORS_ORIGINS", json.dumps(origins))

    with tempfile.TemporaryDirectory() as tmp:
        stage(Path(tmp))
        api.upload_folder(
            folder_path=tmp,
            repo_id=repo_id,
            repo_type="space",
            commit_message="Deploy AskDocs API",
            delete_patterns="**",  # remove files that are no longer part of the image
        )

    subdomain = repo_id.lower().replace("/", "-").replace("_", "-").replace(".", "-")
    print(f"Space:  https://huggingface.co/spaces/{repo_id}")
    print(f"API:    https://{subdomain}.hf.space/api/health  (first build takes a few minutes)")


if __name__ == "__main__":
    main()
