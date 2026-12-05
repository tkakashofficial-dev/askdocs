"use client";

import { DatabaseIcon } from "lucide-react";

import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { SqlResult } from "@/lib/types";

function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return value.toLocaleString(undefined, { maximumFractionDigits: 4 });
  return String(value);
}

export function SqlResultView({ result }: { result: SqlResult }) {
  return (
    <div className="space-y-2 rounded-lg border p-3">
      <details>
        <summary className="flex cursor-pointer items-center gap-1.5 text-xs font-medium text-muted-foreground">
          <DatabaseIcon className="size-3.5" /> SQL that was run (the database did the maths)
        </summary>
        <pre className="mt-2 overflow-x-auto rounded-md bg-muted p-2 font-mono text-xs">{result.sql}</pre>
      </details>
      {result.error && <p className="text-xs text-destructive">{result.error}</p>}
      {result.columns && result.rows && (
        <div className="max-h-72 overflow-auto">
          <Table>
            <TableHeader>
              <TableRow>
                {result.columns.map((c) => (
                  <TableHead key={c}>{c}</TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {result.rows.map((row, i) => (
                <TableRow key={i}>
                  {row.map((cell, j) => (
                    <TableCell key={j} className="tabular-nums">
                      {formatCell(cell)}
                    </TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {result.truncated && (
            <p className="mt-1 text-xs text-muted-foreground">Showing the first {result.rows.length} rows.</p>
          )}
        </div>
      )}
    </div>
  );
}
