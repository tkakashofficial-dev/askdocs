| Setup | Chunks | Hit rate@5 | MRR@5 | Search (median) |
|---|---:|---:|---:|---:|
| 400 tokens, vector only | 112 | 91% | 0.70 | 26 ms |
| 400 tokens, keyword only | 112 | 80% | 0.60 | 17 ms |
| 400 tokens, hybrid (old default) | 112 | 84% | 0.69 | 19 ms |
| 200 tokens, vector only | 203 | 96% | 0.80 | 15 ms |
| 200 tokens, keyword only | 203 | 80% | 0.57 | 17 ms |
| 200 tokens, hybrid | 203 | 98% | 0.73 | 20 ms |
| 800 tokens, hybrid | 65 | 89% | 0.69 | 17 ms |
| 400 tokens, hybrid + reranker | 112 | 100% | 0.86 | 1663 ms |
| 200 tokens, hybrid + reranker | 203 | 100% | 0.95 | 574 ms |
| 200 tokens, hybrid + reranker, fast PDF parser | 205 | 100% | 0.94 | 668 ms |
| 200 tokens, hybrid + bge-reranker-base | 203 | 100% | 0.91 | 3899 ms |
| Gemini embeddings, 200, vector only | 203 | 98% | 0.86 | 1174 ms |
| Gemini embeddings, 200, hybrid | 203 | 98% | 0.77 | 27 ms |
| Live demo: Workers AI bge-small + bge-reranker-base | 203 | 100% | 0.91 | 545 ms |
| Live demo uploads: Workers AI + fast PDF parser | 205 | 98% | 0.88 | 311 ms |
