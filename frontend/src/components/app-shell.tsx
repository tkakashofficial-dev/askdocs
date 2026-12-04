"use client";

import { FolderOpenIcon, MessageSquarePlusIcon } from "lucide-react";
import { useState } from "react";

import { Chat } from "@/components/chat";
import { DocumentsPanel } from "@/components/documents-panel";
import { ThemeToggle } from "@/components/theme-toggle";
import { useDocuments } from "@/components/use-documents";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";

export function AppShell() {
  const { documents, loadError, refresh } = useDocuments();
  const [chatKey, setChatKey] = useState(0);
  const [filesOpen, setFilesOpen] = useState(false);
  const hasReadyDocuments = documents.some((d) => d.status === "ready");
  const panel = <DocumentsPanel documents={documents} loadError={loadError} onChanged={() => void refresh()} />;

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex items-center gap-2 border-b px-4 py-2">
        <Button variant="ghost" size="icon" className="md:hidden" aria-label="Your files" onClick={() => setFilesOpen(true)}>
          <FolderOpenIcon />
        </Button>
        <div className="flex-1">
          <h1 className="font-semibold leading-tight">AskDocs</h1>
          <p className="hidden text-xs text-muted-foreground sm:block">Chat with your PDFs. Every answer cites its source.</p>
        </div>
        <Button variant="ghost" size="sm" onClick={() => setChatKey((k) => k + 1)}>
          <MessageSquarePlusIcon /> New chat
        </Button>
        <ThemeToggle />
      </header>

      <p className="border-b bg-muted/50 px-4 py-1.5 text-center text-xs text-muted-foreground">
        Answers come from the uploaded documents. General information only. Don&apos;t upload private documents:
        free AI services may use the data.
      </p>

      <div className="flex min-h-0 flex-1">
        <aside className="hidden w-80 shrink-0 border-r md:block">{panel}</aside>
        <main className="min-w-0 flex-1">
          <Chat key={chatKey} chatKey={chatKey} hasReadyDocuments={hasReadyDocuments} />
        </main>
      </div>

      <Sheet open={filesOpen} onOpenChange={setFilesOpen}>
        <SheetContent side="left" className="p-0">
          <SheetTitle className="sr-only">Your files</SheetTitle>
          {panel}
        </SheetContent>
      </Sheet>
    </div>
  );
}
