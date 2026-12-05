/** Remove Markdown symbols the PDF parser adds (#, **, |), for short previews. */
export function plainText(markdown: string): string {
  return markdown
    .replace(/[#*_`>|]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** The answer sentences that cite source `id` ("... 25 days [1]."), used to focus the highlight. */
export function citingSentences(answer: string, id: number): string {
  const marker = `[${id}]`;
  const sentences = answer.split(/(?<=[.!?])\s+|\n+/).filter((s) => s.includes(marker));
  return (sentences.length > 0 ? sentences.join(" ") : answer).replace(/\[\d{1,3}\]/g, "").slice(0, 1500);
}
