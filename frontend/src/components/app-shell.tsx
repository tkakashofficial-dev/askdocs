"use client";

import { ChartColumnIcon, MenuIcon, SquarePenIcon } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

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
        <Button variant="outline" className="h-9 w-full justify-start gap-2 bg-background shadow-xs" onClick={newChat}>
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
          className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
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
    <div className="flex h-dvh bg-background">
      {/* While a page is open on a laptop-sized screen, the sidebar steps aside to give it room. */}
      <aside
        className={cn(
          "hidden w-[300px] shrink-0 border-r bg-sidebar md:block",
          source && wide && "md:hidden 2xl:block",
        )}
      >
        {sidebar}
      </aside>

      <main className="app-glow flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-1 px-3 py-2.5 md:px-5">
          <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open files" onClick={() => setFilesOpen(true)}>
            <MenuIcon />
          </Button>
          <div className={cn("md:hidden", source && wide && "md:block 2xl:hidden")}>
            <Logo />
          </div>
          <div className="ml-auto flex items-center gap-1">
            <Button variant="ghost" size="icon" className="md:hidden" aria-label="New chat" onClick={newChat}>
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
        <section className="w-[44%] max-w-[760px] min-w-[440px] shrink-0 animate-in border-l shadow-2xl shadow-black/5 duration-300 fade-in slide-in-from-right-6">
          {viewer}
        </section>
      )}

      <Sheet open={!wide && source !== null} onOpenChange={(open) => !open && setSource(null)}>
        <SheetContent
          side="right"
          showCloseButton={false}
          className="gap-0 p-0 data-[side=right]:w-full data-[side=right]:sm:max-w-xl"
        >
          <SheetTitle className="sr-only">Source page</SheetTitle>
          {!wide && viewer}
        </SheetContent>
      </Sheet>

      <Sheet open={filesOpen} onOpenChange={setFilesOpen}>
        <SheetContent side="left" className="w-[300px] bg-sidebar p-0">
          <SheetTitle className="sr-only">Files</SheetTitle>
          {sidebar}
        </SheetContent>
      </Sheet>
    </div>
  );
}
