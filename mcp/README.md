# AskDocs MCP server

AskDocs also runs as an [MCP](https://modelcontextprotocol.io) server, so Claude Desktop (or any
MCP client) can use your documents and tables as tools. It uses the same code as the web app:
the same hybrid search, the same SQL guard and the same read-only DuckDB sandbox.

Code: [`backend/src/askdocs/mcp_server.py`](../backend/src/askdocs/mcp_server.py) (official MCP
Python SDK, `MCPServer`, stdio transport). Tests: `backend/tests/test_mcp_server.py`.

## Tools

| Tool | What it does |
|---|---|
| `list_files` | The PDFs and tables in the session, with each table's columns and sample rows |
| `search_documents(query, k=5)` | Hybrid search (vector + keyword, RRF); passages with file name and page |
| `run_sql(sql)` | One read-only DuckDB `SELECT` (checked by sqlglot, 200 rows max, 5 s timeout) |

`run_sql` refuses anything else: `DELETE FROM ...` returns `{"error": "Only SELECT queries are allowed."}`.

## Which files it reads

- Default: a local session with the sample files (UAE Labour Law, the fictional Brightline
  handbook and its leave records), created on the first call.
- `ASKDOCS_SESSION_ID=<id>`: the files you uploaded in the web app. The id is the
  `askdocs-session-id` value in your browser's local storage.

## Run it with Claude Desktop

Needs the local database (`docker compose up -d db`) and `uv`. Add this to
`claude_desktop_config.json` (Windows: `%APPDATA%\Claude\`, macOS:
`~/Library/Application Support/Claude/`), with your own path:

```json
{
  "mcpServers": {
    "askdocs": {
      "command": "uv",
      "args": ["run", "--directory", "C:/path/to/askdocs/backend", "askdocs-mcp"]
    }
  }
}
```

Restart Claude Desktop, then ask, for example: "Using askdocs, who worked more overtime than the
handbook allows?" Claude calls `search_documents` for the limit, then `run_sql` with it.

## Try it without Claude Desktop

```bash
cd backend
npx @modelcontextprotocol/inspector uv run askdocs-mcp
```
