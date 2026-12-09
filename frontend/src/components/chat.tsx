"use client";

import { useChat } from "@ai-sdk/react";
import { DefaultChatTransport } from "ai";
import {
  ArrowUpIcon,
  ArrowUpRightIcon,
  CloudUploadIcon,
  DatabaseIcon,
  FileTextIcon,
  FlaskConicalIcon,
  HashIcon,
  Loader2Icon,
  ListChecksIcon,
  MessageSquareTextIcon,
  QuoteIcon,
  RotateCcwIcon,
  ScaleIcon,
  ShieldCheckIcon,
  SparklesIcon,
  SquareIcon,
  TableIcon,
  TimerIcon,
  TriangleAlertIcon,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import { LiveTrace, TraceSummary } from "@/components/agent-steps";
import { Answer } from "@/components/answer";
import { LogoMark } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { API_URL } from "@/lib/api";
import { getSessionId } from "@/lib/session";
import type { AgentRun, AskDocsMessage, Source, TimedStep } from "@/lib/types";
import { cn } from "@/lib/utils";

interface Suggestion {
  icon: LucideIcon;
  text: string;
}

const PDF_SUGGESTIONS: Suggestion[] = [
  { icon: SparklesIcon, text: "Summarise the key points of my documents" },
  { icon: TimerIcon, text: "What deadlines or time limits are mentioned?" },
  { icon: ListChecksIcon, text: "List the main rules and requirements" },
  { icon: HashIcon, text: "Which amounts or numbers are mentioned?" },
];

// Questions that work well on the sample files (UAE Labour Law PDF, handbook PDF, leave records CSV).
const SAMPLE_SUGGESTIONS: Suggestion[] = [
  { icon: SparklesIcon, text: "What does the UAE Labour Law say about annual leave?" },
  { icon: HashIcon, text: "How is end-of-service gratuity calculated?" },
  { icon: TimerIcon, text: "Can I work from home on Mondays?" },
  { icon: ListChecksIcon, text: "Does the handbook give less annual leave than UAE law?" },
  { icon: TableIcon, text: "Who worked the most overtime last month?" },
  // Needs both files: the multi-step agent reads the limit in the PDF, then queries the CSV.
  { icon: ScaleIcon, text: "Who worked more overtime than the handbook allows?" },
];

const TABLE_SUGGESTIONS: Suggestion[] = [
  { icon: TableIcon, text: "Show the first 10 rows of my table" },
  { icon: DatabaseIcon, text: "Which group has the highest total?" },
];

const CAPABILITIES: Suggestion[] = [
  { icon: QuoteIcon, text: "Page citations" },
  { icon: ShieldCheckIcon, text: "Grounding check" },
  { icon: DatabaseIcon, text: "SQL for tables" },
];

const HOW_IT_WORKS: (Suggestion & { title: string })[] = [
  { icon: CloudUploadIcon, title: "Upload", text: "Add a PDF, CSV or Excel file" },
  { icon: MessageSquareTextIcon, title: "Ask", text: "Ask a question in plain English" },
  { icon: QuoteIcon, title: "Check", text: "Click a citation to see the exact passage" },
];

// Read the clock outside the component: only event handlers call this, never render.
const now = () => performance.now();

interface Props {
  chatKey: number;
  readyCount: number;
  hasPdf: boolean;
  hasTable: boolean;
  hasSamples: boolean;
  hasAnyFiles: boolean;
  loadingSamples: boolean;
  activeChunkId: string | null;
  onOpenFiles: () => void;
  onOpenSource: (source: Source) => void;
  onLoadSamples: () => void;
}

export function Chat(props: Props) {
  const { chatKey, readyCount, hasPdf, hasTable, hasSamples, onOpenFiles, onOpenSource } = props;
  const [input, setInput] = useState("");
  const [steps, setSteps] = useState<TimedStep[]>([]);
  const [runs, setRuns] = useState<Record<string, AgentRun>>({});
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);
  const liveSteps = useRef<TimedStep[]>([]);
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
      const last = liveSteps.current.at(-1);
      if (last?.step === part.data.step) return;
      liveSteps.current = [...liveSteps.current, { ...part.data, at: now() }];
      setSteps(liveSteps.current);
    },
    onFinish: ({ message }) => {
      const run = { steps: liveSteps.current, startedAt: startedAt.current, endedAt: now() };
      setRuns((current) => ({ ...current, [message.id]: run }));
      resetSteps();
    },
    onError: () => resetSteps(),
  });
  const busy = chat.status === "submitted" || chat.status === "streaming";
  const lastMessage = chat.messages.at(-1);
  const waitingForFirstEvent = busy && lastMessage?.role === "user";

  useEffect(() => {
    const element = scrollRef.current;
    // Follow new tokens only while the user is at the bottom; never scroll the empty-state hero.
    if (element && stickToBottom.current && chat.messages.length > 0) element.scrollTop = element.scrollHeight;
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
    setInput("");
    begin();
    void chat.sendMessage({ text: question });
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    send(input);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send(input);
    }
  }

  const suggestions = hasSamples
    ? SAMPLE_SUGGESTIONS
    : hasTable
    ? hasPdf
      ? [...PDF_SUGGESTIONS.slice(0, 2), ...TABLE_SUGGESTIONS]
      : TABLE_SUGGESTIONS
    : PDF_SUGGESTIONS;
  const hasReady = readyCount > 0;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div
        ref={scrollRef}
        onScroll={(e) => {
          const el = e.currentTarget;
          stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}
        className="flex-1 overflow-y-auto"
      >
        <div className="mx-auto flex max-w-3xl flex-col gap-8 px-4 pt-4 pb-10 md:px-6">
          {chat.messages.length === 0 && (
            <div className="flex animate-in flex-col items-center pt-[8vh] text-center duration-500 fade-in slide-in-from-bottom-2">
              <div className="relative">
                <div className="bg-brand absolute inset-0 rounded-3xl opacity-40 blur-2xl" />
                <LogoMark className="relative size-14 rounded-2xl" />
              </div>
              <h1 className="mt-6 text-3xl font-semibold tracking-tight text-balance sm:text-4xl">
                Ask your documents <span className="text-brand">anything</span>
              </h1>
              <p className="mt-3 max-w-md text-[15px] text-balance text-muted-foreground">
                Answers come only from your files, with page citations you can check in one click.
              </p>
              <div className="mt-5 flex flex-wrap justify-center gap-2">
                {CAPABILITIES.map(({ icon: Icon, text }) => (
                  <span
                    key={text}
                    className="inline-flex items-center gap-1.5 rounded-full border bg-card/70 px-3 py-1 text-xs font-medium text-muted-foreground shadow-xs backdrop-blur"
                  >
                    <Icon className="size-3.5 text-primary" /> {text}
                  </span>
                ))}
              </div>

              {hasReady ? (
                <div className="mt-10 grid w-full max-w-2xl gap-2.5 sm:grid-cols-2">
                  {suggestions.map(({ icon: Icon, text }) => (
                    <button
                      key={text}
                      type="button"
                      onClick={() => send(text)}
                      className="group flex items-center gap-3 rounded-xl border bg-card/70 p-3.5 text-left text-sm shadow-xs backdrop-blur transition hover:-translate-y-px hover:border-primary/40 hover:shadow-md"
                    >
                      <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary ring-1 ring-primary/15">
                        <Icon className="size-4" />
                      </span>
                      <span className="flex-1">{text}</span>
                      <ArrowUpRightIcon className="size-4 text-muted-foreground opacity-0 transition group-hover:opacity-100" />
                    </button>
                  ))}
                </div>
              ) : (
                <>
                  {!props.hasAnyFiles && (
                    <div className="mt-8 flex flex-col items-center gap-2">
                      <Button
                        size="lg"
                        disabled={props.loadingSamples}
                        onClick={props.onLoadSamples}
                        className="bg-brand h-10 rounded-full px-5 text-brand-foreground shadow-lg shadow-primary/25 transition hover:brightness-110"
                      >
                        {props.loadingSamples ? <Loader2Icon className="animate-spin" /> : <FlaskConicalIcon />}
                        Try with sample files
                      </Button>
                      <p className="text-xs text-muted-foreground">
                        The public UAE Labour Law, plus a fictional company handbook and leave records. Independent demo, not a government service.
                      </p>
                    </div>
                  )}
                  <div className="mt-8 grid w-full max-w-2xl gap-2.5 sm:grid-cols-3">
                    {HOW_IT_WORKS.map(({ icon: Icon, title, text }, index) => (
                      <div key={title} className="rounded-xl border bg-card/70 p-4 text-left shadow-xs backdrop-blur">
                        <div className="flex items-center justify-between">
                          <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary ring-1 ring-primary/15">
                            <Icon className="size-4" />
                          </span>
                          <span className="text-xs font-semibold text-muted-foreground/60">0{index + 1}</span>
                        </div>
                        <p className="mt-3 text-sm font-semibold">{title}</p>
                        <p className="mt-0.5 text-xs leading-5 text-muted-foreground">{text}</p>
                      </div>
                    ))}
                  </div>
                  <Button className="bg-brand mt-6 text-brand-foreground md:hidden" onClick={onOpenFiles}>
                    <CloudUploadIcon /> Add files
                  </Button>
                </>
              )}
            </div>
          )}

          {chat.messages.map((message, index) => {
            if (message.role === "user") {
              return (
                <div key={message.id} className="flex animate-in justify-end duration-300 fade-in slide-in-from-bottom-1">
                  <div className="max-w-[85%] rounded-2xl rounded-br-md bg-primary/8 px-4 py-2.5 text-[15px] leading-7 whitespace-pre-wrap ring-1 ring-primary/12">
                    {message.parts.map((p) => (p.type === "text" ? p.text : "")).join("")}
                  </div>
                </div>
              );
            }
            const isLive = busy && index === chat.messages.length - 1;
            const run = runs[message.id];
            return (
              <div key={message.id} className="flex gap-3.5">
                <LogoMark className="mt-0.5 size-7 rounded-lg" />
                <div className="min-w-0 flex-1 space-y-3">
                  {isLive && <LiveTrace steps={steps} />}
                  <Answer
                    message={message}
                    streaming={isLive}
                    activeChunkId={props.activeChunkId}
                    onOpenSource={onOpenSource}
                  />
                  {!isLive && run && <TraceSummary run={run} />}
                </div>
              </div>
            );
          })}

          {waitingForFirstEvent && (
            <div className="flex gap-3.5">
              <LogoMark className="mt-0.5 size-7 animate-pulse rounded-lg" />
              <div className="min-w-0 flex-1">
                <LiveTrace steps={steps} />
              </div>
            </div>
          )}

          {chat.error && (
            <div className="flex items-start gap-3 rounded-xl border border-destructive/30 bg-destructive/5 p-3.5">
              <TriangleAlertIcon className="mt-0.5 size-4 shrink-0 text-destructive" />
              <p className="flex-1 text-sm">{chat.error.message || "Something went wrong."}</p>
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  begin();
                  void chat.regenerate();
                }}
              >
                <RotateCcwIcon /> Retry
              </Button>
            </div>
          )}
        </div>
      </div>

      <div className="px-3 pb-3 md:px-6 md:pb-5">
        <form onSubmit={onSubmit} className="mx-auto max-w-3xl">
          <div className="rounded-2xl border bg-card/90 shadow-xl shadow-primary/5 backdrop-blur transition focus-within:border-primary/40 focus-within:ring-4 focus-within:ring-primary/10">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              placeholder={hasReady ? "Ask anything about your files…" : "Upload a file to start asking…"}
              rows={1}
              maxLength={2000}
              aria-label="Your question"
              className="field-sizing-content block max-h-48 min-h-14 w-full resize-none bg-transparent px-4 pt-4 pb-1 text-[15px] outline-none placeholder:text-muted-foreground/80"
            />
            <div className="flex items-center gap-2 px-3 pb-3">
              <button
                type="button"
                onClick={onOpenFiles}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs text-muted-foreground transition md:pointer-events-none",
                  hasReady && "border-primary/20 bg-primary/5 text-primary",
                )}
              >
                <FileTextIcon className="size-3.5" />
                {hasReady ? `${readyCount} ${readyCount === 1 ? "file" : "files"} ready` : "No files yet"}
              </button>
              <span className="ml-auto hidden text-[11px] text-muted-foreground sm:block">
                <kbd className="font-sans font-medium">Enter</kbd> to send ·{" "}
                <kbd className="font-sans font-medium">Shift + Enter</kbd> new line
              </span>
              {busy ? (
                <button
                  type="button"
                  onClick={() => void chat.stop()}
                  aria-label="Stop"
                  className="flex size-8 items-center justify-center rounded-lg bg-foreground text-background transition hover:opacity-80 max-sm:ml-auto"
                >
                  <SquareIcon className="size-3.5 fill-current" />
                </button>
              ) : (
                <button
                  type="submit"
                  aria-label="Send"
                  disabled={!input.trim() || !hasReady}
                  className="bg-brand flex size-8 items-center justify-center rounded-lg text-brand-foreground shadow-md shadow-primary/30 transition hover:brightness-110 disabled:opacity-35 disabled:shadow-none max-sm:ml-auto"
                >
                  <ArrowUpIcon className="size-4" strokeWidth={2.5} />
                </button>
              )}
            </div>
          </div>
          <p className="mt-2 text-center text-[11px] text-muted-foreground">
            Answers come from the uploaded documents. General information only.
          </p>
        </form>
      </div>

    </div>
  );
}
