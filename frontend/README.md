# frontend

Next.js (App Router) + TypeScript + Tailwind CSS + shadcn/ui chat UI for AskDocs.
Streaming chat uses the Vercel AI SDK (`useChat`) against the FastAPI backend.

```bash
cp .env.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
npm install
npm run dev                  # http://localhost:3000
npm run lint && npm run build
```
