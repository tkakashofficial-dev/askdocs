"use client";

import { MenuIcon, SquarePenIcon } from "lucide-react";
import { useState } from "react";

import { Chat } from "@/components/chat";
import { DocumentsPanel } from "@/components/documents-panel";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { useDocuments } from "@/components/use-documents";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";

export function AppShell() {
  const { documents, loadError, refresh } = useDocuments();
  const [chatKey, setChatKey] = useState(0);
  const [filesOpen, setFilesOpen] = useState(false);
  const ready = documents.filter((d) => d.status === "ready");

  function newChat() {
    setChatKey((k) => k + 1);
    setFilesOpen(false);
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
        <DocumentsPanel documents={documents} loadError={loadError} onChanged={() => void refresh()} />
      </div>
    </div>
  );

  return (
    <div className="flex h-dvh bg-background">
      <aside className="hidden w-[300px] shrink-0 border-r bg-sidebar md:block">{sidebar}</aside>

      <main className="app-glow flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-1 px-3 py-2.5 md:px-5">
          <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open files" onClick={() => setFilesOpen(true)}>
            <MenuIcon />
          </Button>
          <div className="md:hidden">
            <Logo />
          </div>
          <div className="ml-auto flex items-center gap-1">
            <Button variant="ghost" size="icon" className="md:hidden" aria-label="New chat" onClick={newChat}>
              <SquarePenIcon />
            </Button>
            <ThemeToggle />
          </div>
        </header>
        <Chat
          key={chatKey}
          chatKey={chatKey}
          readyCount={ready.length}
          hasPdf={ready.some((d) => d.kind === "pdf")}
          hasTable={ready.some((d) => d.kind === "table")}
          onOpenFiles={() => setFilesOpen(true)}
        />
      </main>

      <Sheet open={filesOpen} onOpenChange={setFilesOpen}>
        <SheetContent side="left" className="w-[300px] bg-sidebar p-0">
          <SheetTitle className="sr-only">Files</SheetTitle>
          {sidebar}
        </SheetContent>
      </Sheet>
    </div>
  );
}
