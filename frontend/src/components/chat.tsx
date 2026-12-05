"use client";

import { useChat } from "@ai-sdk/react";
import { DefaultChatTransport } from "ai";
import { ArrowUpIcon, Loader2Icon, SquareIcon } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import { Answer } from "@/components/answer";
import { SourceSheet } from "@/components/source-sheet";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { API_URL } from "@/lib/api";
import { getSessionId } from "@/lib/session";
import type { AskDocsMessage, Source, StatusUpdate } from "@/lib/types";

const SUGGESTIONS = [
  "How many days of annual leave does an employee get?",
  "What is the maximum probation period?",
  "Summarise the rules on overtime pay.",
];

interface Props {
  hasReadyDocuments: boolean;
  chatKey: number;
}

export function Chat({ hasReadyDocuments, chatKey }: Props) {
  const [input, setInput] = useState("");
  const [status, setStatus] = useState<StatusUpdate | null>(null);
  const [openSource, setOpenSource] = useState<Source | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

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
      if (part.type === "data-status") setStatus(part.data);
    },
    onFinish: () => setStatus(null),
    onError: () => setStatus(null),
  });
  const busy = chat.status === "submitted" || chat.status === "streaming";

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [chat.messages, status]);

  function send(text: string) {
    const question = text.trim();
    if (!question || busy) return;
    setInput("");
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

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-6">
          {chat.messages.length === 0 && (
            <div className="flex flex-col items-center gap-4 py-12 text-center">
              <h2 className="text-xl font-semibold">Ask a question about your files</h2>
              <p className="max-w-md text-sm text-muted-foreground">
                {hasReadyDocuments
                  ? "Answers come only from your documents, with page citations you can click."
                  : "Upload a PDF, CSV or Excel file first. Then ask anything about it."}
              </p>
              {hasReadyDocuments && (
                <div className="flex flex-wrap justify-center gap-2">
                  {SUGGESTIONS.map((s) => (
                    <Button key={s} variant="outline" size="sm" onClick={() => send(s)}>
                      {s}
                    </Button>
                  ))}
                </div>
              )}
            </div>
          )}

          {chat.messages.map((message) =>
            message.role === "user" ? (
              <div key={message.id} className="ml-auto max-w-[85%] rounded-2xl bg-primary px-4 py-2 text-primary-foreground">
                {message.parts.map((p) => (p.type === "text" ? p.text : "")).join("")}
              </div>
            ) : (
              <div key={message.id} className="max-w-full">
                <Answer message={message} onOpenSource={setOpenSource} />
              </div>
            ),
          )}

          {busy && (
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2Icon className="size-4 animate-spin" />
              {status?.label ?? "Thinking..."}
            </div>
          )}

          {chat.error && (
            <Alert variant="destructive">
              <AlertDescription className="flex items-center justify-between gap-4">
                <span>{chat.error.message || "Something went wrong."}</span>
                <Button size="sm" variant="outline" onClick={() => void chat.regenerate()}>
                  Retry
                </Button>
              </AlertDescription>
            </Alert>
          )}
          <div ref={bottomRef} />
        </div>
      </div>

      <form onSubmit={onSubmit} className="border-t bg-background p-3">
        <div className="mx-auto flex max-w-3xl items-end gap-2">
          <Textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder={hasReadyDocuments ? "Ask about your files..." : "Upload a PDF to start"}
            rows={1}
            maxLength={2000}
            className="max-h-40 min-h-10 resize-none"
            aria-label="Your question"
          />
          {busy ? (
            <Button type="button" size="icon-lg" variant="secondary" onClick={() => void chat.stop()} aria-label="Stop">
              <SquareIcon />
            </Button>
          ) : (
            <Button type="submit" size="icon-lg" disabled={!input.trim()} aria-label="Send">
              <ArrowUpIcon />
            </Button>
          )}
        </div>
      </form>

      <SourceSheet source={openSource} onClose={() => setOpenSource(null)} />
    </div>
  );
}
