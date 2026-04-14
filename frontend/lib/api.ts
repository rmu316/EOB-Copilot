// Thin client for the backend. All requests go through the Next.js
// rewrite configured in `next.config.mjs`, so from the browser we just
// hit `/api/...` and Next proxies to the FastAPI service.

export type TracedValue = {
  value: string | number | boolean | null;
  citations: SourceCitation[];
  user_edited?: boolean;
  original_value?: string | number | boolean | null;
};

export type SourceCitation = {
  page: number;
  snippet: string;
  extraction_step:
    | "ocr"
    | "structured_extraction"
    | "mapping"
    | "validation"
    | "user_override";
  model: string;
  confidence: number;
  rag_citation_ids: string[];
  reasoning?: string | null;
  bbox?: { x0: number; y0: number; x1: number; y1: number } | null;
};

export type ClaimServiceLine = {
  line_number: number;
  service_date_from: TracedValue;
  service_date_to: TracedValue;
  place_of_service: TracedValue;
  procedure_code: TracedValue;
  modifiers: TracedValue;
  diagnosis_pointers: TracedValue;
  charge_amount: TracedValue;
  units: TracedValue;
  prior_payer_paid: TracedValue;
  prior_payer_adjustments: TracedValue;
};

export type DraftClaim = {
  claim_id: string;
  form_type: string;
  patient: Record<string, TracedValue>;
  payer: Record<string, TracedValue>;
  provider: Record<string, TracedValue>;
  billing_provider: Record<string, TracedValue>;
  diagnosis_codes: TracedValue;
  service_lines: ClaimServiceLine[];
  total_charge: TracedValue;
  amount_paid: TracedValue;
  balance_due: TracedValue;
  validation_issues: ValidationIssue[];
  overall_confidence: number;
};

export type ValidationIssue = {
  severity: "error" | "warning" | "info";
  field_path: string;
  message: string;
  rule_id?: string | null;
};

export type JobEvent = {
  job_id: string;
  stage: string;
  status: string;
  message: string;
  progress: number;
  detail?: Record<string, unknown> | null;
  timestamp: string;
};

export type JobOut = {
  job_id: string;
  status: string;
  filename: string;
  stream_url: string;
};

export type ClaimOut = {
  claim_id: string;
  job_id: string;
  form_type: string;
  overall_confidence: number;
  draft: DraftClaim;
  parsed_eob: Record<string, unknown>;
};

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${text}`);
  }
  return (await res.json()) as T;
}

export async function uploadEOB(file: File): Promise<JobOut> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/eob/upload", {
    method: "POST",
    body: form,
  });
  return json<JobOut>(res);
}

export async function getClaim(claimId: string): Promise<ClaimOut> {
  const res = await fetch(`/api/claims/${claimId}`);
  return json<ClaimOut>(res);
}

export async function saveClaim(
  claimId: string,
  draft: DraftClaim,
): Promise<ClaimOut> {
  const res = await fetch(`/api/claims/${claimId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ draft }),
  });
  return json<ClaimOut>(res);
}

export async function submitFeedback(payload: {
  claim_id: string;
  field_path: string;
  original_value?: string | null;
  corrected_value?: string | null;
  source_snippet?: string | null;
  note?: string | null;
}) {
  const res = await fetch("/api/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return json<{ id: string; vector_id: string | null; embedded: boolean }>(res);
}

export function downloadClaimUrl(
  claimId: string,
  fmt: "json" | "pdf",
): string {
  return `/api/claims/${claimId}/download.${fmt}`;
}
