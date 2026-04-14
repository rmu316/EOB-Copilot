"use client";

import clsx from "clsx";
import { useEffect, useState } from "react";
import type { JobEvent } from "@/lib/api";

const STAGES: { id: string; label: string; description: string }[] = [
  {
    id: "upload_received",
    label: "Upload received",
    description: "File landed on the server",
  },
  {
    id: "ocr",
    label: "OCR / vision",
    description: "Claude Opus 4.6 reads pages end-to-end",
  },
  {
    id: "rag_retrieval",
    label: "RAG retrieval",
    description: "Pinecone surfaces prior learnings",
  },
  {
    id: "structured_extraction",
    label: "Structured extraction",
    description: "Claude Sonnet 4.6 builds the ParsedEOB",
  },
  {
    id: "mapping",
    label: "Claim mapping",
    description: "Claude Opus 4.6 generates CMS-1500 fields",
  },
  {
    id: "validation",
    label: "Validation",
    description: "Deterministic + LLM rules checks",
  },
  {
    id: "persisted",
    label: "Persisted",
    description: "Draft saved, ready for review",
  },
];

type StageState = "pending" | "active" | "done" | "error";

function computeStageStates(events: JobEvent[]): Record<string, StageState> {
  const state: Record<string, StageState> = {};
  STAGES.forEach((s) => (state[s.id] = "pending"));
  for (const ev of events) {
    if (ev.stage === "error") {
      // Mark whatever is currently active as errored.
      for (const s of STAGES) {
        if (state[s.id] === "active") state[s.id] = "error";
      }
      continue;
    }
    if (ev.stage === "done") continue;
    if (!(ev.stage in state)) continue;
    if (ev.status === "started") state[ev.stage] = "active";
    if (ev.status === "completed") state[ev.stage] = "done";
  }
  return state;
}

interface Props {
  jobId: string;
  onDone?: (claimId: string) => void;
}

export function PipelineProgress({ jobId, onDone }: Props) {
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!jobId) return;
    const es = new EventSource(`/api/stream/jobs/${jobId}`);
    const stages = [
      "upload_received",
      "ocr",
      "rag_retrieval",
      "structured_extraction",
      "mapping",
      "validation",
      "persisted",
      "done",
      "error",
    ];
    const handleEvent = (e: MessageEvent) => {
      try {
        const parsed = JSON.parse(e.data) as JobEvent;
        setEvents((prev) => [...prev, parsed]);
        if (parsed.stage === "done" && parsed.detail?.claim_id) {
          onDone?.(parsed.detail.claim_id as string);
          es.close();
        }
        if (parsed.stage === "error") {
          setErrorMessage(parsed.message);
          es.close();
        }
      } catch {
        /* ignore */
      }
    };
    stages.forEach((s) => es.addEventListener(s, handleEvent));
    es.onerror = () => {
      // Server-side close is normal at end-of-stream; don't surface it.
    };
    return () => es.close();
  }, [jobId, onDone]);

  const stageStates = computeStageStates(events);
  const latestProgress = events[events.length - 1]?.progress ?? 0;

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="mb-4 flex items-center justify-between">
        <h3 className="text-base font-semibold">Pipeline</h3>
        <span className="text-xs text-slate-500">
          Job {jobId.slice(0, 8)}…
        </span>
      </div>
      <div className="mb-4 h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
        <div
          className="h-full bg-brand-500 transition-all"
          style={{ width: `${Math.round(latestProgress * 100)}%` }}
        />
      </div>
      <ol className="space-y-3">
        {STAGES.map((s) => {
          const st = stageStates[s.id];
          return (
            <li key={s.id} className="flex items-start gap-3">
              <span
                className={clsx(
                  "mt-0.5 inline-flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-full border text-xs",
                  st === "done" &&
                    "border-emerald-500 bg-emerald-500 text-white",
                  st === "active" &&
                    "border-brand-500 bg-brand-50 text-brand-600 animate-pulse",
                  st === "error" && "border-red-500 bg-red-500 text-white",
                  st === "pending" && "border-slate-300 text-slate-400",
                )}
              >
                {st === "done"
                  ? "\u2713"
                  : st === "error"
                    ? "!"
                    : STAGES.indexOf(s) + 1}
              </span>
              <div className="flex-1">
                <div className="flex items-center justify-between">
                  <span
                    className={clsx(
                      "text-sm font-medium",
                      st === "pending" && "text-slate-400",
                    )}
                  >
                    {s.label}
                  </span>
                </div>
                <p className="text-xs text-slate-500">{s.description}</p>
                {events
                  .filter((e) => e.stage === s.id && e.status !== "started")
                  .slice(-1)
                  .map((e, i) => (
                    <p key={i} className="mt-1 text-xs text-slate-600">
                      {e.message}
                    </p>
                  ))}
              </div>
            </li>
          );
        })}
      </ol>
      {errorMessage && (
        <div className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {errorMessage}
        </div>
      )}
    </div>
  );
}
