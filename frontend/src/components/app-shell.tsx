"use client";

import { ChartColumnIcon, MenuIcon, SquarePenIcon } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { Aurora } from "@/components/aurora";
import { Chat } from "@/components/chat";
import { DocumentViewer } from "@/components/document-viewer";
import { DocumentsPanel } from "@/components/documents-panel";
import { Logo } from "@/components/logo";
import { ServerWakeNotice } from "@/components/server-wake-notice";
import { ThemeToggle } from "@/components/theme-toggle";
import { useDocuments } from "@/components/use-documents";
import { useMediaQuery } from "@/components/use-media-query";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { loadSampleFiles } from "@/lib/api";
import { glass, glassIconButton, glassStrong } from "@/lib/glass";
import type { Source } from "@/lib/types";
import { cn } from "@/lib/utils";

const SAMPLE_FILES = ["uae-labour-law.pdf", "brightline-handbook.pdf", "brightline-leave-records.csv"];

export function AppShell() {
  const { documents, loadError, refresh } = useDocuments();
  const [chatKey, setChatKey] = useState(0);
  const [filesOpen, setFilesOpen] = useState(false);
  const [source, setSource] = useState<Source | null>(null);
  const [opened, setOpened] = useState(0); // new viewer state for every click, even on the same source
  const [loadingSamples, setLoadingSamples] = useState(false);
  // Wide screens show the page next to the chat; smaller ones open it in a sheet.
  const wide = useMediaQuery("(min-width: 1280px)");
  const ready = documents.filter((d) => d.status === "ready");

  function newChat() {
    setChatKey((k) => k + 1);
    setFilesOpen(false);
    setSource(null);
  }

  async function loadSamples() {
    setLoadingSamples(true);
    try {
      await loadSampleFiles();
      await refresh();
      setFilesOpen(false);
      toast.success("Sample files added.");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not load the sample files.");
    } finally {
      setLoadingSamples(false);
    }
  }

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="px-4 pt-4 pb-4">
        <Logo />
      </div>
      <div className="px-3">
        <Button
          variant="ghost"
          className="h-10 w-full justify-start gap-2 rounded-xl border-glass-border bg-glass px-3 shadow-(--glass-shadow) hover:bg-glass-hover dark:hover:bg-glass-hover"
          onClick={newChat}
        >
          <SquarePenIcon /> New chat
        </Button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col px-3 pt-6 pb-3">
        <DocumentsPanel
          documents={documents}
          loadError={loadError}
          loadingSamples={loadingSamples}
          onChanged={() => void refresh()}
          onLoadSamples={() => void loadSamples()}
        />
      </div>
      <div className="border-t px-3 py-2">
        <Link
          href="/stats"
          className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm text-muted-foreground transition-colors hover:bg-glass-hover hover:text-foreground"
        >
          <ChartColumnIcon className="size-4" /> Stats and evaluation
        </Link>
      </div>
    </div>
  );

  function openSource(next: Source) {
    setSource(next);
    setOpened((n) => n + 1);
  }

  const viewer = source && <DocumentViewer key={opened} source={source} onClose={() => setSource(null)} />;

  return (
    <div className="relative isolate flex h-dvh">
      <Aurora />
      {/* While a page is open, the sidebar steps aside unless the screen is very wide: the answer keeps the most room. */}
      <aside
        className={cn("hidden w-[300px] shrink-0 py-3 pl-3 md:block", source && wide && "md:hidden min-[112.5rem]:block")}
      >
        <div className={cn(glass, "glass-rim relative h-full rounded-2xl")}>{sidebar}</div>
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-2 px-3 py-3 md:px-5">
          <Button
            variant="ghost"
            size="icon"
            className={cn(glassIconButton, "md:hidden")}
            aria-label="Open files"
            onClick={() => setFilesOpen(true)}
          >
            <MenuIcon />
          </Button>
          <div className={cn("md:hidden", source && wide && "md:block min-[112.5rem]:hidden")}>
            <Logo />
          </div>
          <div className="ml-auto flex items-center gap-2">
            <Button
              variant="ghost"
              size="icon"
              className={cn(glassIconButton, "md:hidden")}
              aria-label="New chat"
              onClick={newChat}
            >
              <SquarePenIcon />
            </Button>
            <ThemeToggle />
          </div>
        </header>
        <ServerWakeNotice />
        <Chat
          key={chatKey}
          chatKey={chatKey}
          readyCount={ready.length}
          hasPdf={ready.some((d) => d.kind === "pdf")}
          hasTable={ready.some((d) => d.kind === "table")}
          hasSamples={SAMPLE_FILES.every((name) => ready.some((d) => d.filename === name))}
          hasAnyFiles={documents.length > 0}
          loadingSamples={loadingSamples}
          activeChunkId={source?.chunkId ?? null}
          onOpenFiles={() => setFilesOpen(true)}
          onOpenSource={openSource}
          onLoadSamples={() => void loadSamples()}
        />
      </main>

      {wide && viewer && (
        <section className="w-[38%] max-w-[640px] min-w-[440px] shrink-0 animate-in py-3 pr-3 duration-300 fade-in slide-in-from-right-6">
          <div className={cn(glassStrong, "h-full overflow-hidden rounded-2xl")}>{viewer}</div>
        </section>
      )}

      <Sheet open={!wide && source !== null} onOpenChange={(open) => !open && setSource(null)}>
        <SheetContent
          side="right"
          showCloseButton={false}
          className={cn(glassStrong, "gap-0 p-0 data-[side=right]:w-full data-[side=right]:sm:max-w-xl")}
        >
          <SheetTitle className="sr-only">Source page</SheetTitle>
          {!wide && viewer}
        </SheetContent>
      </Sheet>

      <Sheet open={filesOpen} onOpenChange={setFilesOpen}>
        <SheetContent side="left" className={cn(glassStrong, "w-[300px] p-0")}>
          <SheetTitle className="sr-only">Files</SheetTitle>
          {sidebar}
        </SheetContent>
      </Sheet>
    </div>
  );
}
