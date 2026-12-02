# AskDocs

Chat with your PDFs and data files. Agentic RAG with hybrid search, citations, a grounding check
and a safe SQL tool for tables.

> Work in progress.

## Repository layout

| Folder      | What it holds                                   |
|-------------|-------------------------------------------------|
| `backend/`  | FastAPI API, ingestion, retrieval, LangGraph agent |
| `frontend/` | Next.js chat UI                                 |
| `eval/`     | Gold question set and evaluation scripts        |
| `mcp/`      | MCP server exposing AskDocs as a tool           |
| `docs/`     | Architecture notes and diagrams                 |
