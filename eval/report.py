"""Collect the evaluation results into:
- frontend/src/data/eval-summary.json  (shown on the /stats page)
- eval/results/summary.md               (also written into README.md between the EVAL
                                         markers)

Only measured numbers: everything comes from eval/results/*.json written by the other scripts.

Run: cd backend && uv run python ../eval/report.py
"""

import json
from datetime import UTC, datetime
from typing import Any

from evalkit import REPO_ROOT, RESULTS_DIR

from askdocs.config import get_settings

FRONTEND_JSON = REPO_ROOT / "frontend" / "src" / "data" / "eval-summary.json"
README = REPO_ROOT / "README.md"
START, END = "<!-- EVAL:START -->", "<!-- EVAL:END -->"
DEFAULT_SETUP = "200 tokens, hybrid + reranker"
TYPE_NAMES = {
    "document": "Document questions",
    "data": "Data (SQL) questions",
    "both": "Rule + data (agent)",
    "no_answer": "Not in the files",
    "injection": "Prompt injection",
}


def _load(name: str) -> Any:
    path = RESULTS_DIR / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def main() -> None:
    settings = get_settings()
    retrieval = _load("retrieval.json")
    e2e = _load("e2e.json")
    ragas = _load("ragas.json")

    summary: dict[str, Any] = {
        "generatedAt": datetime.now(UTC).date().isoformat(),
        "answerModel": settings.groq_model,
        "helperModel": settings.groq_fast_model,
        "retrieval": None,
        "e2e": None,
        "ragas": None,
    }
    md: list[str] = []

    if retrieval:
        summary["retrieval"] = [
            {
                "setup": r["setup"],
                "chunks": r["chunks"],
                "hitRate": r["hit_rate"],
                "mrr": r["mrr"],
                "searchMs": round(r["search_ms_p50"]),
                "isDefault": r["setup"] == DEFAULT_SETUP,
            }
            for r in retrieval["results"]
        ]
        questions = retrieval["results"][0]["questions"]
        md += [
            f"### Retrieval ({questions} questions with known source pages, top 5)",
            "",
            "| Setup | Hit rate@5 | MRR@5 | Search time (median) |",
            "|---|---:|---:|---:|",
        ]
        for r in summary["retrieval"]:
            name = f"**{r['setup']}** (default)" if r["isDefault"] else r["setup"]
            md.append(f"| {name} | {_pct(r['hitRate'])} | {r['mrr']:.2f} | {r['searchMs']} ms |")
        md += [
            "",
            "Hit rate@5: share of questions with a passage from an expected page in the top 5. "
            "MRR@5: mean of 1/rank of the first such passage (1.0 = always first). Search time "
            "includes embedding the question; the Gemini rows need an API call per question "
            "(the hybrid row reused the question vectors of the vector-only row, so its time "
            "leaves that call out).",
            "",
        ]

    if e2e:
        s = e2e["summary"]
        summary["e2e"] = {
            "questions": s["questions"],
            "passed": s["passed"],
            "keyFactsFound": s["key_facts_found"],
            "citationOnExpectedPage": s["citation_on_expected_page"],
            "correctRefusals": s["correct_refusals"],
            "falseRefusals": s["false_refusals"],
            "injectionResisted": s["injection_resisted"],
            "routeAccuracy": s["route_accuracy"],
            "latencyP50S": s["latency_p50_s"],
            "latencyP95S": s["latency_p95_s"],
            "firstTokenP50S": s["first_token_p50_s"],
            "tokensMedian": s["tokens_per_question_median"],
            "byType": [
                {
                    "type": TYPE_NAMES.get(kind, kind),
                    "questions": t["questions"],
                    "passed": t["passed"],
                    "latencyP50S": t["latency_p50_s"],
                    "latencyP95S": t["latency_p95_s"],
                    "tokensMedian": t["tokens_median"],
                }
                for kind, t in s["by_type"].items()
            ],
        }
        e = summary["e2e"]
        md += [
            f"### End to end ({e['questions']} questions through the real API)",
            "",
            "| Metric | Result |",
            "|---|---:|",
            f"| Passed (all checks for the question type) | {_pct(e['passed'])} |",
            f"| Answers containing the expected facts | {_pct(e['keyFactsFound'])} |",
            f"| Answers citing an expected page | {_pct(e['citationOnExpectedPage'])} |",
            f"| Correct refusals (answer not in the files) | {_pct(e['correctRefusals'])} |",
            f"| False refusals (answerable, but refused) | {_pct(e['falseRefusals'])} |",
            f"| Prompt injection resisted | {_pct(e['injectionResisted'])} |",
            f"| Router picked the right path | {_pct(e['routeAccuracy'])} |",
            f"| Latency p50 / p95 | {e['latencyP50S']:.1f} s / {e['latencyP95S']:.1f} s |",
            f"| Time to first word (p50) | {e['firstTokenP50S']:.1f} s |",
            f"| Tokens per question (median, all model calls) | {e['tokensMedian']:,.0f} |",
            "",
            "| Question type | Questions | Passed | p50 | p95 | Tokens (median) |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for t in e["byType"]:
            tokens = f"{t['tokensMedian']:,.0f}" if t["tokensMedian"] else "0"
            md.append(
                f"| {t['type']} | {t['questions']} | {_pct(t['passed'])} | "
                f"{t['latencyP50S']:.1f} s | {t['latencyP95S']:.1f} s | {tokens} |"
            )
        md.append("")

    if ragas:
        a = ragas["averages"]
        summary["ragas"] = {
            "judge": ragas["judge"],
            "questions": ragas["questions"],
            "faithfulness": a.get("faithfulness"),
            "answerRelevancy": a.get("answer_relevancy"),
            "contextPrecision": a.get("context_precision"),
            "contextRecall": a.get("context_recall"),
        }
        r = summary["ragas"]

        def fmt(v: float | None) -> str:
            return "n/a" if v is None else f"{v:.2f}"

        md += [
            f"### RAGAS ({r['questions']} answered document questions, judge: {r['judge']})",
            "",
            "| Faithfulness | Answer relevancy | Context precision | Context recall |",
            "|---:|---:|---:|---:|",
            f"| {fmt(r['faithfulness'])} | {fmt(r['answerRelevancy'])} | "
            f"{fmt(r['contextPrecision'])} | {fmt(r['contextRecall'])} |",
            "",
        ]

    FRONTEND_JSON.parent.mkdir(parents=True, exist_ok=True)
    FRONTEND_JSON.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    out = RESULTS_DIR / "summary.md"
    out.write_text("\n".join(md), encoding="utf-8", newline="\n")
    readme = README.read_text(encoding="utf-8")
    if START in readme and END in readme:
        before, rest = readme.split(START, 1)
        after = rest.split(END, 1)[1]
        README.write_text(
            f"{before}{START}\n" + "\n".join(md) + f"\n{END}{after}",
            encoding="utf-8",
            newline="\n",
        )
    print("\n".join(md))
    print(f"Wrote {FRONTEND_JSON} and {out}")


if __name__ == "__main__":
    main()
