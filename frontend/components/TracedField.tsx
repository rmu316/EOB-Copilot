"use client";

import clsx from "clsx";
import { useState } from "react";
import type { TracedValue } from "@/lib/api";

interface Props {
  label: string;
  value: TracedValue;
  onChange: (next: TracedValue) => void;
  onFeedback?: (original: string, corrected: string, snippet: string) => void;
  type?: "text" | "number" | "date";
  fieldPath: string;
}

function formatValue(v: TracedValue): string {
  if (v.value === null || v.value === undefined) return "";
  return String(v.value);
}

export function TracedField({
  label,
  value,
  onChange,
  onFeedback,
  type = "text",
  fieldPath,
}: Props) {
  const [open, setOpen] = useState(false);
  const primary = value.citations?.[0];
  const confidence = primary?.confidence ?? 0;
  const confidenceColor =
    confidence >= 0.85
      ? "bg-emerald-100 text-emerald-700 border-emerald-200"
      : confidence >= 0.6
        ? "bg-amber-100 text-amber-700 border-amber-200"
        : "bg-red-100 text-red-700 border-red-200";

  const current = formatValue(value);
  const edited = value.user_edited;

  return (
    <div className="group relative">
      <label className="flex items-center justify-between text-xs font-medium text-slate-500">
        <span>{label}</span>
        {primary && (
          <button
            type="button"
            onClick={() => setOpen((o) => !o)}
            className={clsx(
              "rounded-full border px-2 py-0.5 text-[10px] font-semibold",
              confidenceColor,
            )}
            title={`Confidence ${Math.round(confidence * 100)}%`}
          >
            p.{primary.page} · {Math.round(confidence * 100)}%
          </button>
        )}
      </label>
      <input
        type={type}
        value={current}
        onChange={(e) => {
          const next: TracedValue = {
            ...value,
            value: e.target.value,
            user_edited: true,
          };
          onChange(next);
        }}
        className={clsx(
          "mt-1 w-full rounded-lg border bg-white px-3 py-2 text-sm shadow-sm focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500",
          edited ? "border-brand-500" : "border-slate-200",
        )}
      />
      {edited && onFeedback && primary && (
        <button
          type="button"
          onClick={() =>
            onFeedback(
              value.original_value ? String(value.original_value) : "",
              current,
              primary.snippet,
            )
          }
          className="mt-1 text-[11px] font-medium text-brand-500 hover:text-brand-600"
        >
          Teach the model this correction →
        </button>
      )}
      {open && primary && (
        <div className="absolute z-20 mt-2 w-80 rounded-xl border border-slate-200 bg-white p-3 text-xs shadow-lg">
          <p className="font-semibold text-slate-700">Source</p>
          <p className="mt-1 text-slate-500">
            {primary.extraction_step} · {primary.model}
          </p>
          <div className="mt-2 rounded bg-slate-50 p-2 font-mono text-[11px] text-slate-700">
            “{primary.snippet}”
          </div>
          <p className="mt-2 text-slate-500">
            Page {primary.page} · confidence{" "}
            {Math.round(primary.confidence * 100)}%
          </p>
          {primary.reasoning && (
            <>
              <p className="mt-2 font-semibold text-slate-700">Why</p>
              <p className="text-slate-500">{primary.reasoning}</p>
            </>
          )}
          {primary.rag_citation_ids?.length > 0 && (
            <>
              <p className="mt-2 font-semibold text-slate-700">
                RAG context used
              </p>
              <ul className="list-inside list-disc text-slate-500">
                {primary.rag_citation_ids.map((id) => (
                  <li key={id}>{id}</li>
                ))}
              </ul>
            </>
          )}
          <p className="mt-2 text-[10px] text-slate-400">Field: {fieldPath}</p>
        </div>
      )}
    </div>
  );
}
