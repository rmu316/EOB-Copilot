import "./globals.css";
import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "EOB Copilot",
  description:
    "Parse any EOB into a transparent, editable, CMS-1500 draft claim.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>
        <header className="border-b border-slate-200 bg-white">
          <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
            <Link href="/" className="flex items-center gap-2">
              <span className="inline-block h-8 w-8 rounded-lg bg-brand-500" />
              <span className="text-lg font-semibold tracking-tight">
                EOB Copilot
              </span>
            </Link>
            <nav className="text-sm text-slate-500">
              <span className="rounded-full border border-slate-200 px-3 py-1">
                Commure RCM
              </span>
            </nav>
          </div>
        </header>
        <main className="mx-auto max-w-6xl px-6 py-8">{children}</main>
        <footer className="mx-auto mt-16 max-w-6xl px-6 py-6 text-xs text-slate-400">
          EOB Copilot v0.1 — multi-LLM pipeline, Pinecone RAG, full
          field-level provenance.
        </footer>
      </body>
    </html>
  );
}
