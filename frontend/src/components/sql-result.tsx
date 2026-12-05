"use client";

import { ChevronDownIcon, TriangleAlertIcon } from "lucide-react";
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
    <div className="overflow-hidden rounded-2xl border bg-card">
      {result.error && (
        <p className="flex items-start gap-2 px-4 py-3 text-sm text-destructive">
          <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" /> {result.error}
        </p>
      )}

      {result.columns && result.rows && (
        <div className="max-h-80 overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-card">
              <tr>
                {result.columns.map((column, j) => (
                  <th
                    key={column}
                    className={cn(
                      "border-b px-4 py-2.5 text-left text-xs font-medium whitespace-nowrap text-muted-foreground",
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
                <tr key={i} className="border-b last:border-0">
                  {row.map((cell, j) => (
                    <td
                      key={j}
                      className={cn("px-4 py-2.5 whitespace-nowrap", numeric[j] && "text-right font-medium tabular-nums")}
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

      <div className="flex items-center gap-2 border-t bg-muted/30 px-4 py-2 text-xs text-muted-foreground">
        <span>
          {result.error ? "Query failed" : `${rowCount} ${rowCount === 1 ? "row" : "rows"}`}
          {result.truncated && " · first rows only"}
        </span>
        <button
          type="button"
          onClick={() => setShowSql((s) => !s)}
          className="ml-auto inline-flex items-center gap-1 rounded-full px-2 py-0.5 transition hover:bg-muted hover:text-foreground"
        >
          {showSql ? "Hide SQL" : "Show SQL"}
          <ChevronDownIcon className={cn("size-3 transition-transform", showSql && "rotate-180")} />
        </button>
      </div>
      {showSql && (
        <div className="border-t bg-muted/30 px-4 py-3">
          <p className="mb-1.5 text-[11px] text-muted-foreground">The database did the maths with this read-only query:</p>
          <pre className="overflow-x-auto font-mono text-xs leading-5">{result.sql}</pre>
        </div>
      )}
    </div>
  );
}
