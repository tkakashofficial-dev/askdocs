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
