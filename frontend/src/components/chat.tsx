"use client";

import { useChat } from "@ai-sdk/react";
import { DefaultChatTransport } from "ai";
import { PlusIcon, RotateCcwIcon, SquarePenIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Answer } from "@/components/answer";
import { Capsule } from "@/components/capsule";
import { Logo } from "@/components/logo";
import { SourceSheet } from "@/components/source-sheet";
import { LiveStatus } from "@/components/status-line";
import { ThemeToggle } from "@/components/theme-toggle";
import type { Upload } from "@/components/use-uploads";
import { API_URL } from "@/lib/api";
import { getSessionId } from "@/lib/session";
import type { AgentRun, AskDocsMessage, DocumentInfo, Source, StatusUpdate } from "@/lib/types";

const PDF_SUGGESTIONS = [
  "Summarise the key points",
  "What deadlines are mentioned?",
  "List the main rules",
];
const TABLE_SUGGESTIONS = ["Show the first 10 rows", "Which group has the highest total?"];

// Read the clock outside the component: only event handlers call this, never render.
const now = () => performance.now();

interface Props {
  chatKey: number;
  documents: DocumentInfo[];
  uploads: Upload[];
  loadError: string | null;
  onNewChat: () => void;
  onAddFiles: () => void;
  onRemoveFile: (document: DocumentInfo) => void;
}

export function Chat({ chatKey, documents, uploads, loadError, onNewChat, onAddFiles, onRemoveFile }: Props) {
  const [input, setInput] = useState("");
  const [steps, setSteps] = useState<StatusUpdate[]>([]);
  const [runs, setRuns] = useState<Record<string, AgentRun>>({});
  const [openSource, setOpenSource] = useState<Source | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);
  const liveSteps = useRef<StatusUpdate[]>([]);
  const startedAt = useRef(0);

  // One transport per chat. The session header is read at request time (a function), in the browser.
  const [transport] = useState(
    () =>
      new DefaultChatTransport<AskDocsMessage>({
        api: `${API_URL}/api/chat`,
        headers: () => ({ "X-Session-ID": getSessionId() }),
      }),
  );

  const chat = useChat<AskDocsMessage>({
    id: `chat-${chatKey}`,
    transport,
    onData: (part) => {
      if (part.type !== "data-status") return;
      if (liveSteps.current.at(-1)?.step === part.data.step) return;
      liveSteps.current = [...liveSteps.current, part.data];
      setSteps(liveSteps.current);
    },
    onFinish: ({ message }) => {
      const run = { steps: liveSteps.current, ms: now() - startedAt.current };
      setRuns((current) => ({ ...current, [message.id]: run }));
      resetSteps();
    },
    onError: () => resetSteps(),
  });

  const busy = chat.status === "submitted" || chat.status === "streaming";
  const empty = chat.messages.length === 0;
  const ready = documents.filter((d) => d.status === "ready");
  const hasReady = ready.length > 0;
  const hasTable = ready.some((d) => d.kind === "table");
  const hasPdf = ready.some((d) => d.kind === "pdf");
  const waitingForFirstEvent = busy && chat.messages.at(-1)?.role === "user";
  const suggestions = hasTable
    ? hasPdf
      ? [PDF_SUGGESTIONS[0], ...TABLE_SUGGESTIONS]
      : TABLE_SUGGESTIONS
    : PDF_SUGGESTIONS;

  useEffect(() => {
    const element = scrollRef.current;
    // Follow new tokens only while the user is at the bottom.
    if (element && stickToBottom.current) element.scrollTop = element.scrollHeight;
  }, [chat.messages, steps]);

  function resetSteps() {
    liveSteps.current = [];
    setSteps([]);
  }

  function begin() {
    resetSteps();
    startedAt.current = now();
    stickToBottom.current = true;
  }

  function send(text: string) {
    const question = text.trim();
    if (!question || busy) return;
    if (!hasReady) {
      toast(documents.length || uploads.length ? "Your file is still being read. One moment." : "First add a PDF, CSV or Excel file with +");
      return;
    }
    setInput("");
    begin();
    void chat.sendMessage({ text: question });
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex h-14 shrink-0 items-center justify-between px-4 sm:px-6">
        <Logo />
        <div className="flex items-center gap-1">
          {!empty && (
            <button
              type="button"
              onClick={onNewChat}
              className="inline-flex h-9 items-center gap-2 rounded-full px-3 text-sm text-muted-foreground transition hover:bg-muted hover:text-foreground"
            >
              <SquarePenIcon className="size-4" /> <span className="max-sm:sr-only">New chat</span>
            </button>
          )}
          <ThemeToggle />
        </div>
      </header>

      {empty ? (
        <div className="flex flex-1 flex-col items-center justify-end px-5 pb-8 text-center">
          <div className="animate-in duration-700 fade-in slide-in-from-bottom-3">
            <p className="mx-auto mb-6 inline-flex items-center gap-2 rounded-full border bg-card/60 px-3 py-1 text-xs text-muted-foreground">
              <span className="ai-glow-static size-1.5 rounded-full" /> Answers only from your files, with sources
            </p>
            <h1 className="font-serif text-[44px] leading-[1.05] tracking-tight text-balance sm:text-6xl">
              Ask your files <em className="text-muted-foreground">anything</em>
            </h1>
          </div>
        </div>
      ) : (
        <div
          ref={scrollRef}
          onScroll={(e) => {
            const el = e.currentTarget;
            stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
          }}
          className="flex-1 overflow-y-auto"
        >
          <div className="mx-auto flex max-w-2xl flex-col gap-10 px-5 pt-6 pb-16">
            {chat.messages.map((message, index) => {
              if (message.role === "user") {
                return (
                  <div
                    key={message.id}
                    className="ml-auto max-w-[85%] animate-in rounded-[22px] bg-muted px-4 py-2.5 text-[15.5px] leading-7 whitespace-pre-wrap duration-300 fade-in slide-in-from-bottom-2"
                  >
                    {message.parts.map((p) => (p.type === "text" ? p.text : "")).join("")}
                  </div>
                );
              }
              const live = busy && index === chat.messages.length - 1;
              return (
                <div key={message.id} className="space-y-3">
                  {live && <LiveStatus steps={steps} />}
                  <Answer message={message} streaming={live} run={runs[message.id]} onOpenSource={setOpenSource} />
                </div>
              );
            })}

            {waitingForFirstEvent && <LiveStatus steps={steps} />}

            {chat.error && (
              <div className="flex items-center gap-3 rounded-2xl bg-destructive/8 px-4 py-3 text-sm">
                <p className="flex-1">{chat.error.message || "Something went wrong."}</p>
                <button
                  type="button"
                  onClick={() => {
                    begin();
                    void chat.regenerate();
                  }}
                  className="inline-flex h-8 items-center gap-1.5 rounded-full bg-foreground px-3 text-xs font-medium text-background"
                >
                  <RotateCcwIcon className="size-3.5" /> Try again
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Same position in the tree in both layouts, so the capsule (and its focus) survives the first send. */}
      <div className="relative px-3 sm:px-5">
        {!empty && (
          <div className="pointer-events-none absolute inset-x-0 -top-10 h-10 bg-linear-to-t from-background to-transparent" />
        )}
        {loadError && (
          <p className="mx-auto mb-2 max-w-2xl px-4 text-xs text-destructive">Can&apos;t reach the server: {loadError}</p>
        )}
        <Capsule
          value={input}
          onChange={setInput}
          onSend={() => send(input)}
          onStop={() => void chat.stop()}
          onAddFiles={onAddFiles}
          onRemoveFile={onRemoveFile}
          documents={documents}
          uploads={uploads}
          busy={busy}
          canSend={hasReady && input.trim().length > 0}
          autoFocus
        />
      </div>

      {empty ? (
        <div className="flex flex-[1.2] flex-col items-center px-5 pt-5">
          {hasReady ? (
            <div className="flex animate-in flex-wrap justify-center gap-2 duration-700 fade-in">
              {suggestions.map((text) => (
                <button
                  key={text}
                  type="button"
                  onClick={() => send(text)}
                  className="h-9 rounded-full border bg-card/60 px-4 text-sm text-muted-foreground transition hover:border-foreground/20 hover:bg-card hover:text-foreground"
                >
                  {text}
                </button>
              ))}
            </div>
          ) : (
            documents.length === 0 &&
            uploads.length === 0 && (
              <div className="flex animate-in flex-col items-center gap-3 duration-700 fade-in">
                <button
                  type="button"
                  onClick={onAddFiles}
                  className="inline-flex h-10 items-center gap-2 rounded-full bg-foreground px-5 text-sm font-medium text-background shadow-capsule transition hover:opacity-90 active:scale-[0.98]"
                >
                  <PlusIcon className="size-4" /> Add your first file
                </button>
                <p className="text-xs text-muted-foreground">
                  PDF, CSV or Excel<span className="max-sm:hidden"> · or drop it anywhere on this page</span>
                </p>
              </div>
            )
          )}
        </div>
      ) : null}

      <footer className="px-5 pt-2.5 pb-3 text-center text-[11px] leading-4 text-balance text-muted-foreground">
        Answers come from the uploaded documents. General information only.
        {empty && (
          <span className="block sm:inline">
            {" "}
            Files are deleted after 24 hours. Don&apos;t upload private documents: free AI services may use the data.
          </span>
        )}
      </footer>

      <SourceSheet source={openSource} onClose={() => setOpenSource(null)} />
    </div>
  );
}
