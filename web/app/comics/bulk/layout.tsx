import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Bulk chapter processing — Castia Webtoons",
  description:
    "Drop multiple chapter ZIPs or PDFs — Castia reads every panel's dialogue, adapts each character's voice, and redraws the bubbles automatically. Download a finished ZIP per chapter.",
  alternates: { canonical: "/comics/bulk" },
};

export default function BulkComicsLayout({ children }: { children: React.ReactNode }) {
  return <>{children}</>;
}
