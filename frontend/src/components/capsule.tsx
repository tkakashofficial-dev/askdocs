"use client";

import { ArrowUpIcon, PlusIcon, SquareIcon } from "lucide-react";
import type { FormEvent, KeyboardEvent } from "react";

import { FileChips } from "@/components/file-chips";
import type { Upload } from "@/components/use-uploads";
import type { DocumentInfo } from "@/lib/types";
import { cn } from "@/lib/utils";

interface Props {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
  onAddFiles: () => void;
  onRemoveFile: (document: DocumentInfo) => void;
  documents: DocumentInfo[];
  uploads: Upload[];
  busy: boolean;
  canSend: boolean;
  autoFocus?: boolean;
}

/** The one place the user acts: files, question and send, together in a single capsule. */
export function Capsule(props: Props) {
  const { value, onChange, onSend, onStop, onAddFiles, onRemoveFile, documents, uploads, busy, canSend } = props;
  const hasFiles = documents.length > 0 || uploads.length > 0;

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    onSend();
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      onSend();
    }
  }

  return (
    <div className="relative mx-auto w-full max-w-2xl">
      {/* The AI glow: a rotating colour ring behind the capsule, visible only while the agent works. */}
      <div
        aria-hidden
        className={cn(
          "pointer-events-none absolute -inset-[1.5px] rounded-[30px] opacity-0 transition-opacity duration-700",
          busy && "opacity-100",
        )}
      >
        <div className="ai-glow absolute inset-0 rounded-[inherit]" />
        <div className="ai-glow absolute inset-2 rounded-[inherit] opacity-60 blur-2xl" />
      </div>

      <form
        onSubmit={onSubmit}
        className={cn(
          "relative rounded-[28px] border bg-card shadow-capsule transition-[border-color,box-shadow] duration-300",
          "focus-within:border-foreground/20",
          busy && "border-transparent",
        )}
      >
        {hasFiles && (
          <div className="px-3 pt-3">
            <FileChips documents={documents} uploads={uploads} onRemove={onRemoveFile} />
          </div>
        )}
        <div className="flex items-end gap-1.5 p-2">
          <button
            type="button"
            onClick={onAddFiles}
            aria-label="Add files"
            title="Add a PDF, CSV or Excel file"
            className="flex size-10 shrink-0 items-center justify-center rounded-full text-muted-foreground transition hover:bg-muted hover:text-foreground"
          >
            <PlusIcon className="size-5" />
          </button>
          <textarea
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder={hasFiles ? "Ask anything about your files" : "Add a file with +, then ask anything"}
            rows={1}
            maxLength={2000}
            autoFocus={props.autoFocus}
            aria-label="Your question"
            className="field-sizing-content block max-h-44 min-h-10 flex-1 resize-none bg-transparent py-2.5 text-base outline-none placeholder:text-muted-foreground/70"
          />
          {busy ? (
            <button
              type="button"
              onClick={onStop}
              aria-label="Stop"
              className="flex size-10 shrink-0 items-center justify-center rounded-full bg-foreground text-background transition hover:opacity-80"
            >
              <SquareIcon className="size-3.5 fill-current" />
            </button>
          ) : (
            <button
              type="submit"
              aria-label="Send"
              disabled={!canSend}
              className="flex size-10 shrink-0 items-center justify-center rounded-full bg-foreground text-background transition hover:opacity-85 active:scale-95 disabled:bg-muted disabled:text-muted-foreground/60"
            >
              <ArrowUpIcon className="size-[18px]" strokeWidth={2.4} />
            </button>
          )}
        </div>
      </form>
    </div>
  );
}
