"use client";

import { LoaderCircleIcon } from "lucide-react";
import { useEffect, useState } from "react";

import { API_URL } from "@/lib/api";
import { glass } from "@/lib/glass";
import { cn } from "@/lib/utils";

// The public API runs on a free server that sleeps when nobody uses it; the first visit wakes it
// (up to about a minute). Without this notice the page would just look stuck.
const SLOW_MS = 2500;
const RETRY_MS = 3000;
const GIVE_UP_MS = 120_000;

type ServerState = "ok" | "waking" | "down";

export function ServerWakeNotice() {
  const [state, setState] = useState<ServerState>("ok");

  useEffect(() => {
    let stopped = false;
    const started = Date.now();
    const slow = setTimeout(() => {
      if (!stopped) setState("waking");
    }, SLOW_MS);

    async function ping(): Promise<void> {
      while (!stopped) {
        try {
          const response = await fetch(`${API_URL}/api/health`, {
            cache: "no-store",
            signal: AbortSignal.timeout(70_000),
          });
          if (stopped) return;
          if (response.ok) {
            stopped = true;
            clearTimeout(slow);
            setState("ok");
            return;
          }
        } catch {
          // Still starting (or offline): try again below.
        }
        if (Date.now() - started > GIVE_UP_MS) {
          if (!stopped) setState("down");
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, RETRY_MS));
      }
    }

    void ping();
    return () => {
      stopped = true;
      clearTimeout(slow);
    };
  }, []);

  if (state === "ok") return null;
  return (
    <div
      role="status"
      className={cn(glass, "mx-3 mb-2 flex items-center gap-2 rounded-xl px-3 py-2 text-sm text-muted-foreground md:mx-5")}
    >
      {state === "waking" ? (
        <>
          <LoaderCircleIcon className="size-4 shrink-0 animate-spin" />
          Starting the free server. The first visit can take up to a minute.
        </>
      ) : (
        "The server is not answering. Please try again in a few minutes."
      )}
    </div>
  );
}
