"use client";

import { useRef, useState } from "react";

import { Chat } from "@/components/chat";
import { DropOverlay } from "@/components/drop-overlay";
import { useDocuments } from "@/components/use-documents";
import { useUploads } from "@/components/use-uploads";

export function AppShell() {
  const { documents, loadError, refresh } = useDocuments();
  const { uploads, upload, remove } = useUploads(() => void refresh());
  const fileInput = useRef<HTMLInputElement>(null);
  const [chatKey, setChatKey] = useState(0);

  return (
    <div className="flex h-dvh flex-col">
      <Chat
        key={chatKey}
        chatKey={chatKey}
        documents={documents}
        uploads={uploads}
        loadError={loadError}
        onNewChat={() => setChatKey((k) => k + 1)}
        onAddFiles={() => fileInput.current?.click()}
        onRemoveFile={(document) => void remove(document)}
      />
      <input
        ref={fileInput}
        type="file"
        accept=".pdf,.csv,.xlsx"
        multiple
        className="hidden"
        onChange={(e) => {
          if (e.target.files?.length) void upload(e.target.files);
          e.target.value = "";
        }}
      />
      <DropOverlay onFiles={(files) => void upload(files)} />
    </div>
  );
}
