import type { Metadata } from "next";

import { StatsView } from "@/components/stats-view";

export const metadata: Metadata = {
  title: "Stats and evaluation · AskDocs",
  description: "Live usage of the AskDocs demo and the measured quality of its answers.",
};

export default function StatsPage() {
  return <StatsView />;
}
