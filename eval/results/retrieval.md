| Setup | Chunks | Hit rate@5 | MRR@5 | Search (median) |
|---|---:|---:|---:|---:|
| 400 tokens, vector only | 112 | 91% | 0.70 | 21 ms |
| 400 tokens, keyword only | 112 | 80% | 0.60 | 14 ms |
| 400 tokens, hybrid (old default) | 112 | 84% | 0.69 | 16 ms |
| 200 tokens, vector only | 203 | 96% | 0.80 | 13 ms |
| 200 tokens, keyword only | 203 | 80% | 0.57 | 16 ms |
| 200 tokens, hybrid | 203 | 98% | 0.73 | 19 ms |
| 800 tokens, hybrid | 65 | 89% | 0.69 | 15 ms |
| 400 tokens, hybrid + reranker | 112 | 100% | 0.86 | 1443 ms |
| 200 tokens, hybrid + reranker | 203 | 100% | 0.95 | 644 ms |
| Gemini embeddings, 200, vector only | 203 | 98% | 0.86 | 1140 ms |
| Gemini embeddings, 200, hybrid | 203 | 98% | 0.77 | 26 ms |
