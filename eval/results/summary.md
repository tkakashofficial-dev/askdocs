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
