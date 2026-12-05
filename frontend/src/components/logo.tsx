/** A dark disc with the AI-glow colours at its centre, plus the wordmark. */
export function Logo() {
  return (
    <div className="flex items-center gap-2">
      <span className="flex size-6 items-center justify-center rounded-full bg-foreground">
        <span className="ai-glow-static size-2.5 rounded-full" />
      </span>
      <span className="font-serif text-[22px] leading-none tracking-tight">AskDocs</span>
    </div>
  );
}
