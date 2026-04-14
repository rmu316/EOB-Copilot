"use client";

import clsx from "clsx";
import type { ValidationIssue } from "@/lib/api";

interface Props {
  issues: ValidationIssue[];
  confidence: number;
}

export function ValidationPanel({ issues, confidence }: Props) {
  const errors = issues.filter((i) => i.severity === "error");
  const warnings = issues.filter((i) => i.severity === "warning");
  const infos = issues.filter((i) => i.severity === "info");

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-3 flex items-center justify-between">
        <h3 className="text-sm font-semibold">Validation</h3>
        <span
          className={clsx(
            "rounded-full border px-2 py-0.5 text-xs font-semibold",
            confidence >= 0.85
              ? "border-emerald-200 bg-emerald-50 text-emerald-700"
              : confidence >= 0.6
                ? "border-amber-200 bg-amber-50 text-amber-700"
                : "border-red-200 bg-red-50 text-red-700",
          )}
        >
          Confidence {Math.round(confidence * 100)}%
        </span>
      </div>
      {issues.length === 0 && (
        <p className="text-sm text-slate-500">No issues found.</p>
      )}
      <ul className="space-y-2">
        {[...errors, ...warnings, ...infos].map((issue, idx) => (
          <li
            key={idx}
            className={clsx(
              "rounded-lg border p-2 text-xs",
              issue.severity === "error" && "border-red-200 bg-red-50",
              issue.severity === "warning" && "border-amber-200 bg-amber-50",
              issue.severity === "info" && "border-slate-200 bg-slate-50",
            )}
          >
            <div className="font-mono text-[10px] text-slate-500">
              {issue.field_path} {issue.rule_id ? `· ${issue.rule_id}` : ""}
            </div>
            <div className="mt-0.5">{issue.message}</div>
          </li>
        ))}
      </ul>
    </div>
  );
}
