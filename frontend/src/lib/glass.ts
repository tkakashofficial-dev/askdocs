// Frosted-glass surfaces: a translucent fill, a blur of what is behind and a light edge.
// The colours and shadows are CSS variables in globals.css (light and dark values).
// Plain Tailwind classes, so cn() merges them with overrides like any other class.

/** Panels and cards that float over the aurora background. */
export const glass =
  "border border-glass-border bg-glass shadow-(--glass-shadow) backdrop-blur-xl backdrop-saturate-150";

/** Bigger, more opaque panels: the chat box, the page viewer, sheets. */
export const glassStrong =
  "border border-glass-border bg-glass-strong shadow-(--glass-shadow-lg) backdrop-blur-2xl backdrop-saturate-150";

/** Round icon buttons in the header (menu, new chat, theme). */
export const glassIconButton =
  "size-9 rounded-full border-glass-border bg-glass shadow-(--glass-shadow) backdrop-blur-xl hover:bg-glass-hover dark:hover:bg-glass-hover";
