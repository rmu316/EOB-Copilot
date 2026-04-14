"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { TracedField } from "@/components/TracedField";
import { ValidationPanel } from "@/components/ValidationPanel";
import {
  type ClaimOut,
  type DraftClaim,
  type TracedValue,
  downloadClaimUrl,
  getClaim,
  saveClaim,
  submitFeedback,
} from "@/lib/api";

type FeedbackToast = { message: string; kind: "success" | "error" } | null;

export default function ClaimPage() {
  const params = useParams<{ id: string }>();
  const claimId = params.id;
  const [data, setData] = useState<ClaimOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState<FeedbackToast>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await getClaim(claimId);
        if (!cancelled) setData(res);
      } catch (e) {
        if (!cancelled)
          setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [claimId]);

  const draft = data?.draft;

  const update = useCallback(
    (mutator: (d: DraftClaim) => DraftClaim) => {
      if (!data) return;
      setData({ ...data, draft: mutator(data.draft) });
    },
    [data],
  );

  const save = async () => {
    if (!data) return;
    setSaving(true);
    try {
      const res = await saveClaim(data.claim_id, data.draft);
      setData(res);
      setToast({ message: "Claim saved.", kind: "success" });
    } catch (e) {
      setToast({
        message: e instanceof Error ? e.message : String(e),
        kind: "error",
      });
    } finally {
      setSaving(false);
    }
  };

  const sendFeedback = async (
    fieldPath: string,
    original: string,
    corrected: string,
    snippet: string,
  ) => {
    try {
      const res = await submitFeedback({
        claim_id: claimId,
        field_path: fieldPath,
        original_value: original,
        corrected_value: corrected,
        source_snippet: snippet,
      });
      setToast({
        message: res.embedded
          ? "Correction embedded into Pinecone — thank you."
          : "Correction recorded (Pinecone not configured).",
        kind: "success",
      });
    } catch (e) {
      setToast({
        message: e instanceof Error ? e.message : String(e),
        kind: "error",
      });
    }
  };

  const fieldHandler = useCallback(
    (path: string, setter: (d: DraftClaim, next: TracedValue) => void) =>
      (next: TracedValue) => {
        update((d) => {
          const clone: DraftClaim = JSON.parse(JSON.stringify(d));
          setter(clone, next);
          return clone;
        });
      },
    [update],
  );

  const onFeedbackWrap = useCallback(
    (path: string) =>
      (original: string, corrected: string, snippet: string) =>
        sendFeedback(path, original, corrected, snippet),
    [claimId],
  );

  if (loading) return <p>Loading claim…</p>;
  if (error)
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-red-700">
        {error}
      </div>
    );
  if (!data || !draft) return null;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <Link
            href="/"
            className="text-sm text-slate-500 hover:text-slate-700"
          >
            ← Upload another EOB
          </Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">
            Draft claim {draft.claim_id}
          </h1>
          <p className="text-sm text-slate-500">
            Form {draft.form_type} · Every field below is clickable to see
            exactly where on the EOB it came from.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={save}
            disabled={saving}
            className="rounded-full border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            {saving ? "Saving…" : "Save edits"}
          </button>
          <a
            href={downloadClaimUrl(draft.claim_id, "json")}
            className="rounded-full border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Download JSON
          </a>
          <a
            href={downloadClaimUrl(draft.claim_id, "pdf")}
            className="rounded-full bg-brand-500 px-4 py-2 text-sm font-semibold text-white shadow hover:bg-brand-600"
          >
            Download PDF
          </a>
        </div>
      </div>

      {toast && (
        <div
          className={
            toast.kind === "success"
              ? "rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"
              : "rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
          }
        >
          {toast.message}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <div className="space-y-6">
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold">Patient</h2>
            <div className="grid grid-cols-2 gap-4 md:grid-cols-3">
              {(
                [
                  "first_name",
                  "last_name",
                  "dob",
                  "gender",
                  "member_id",
                  "address_line1",
                  "city",
                  "state",
                  "zip_code",
                ] as const
              ).map((key) => (
                <TracedField
                  key={key}
                  label={key.replace(/_/g, " ")}
                  fieldPath={`patient.${key}`}
                  value={draft.patient[key]}
                  onChange={fieldHandler(`patient.${key}`, (d, next) => {
                    d.patient[key] = next;
                  })}
                  onFeedback={onFeedbackWrap(`patient.${key}`)}
                  type={key === "dob" ? "date" : "text"}
                />
              ))}
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold">Payer</h2>
            <div className="grid grid-cols-2 gap-4 md:grid-cols-3">
              {(
                [
                  "name",
                  "payer_id",
                  "prior_payer_name",
                  "prior_payer_paid",
                  "prior_claim_number",
                ] as const
              ).map((key) => (
                <TracedField
                  key={key}
                  label={key.replace(/_/g, " ")}
                  fieldPath={`payer.${key}`}
                  value={draft.payer[key]}
                  onChange={fieldHandler(`payer.${key}`, (d, next) => {
                    d.payer[key] = next;
                  })}
                  onFeedback={onFeedbackWrap(`payer.${key}`)}
                />
              ))}
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold">Provider</h2>
            <div className="grid grid-cols-2 gap-4 md:grid-cols-3">
              {(
                [
                  "name",
                  "npi",
                  "tax_id",
                  "address_line1",
                  "city",
                  "state",
                  "zip_code",
                ] as const
              ).map((key) => (
                <TracedField
                  key={key}
                  label={key.replace(/_/g, " ")}
                  fieldPath={`provider.${key}`}
                  value={draft.provider[key]}
                  onChange={fieldHandler(`provider.${key}`, (d, next) => {
                    d.provider[key] = next;
                  })}
                  onFeedback={onFeedbackWrap(`provider.${key}`)}
                />
              ))}
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold">Diagnoses</h2>
            <TracedField
              label="ICD-10 codes (comma separated)"
              fieldPath="diagnosis_codes"
              value={draft.diagnosis_codes}
              onChange={fieldHandler("diagnosis_codes", (d, next) => {
                d.diagnosis_codes = next;
              })}
              onFeedback={onFeedbackWrap("diagnosis_codes")}
            />
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold">Service lines</h2>
            <div className="space-y-4">
              {draft.service_lines.map((line, idx) => (
                <div
                  key={line.line_number}
                  className="rounded-xl border border-slate-200 p-3"
                >
                  <div className="mb-2 text-xs font-semibold text-slate-500">
                    Line #{line.line_number}
                  </div>
                  <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                    {(
                      [
                        "service_date_from",
                        "service_date_to",
                        "place_of_service",
                        "procedure_code",
                        "modifiers",
                        "diagnosis_pointers",
                        "charge_amount",
                        "units",
                        "prior_payer_paid",
                      ] as const
                    ).map((key) => (
                      <TracedField
                        key={key}
                        label={key.replace(/_/g, " ")}
                        fieldPath={`service_lines[${idx}].${key}`}
                        value={(line as any)[key]}
                        onChange={fieldHandler(
                          `service_lines[${idx}].${key}`,
                          (d, next) => {
                            (d.service_lines[idx] as any)[key] = next;
                          },
                        )}
                        onFeedback={onFeedbackWrap(
                          `service_lines[${idx}].${key}`,
                        )}
                      />
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold">Totals</h2>
            <div className="grid grid-cols-3 gap-4">
              <TracedField
                label="total charge"
                fieldPath="total_charge"
                value={draft.total_charge}
                onChange={fieldHandler("total_charge", (d, next) => {
                  d.total_charge = next;
                })}
                onFeedback={onFeedbackWrap("total_charge")}
                type="number"
              />
              <TracedField
                label="amount paid (prior)"
                fieldPath="amount_paid"
                value={draft.amount_paid}
                onChange={fieldHandler("amount_paid", (d, next) => {
                  d.amount_paid = next;
                })}
                onFeedback={onFeedbackWrap("amount_paid")}
                type="number"
              />
              <TracedField
                label="balance due"
                fieldPath="balance_due"
                value={draft.balance_due}
                onChange={fieldHandler("balance_due", (d, next) => {
                  d.balance_due = next;
                })}
                onFeedback={onFeedbackWrap("balance_due")}
                type="number"
              />
            </div>
          </section>
        </div>

        <aside className="space-y-6">
          <ValidationPanel
            issues={draft.validation_issues}
            confidence={draft.overall_confidence}
          />
          <div className="rounded-2xl border border-slate-200 bg-white p-5 text-xs text-slate-500 shadow-sm">
            <p className="font-semibold text-slate-700">How to read this</p>
            <ul className="mt-2 list-inside list-disc space-y-1">
              <li>
                Every field has a confidence pill. Click it to see the EOB
                snippet it came from.
              </li>
              <li>
                Edit any value — the border turns brand-blue. Hit{" "}
                <em>Teach the model this correction</em> to send it to the RAG
                learning loop.
              </li>
              <li>
                Use <strong>Save edits</strong> before downloading to persist
                changes. The downloaded JSON includes all your edits and the
                original provenance.
              </li>
            </ul>
          </div>
        </aside>
      </div>
    </div>
  );
}
