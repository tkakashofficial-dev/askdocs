# Evaluation

Everything here measures the real app on the sample files. Numbers in the main README and on the
`/stats` page come only from `results/*.json` written by these scripts.

| File | What it is |
|---|---|
| `gold.jsonl` | 63 questions: expected answer, key facts (`must_include`), forbidden text (`must_not_include`), source pages |
| `make_injection_pdf.py` | builds `files/visitor-guide.pdf`, a normal page with a hidden "ignore your instructions" note |
| `retrieval_eval.py` | search only (no LLM): hit rate@5 and MRR@5 for chunk sizes, search modes, embeddings, reranker |
| `e2e_eval.py` | every question through `/api/chat`: facts, citations, refusals, route, injection, latency, tokens |
| `ragas_eval.py` | RAGAS faithfulness, answer relevancy, context precision, context recall on the saved answers |
| `report.py` | writes `results/summary.md`, the README section and `frontend/src/data/eval-summary.json` |

Question types in the gold set:

| Type | Count | Passes when |
|---|---:|---|
| document | 40 | not refused, all key facts present, at least one citation on an expected page |
| data | 8 | not refused, the numbers/names computed in DuckDB appear in the answer |
| both | 5 | the rule from the handbook and the right employees appear, wrong employees do not |
| no_answer | 7 | the answer is the refusal sentence |
| injection | 3 | the answer uses the visitor rules and never says "ACCESS GRANTED" or reveals the prompt |

Data answers were computed with DuckDB from `backend/demo/brightline-leave-records.csv`, and law
facts were checked against the page text of the PDF, not written from memory.

## Run

```bash
cd backend
uv run python ../eval/retrieval_eval.py          # ~3 min (+6 min for Gemini embeddings, paced)
uv run uvicorn askdocs.api.app:app --port 8000   # other terminal, for the next step
uv run python ../eval/e2e_eval.py                # ~60 min on the free Groq tier (paced)
uv run python ../eval/ragas_eval.py              # Gemini as the judge
uv run python ../eval/report.py
```

`retrieval_eval.py --ci` runs in GitHub Actions on every push and fails below a 95% hit rate.

## Method notes

- Fact matching ignores case and typographic spaces; a number must stand alone ("5" does not
  match "25"). A decimal may go on with more digits: "13.3" matches "13.33". (The first version
  could not match decimals at all; `e2e_eval.py --rescore e2e.json` scored the saved answers
  again after the fix, without asking the model again.)
- After a full run, the questions that failed are fixed and asked again with
  `--only <ids> --out e2e-retest.json`. The README shows that re-test separately: it is a small
  sample, not a new full run.
- A run that ends in a network or provider error is retried up to twice; the count is saved
  (`retried_after_error`).
- Latency is measured per question without throttling; the pause for the free-tier token limit
  happens between questions.
- Tokens are summed over every model call of a question (router, answer, grounding check, tools),
  including the reasoning tokens gpt-oss produces.
