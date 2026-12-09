"use client";

import { ChevronDownIcon, CodeIcon, DatabaseIcon, TriangleAlertIcon } from "lucide-react";
import { useState } from "react";

import type { SqlResult } from "@/lib/types";
import { cn } from "@/lib/utils";

function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return value.toLocaleString(undefined, { maximumFractionDigits: 4 });
  return String(value);
}

export function SqlResultView({ result }: { result: SqlResult }) {
  const [showSql, setShowSql] = useState(false);
  const rowCount = result.rows?.length ?? 0;
  // Right-align number columns (header and values), like a spreadsheet.
  const numeric = (result.columns ?? []).map((_, j) => typeof result.rows?.[0]?.[j] === "number");

  return (
    <div className="overflow-hidden rounded-2xl border bg-card shadow-(--glass-shadow) backdrop-blur-xl">
      <div className="flex items-center gap-2 border-b bg-muted/40 px-3 py-2">
        <div className="flex size-6 items-center justify-center rounded-md bg-emerald-500/10 text-emerald-600 ring-1 ring-emerald-500/20 dark:text-emerald-400">
          <DatabaseIcon className="size-3.5" />
        </div>
        <p className="text-xs font-medium">
          {result.error ? "Query failed" : "Query result"}
          {!result.error && (
            <span className="ml-1.5 font-normal text-muted-foreground">
              {rowCount} {rowCount === 1 ? "row" : "rows"}
              {result.truncated && " (first rows only)"}
            </span>
          )}
        </p>
        <button
          type="button"
          onClick={() => setShowSql((s) => !s)}
          className="ml-auto inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs text-muted-foreground transition hover:bg-background hover:text-foreground"
        >
          <CodeIcon className="size-3" /> SQL
          <ChevronDownIcon className={cn("size-3 transition-transform", showSql && "rotate-180")} />
        </button>
      </div>

      {showSql && (
        <div className="border-b bg-muted/20 px-3 py-2.5">
          <p className="mb-1.5 text-[11px] text-muted-foreground">The database did the maths. This read-only query was run:</p>
          <pre className="overflow-x-auto font-mono text-xs leading-5 text-foreground/90">{result.sql}</pre>
        </div>
      )}

      {result.error && (
        <p className="flex items-start gap-2 px-3 py-2.5 text-xs text-destructive">
          <TriangleAlertIcon className="mt-px size-3.5 shrink-0" /> {result.error}
        </p>
      )}

      {result.columns && result.rows && (
        <div className="max-h-72 overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-glass-strong backdrop-blur-xl">
              <tr>
                {result.columns.map((column, j) => (
                  <th
                    key={column}
                    className={cn(
                      "border-b px-3 py-2 text-left text-xs font-medium whitespace-nowrap text-muted-foreground",
                      numeric[j] && "text-right",
                    )}
                  >
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {result.rows.map((row, i) => (
                <tr key={i} className="transition-colors hover:bg-muted/40">
                  {row.map((cell, j) => (
                    <td
                      key={j}
                      className={cn(
                        "border-b px-3 py-2 whitespace-nowrap",
                        typeof cell === "number" && "text-right font-medium tabular-nums",
                      )}
                    >
                      {formatCell(cell)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
