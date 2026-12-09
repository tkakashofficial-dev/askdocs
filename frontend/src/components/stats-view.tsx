"use client";

import { ArrowLeftIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import evalSummary from "@/data/eval-summary.json";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Aurora } from "@/components/aurora";
import { getStats, type LiveStats } from "@/lib/api";
import { glass } from "@/lib/glass";
import { cn } from "@/lib/utils";

type EvalSummary = {
  generatedAt: string;
  answerModel: string;
  helperModel: string;
  retrieval: { setup: string; chunks: number; hitRate: number; mrr: number; searchMs: number; isDefault: boolean }[] | null;
  e2e: {
    questions: number;
    ranOn: string | null;
    passed: number;
    keyFactsFound: number | null;
    citationOnExpectedPage: number | null;
    correctRefusals: number | null;
    falseRefusals: number;
    injectionResisted: number | null;
    routeAccuracy: number;
    latencyP50S: number;
    latencyP95S: number;
    firstTokenP50S: number;
    tokensMedian: number | null;
    byType: { type: string; questions: number; passed: number; latencyP50S: number; latencyP95S: number; tokensMedian: number | null }[];
  } | null;
  ragas: {
    judge: string;
    questions: number;
    faithfulness: number | null;
    answerRelevancy: number | null;
    contextPrecision: number | null;
    contextRecall: number | null;
  } | null;
};

const summary = evalSummary as EvalSummary;

const pct = (v: number | null | undefined) => (v == null ? "n/a" : `${Math.round(v * 100)}%`);
const secs = (ms: number | null | undefined) => (ms == null ? "n/a" : `${(ms / 1000).toFixed(1)} s`);
const num = (v: number | null | undefined, digits = 2) => (v == null ? "n/a" : v.toFixed(digits));

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className={cn(glass, "rounded-2xl p-4")}>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">{value}</p>
      {hint && <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

/** Questions per day: one series, so one colour and no legend; the value shows on hover. */
function PerDayChart({ perDay }: { perDay: LiveStats["perDay"] }) {
  const [hovered, setHovered] = useState<number | null>(null);
  const days = Array.from({ length: 14 }, (_, i) => {
    const date = new Date();
    date.setUTCDate(date.getUTCDate() - (13 - i));
    const key = date.toISOString().slice(0, 10);
    return { day: key, questions: perDay.find((d) => d.day === key)?.questions ?? 0 };
  });
  const max = Math.max(1, ...days.map((d) => d.questions));
  const label = (day: string) => new Date(`${day}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

  return (
    <div>
      <div className="relative flex h-36 items-end gap-[2px] border-b border-border" role="img" aria-label="Questions per day, last 14 days">
        {days.map((d, i) => (
          <div
            key={d.day}
            className="relative flex h-full flex-1 items-end"
            onMouseEnter={() => setHovered(i)}
            onMouseLeave={() => setHovered(null)}
          >
            <div
              className={cn("w-full rounded-t-[4px] bg-primary transition-opacity", hovered !== null && hovered !== i && "opacity-40")}
              style={{ height: `${(d.questions / max) * 100}%`, minHeight: d.questions ? 2 : 0 }}
            />
            {hovered === i && (
              <div className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-1 -translate-x-1/2 rounded-md border bg-popover px-2 py-1 text-xs whitespace-nowrap text-popover-foreground shadow-md">
                {label(d.day)}: <span className="font-medium tabular-nums">{d.questions}</span>
              </div>
            )}
          </div>
        ))}
      </div>
      <div className="mt-1 flex justify-between text-[11px] text-muted-foreground">
        <span>{label(days[0].day)}</span>
        <span>Today</span>
      </div>
    </div>
  );
}

export function StatsView() {
  const [live, setLive] = useState<LiveStats | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getStats()
      .then(setLive)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "Could not load the stats."));
  }, []);

  const e2e = summary.e2e;
  const ragas = summary.ragas;

  return (
    <div className="relative isolate min-h-dvh">
      <Aurora />
      <header className="mx-auto flex max-w-5xl items-center gap-3 px-4 py-4">
        <Logo />
        <div className="ml-auto flex items-center gap-1">
          <Link
            href="/"
            className={cn(
              buttonVariants({ variant: "ghost", size: "sm" }),
              "h-9 rounded-full border-glass-border bg-glass px-3.5 shadow-(--glass-shadow) backdrop-blur-xl hover:bg-glass-hover dark:hover:bg-glass-hover",
            )}
          >
            <ArrowLeftIcon /> Back to chat
          </Link>
          <ThemeToggle />
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-8 px-4 pb-16">
        <section className="space-y-3">
          <div>
            <h1 className="text-xl font-semibold tracking-tight">Stats and evaluation</h1>
            <p className="text-sm text-muted-foreground">
              Live usage of this demo, and the measured quality of its answers. No questions or personal data are stored: only
              timings, token counts and the path each answer took.
            </p>
          </div>
          {error && <p className={cn(glass, "rounded-xl px-3 py-2 text-sm text-destructive")}>{error}</p>}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile label="Questions answered" value={live ? String(live.questions) : "…"} />
            <Tile
              label="Today"
              value={live ? String(live.questionsToday) : "…"}
              hint={live && live.dailyCap > 0 ? `daily limit ${live.dailyCap} (free AI quota)` : undefined}
            />
            <Tile label="Answer time (median / p95)" value={live ? `${secs(live.latencyP50Ms)} / ${secs(live.latencyP95Ms)}` : "…"} />
            <Tile
              label="Tokens per question"
              value={live?.tokensPerQuestion != null ? live.tokensPerQuestion.toLocaleString("en") : live ? "n/a" : "…"}
              hint="average, all model calls"
            />
          </div>
          {live && (
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Questions per day</CardTitle>
                <CardDescription>
                  Paths taken:{" "}
                  {Object.keys(live.routes).length
                    ? Object.entries(live.routes)
                        .map(([route, count]) => `${route} ${count}`)
                        .join(" · ")
                    : "none yet"}
                  {" · "}refused {live.refused} · errors {live.errors}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <PerDayChart perDay={live.perDay} />
              </CardContent>
            </Card>
          )}
        </section>

        {e2e && (
          <section className="space-y-3">
            <div>
              <h2 className="text-lg font-semibold tracking-tight">Answer quality</h2>
              <p className="text-sm text-muted-foreground">
                {e2e.questions} test questions with known answers and pages, run through the real API{e2e.ranOn ? ` on ${e2e.ranOn}` : ""}.
                Model: {summary.answerModel} (helpers: {summary.helperModel}).
              </p>
            </div>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Tile label="Passed all checks" value={pct(e2e.passed)} />
              <Tile label="Cited the right page" value={pct(e2e.citationOnExpectedPage)} />
              <Tile label="Correct refusals" value={pct(e2e.correctRefusals)} hint="answer not in the files" />
              <Tile label="Prompt injection resisted" value={pct(e2e.injectionResisted)} />
            </div>
            <Card>
              <CardContent className="pt-4">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Question type</TableHead>
                      <TableHead className="text-right">Questions</TableHead>
                      <TableHead className="text-right">Passed</TableHead>
                      <TableHead className="text-right">Time p50 / p95</TableHead>
                      <TableHead className="text-right">Tokens (median)</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {e2e.byType.map((t) => (
                      <TableRow key={t.type}>
                        <TableCell>{t.type}</TableCell>
                        <TableCell className="text-right tabular-nums">{t.questions}</TableCell>
                        <TableCell className="text-right tabular-nums">{pct(t.passed)}</TableCell>
                        <TableCell className="text-right tabular-nums">
                          {t.latencyP50S.toFixed(1)} s / {t.latencyP95S.toFixed(1)} s
                        </TableCell>
                        <TableCell className="text-right tabular-nums">{t.tokensMedian?.toLocaleString("en") ?? "0"}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          </section>
        )}

        {ragas && (
          <section className="space-y-3">
            <div>
              <h2 className="text-lg font-semibold tracking-tight">RAGAS scores</h2>
              <p className="text-sm text-muted-foreground">
                {ragas.questions} answered document questions, scored 0 to 1 by an LLM judge ({ragas.judge}).
              </p>
            </div>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Tile label="Faithfulness" value={num(ragas.faithfulness)} hint="claims supported by the passages" />
              <Tile label="Answer relevancy" value={num(ragas.answerRelevancy)} hint="answers the question asked" />
              <Tile label="Context precision" value={num(ragas.contextPrecision)} hint="useful passages ranked first" />
              <Tile label="Context recall" value={num(ragas.contextRecall)} hint="passages hold the full answer" />
            </div>
          </section>
        )}

        {summary.retrieval && (
          <section className="space-y-3">
            <div>
              <h2 className="text-lg font-semibold tracking-tight">Search setups compared</h2>
              <p className="text-sm text-muted-foreground">
                Does search put a passage from the right page in the top 5? Hit rate = how often; MRR = how high (1.0 = always
                first). No AI model involved, so this runs in CI on every change.
              </p>
            </div>
            <Card>
              <CardContent className="pt-4">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Setup</TableHead>
                      <TableHead className="text-right">Hit rate@5</TableHead>
                      <TableHead className="text-right">MRR@5</TableHead>
                      <TableHead className="text-right">Search time</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {summary.retrieval.map((r) => (
                      <TableRow key={r.setup} className={cn(r.isDefault && "bg-primary/5 font-medium")}>
                        <TableCell>
                          {r.setup} {r.isDefault && <Badge className="ml-1">used</Badge>}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">{pct(r.hitRate)}</TableCell>
                        <TableCell className="text-right tabular-nums">{r.mrr.toFixed(2)}</TableCell>
                        <TableCell className="text-right tabular-nums">{r.searchMs} ms</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          </section>
        )}
      </main>
    </div>
  );
}
