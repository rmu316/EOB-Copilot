"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Dropzone } from "@/components/Dropzone";
import { PipelineProgress } from "@/components/PipelineProgress";
import { uploadEOB } from "@/lib/api";

export default function HomePage() {
  const router = useRouter();
  const [jobId, setJobId] = useState<string | null>(null);
  const [filename, setFilename] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleFile = async (file: File) => {
    setBusy(true);
    setError(null);
    setFilename(file.name);
    try {
      const job = await uploadEOB(file);
      setJobId(job.job_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <section>
        <h1 className="text-3xl font-semibold tracking-tight">
          Turn any EOB into a reviewable draft claim
        </h1>
        <p className="mt-2 max-w-2xl text-slate-600">
          Upload an Explanation of Benefits and EOB Copilot will OCR it, extract
          structured data with a multi-LLM pipeline, consult payer-specific
          learnings from our RAG store, and build a CMS-1500 draft claim. Every
          field shows exactly where on the EOB it came from.
        </p>
      </section>

      <div className="grid gap-6 md:grid-cols-2">
        <div>
          {!jobId && (
            <Dropzone onFile={handleFile} disabled={busy} />
          )}
          {jobId && filename && (
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <p className="text-sm text-slate-500">Processing</p>
              <p className="mt-1 font-medium">{filename}</p>
              <p className="mt-4 text-xs text-slate-500">
                This tab is live — progress updates stream over SSE.
              </p>
            </div>
          )}
          {error && (
            <div className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
              {error}
            </div>
          )}
        </div>

        <div>
          {jobId ? (
            <PipelineProgress
              jobId={jobId}
              onDone={(claimId) => router.push(`/claim/${claimId}`)}
            />
          ) : (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-500">
              Pipeline telemetry will appear here once you upload an EOB.
              <ul className="mt-3 list-inside list-disc space-y-1">
                <li>OCR — Claude Opus 4.6 (multimodal)</li>
                <li>RAG retrieval — Pinecone serverless</li>
                <li>Extraction — Claude Sonnet 4.6</li>
                <li>Claim mapping — Claude Opus 4.6</li>
                <li>Validation — deterministic + LLM rules</li>
              </ul>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
