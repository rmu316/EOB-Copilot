# EOB Copilot

Parse any **Explanation of Benefits** (EOB) and generate a **transparent,
editable, CMS-1500 draft claim** — every field on the claim is traceable
back to the exact region of the EOB it came from.

Built 0→1 for the Commure RCM team.

![pipeline](https://img.shields.io/badge/pipeline-OCR%20→%20RAG%20→%20Extraction%20→%20Mapping%20→%20Validation-2f6ee5)

---

## What it does

1. **Upload** a PDF, PNG, or JPG EOB via a drag-and-drop UI.
2. **Watch the pipeline** run in real-time over Server-Sent Events —
   OCR, Pinecone retrieval, structured extraction, claim mapping, and
   validation each stream their own status.
3. **Review the draft claim.** Every field carries a confidence pill
   (`p.2 · 94%`) — click it to see the verbatim snippet from the EOB,
   the model that produced it, the RAG learnings it leaned on, and the
   rationale. Modify any value in place.
4. **Teach the model.** When you correct a field, one click pushes the
   correction into Pinecone as a feedback document so future parses
   benefit from it.
5. **Download** the final claim as JSON or PDF. (Insurance submission
   is out of scope for this round.)

---

## Architecture

```
┌───────────────┐   upload    ┌──────────────────────────────────────┐
│  Next.js UI   │ ──────────► │            FastAPI backend           │
│  (App Router) │ ◄──────── ▲ │                                      │
└───────┬───────┘   SSE      │ │  orchestrator.run_pipeline           │
        │                    │ │     │                                │
        │                    │ │     ├─► ocr_document        (Opus)   │
        │                    │ │     ├─► rag.retrieve        (Pinecone)
        │                    │ │     ├─► extract_structured  (Sonnet) │
        │                    │ │     ├─► map_eob_to_claim    (Opus)   │
        │                    │ │     └─► validate_claim      (Opus)   │
        │ claim + feedback   │ │                                      │
        └────────────────────┘ └──────────────┬───────────────────────┘
                                              │
                              ┌───────────────┼────────────────┐
                              │               │                │
                    ┌─────────▼──────┐ ┌──────▼──────┐ ┌───────▼──────┐
                    │ SQLite / Postgres│ Pinecone   │ │ Local / S3   │
                    │ jobs+claims+fb   │ learnings/ │ │ original PDFs│
                    │                  │ feedback/  │ │              │
                    │                  │ payer-rules│ │              │
                    └──────────────────┘└───────────┘ └──────────────┘
```

### LLM routing

| Stage | Model | Why |
| --- | --- | --- |
| OCR / vision | **Claude Opus 4.6** (multimodal) | Best-in-class on scanned/fuzzy medical forms; native PDF input. |
| RAG retrieval | `text-embedding-3-large` → Pinecone | 1536-d vectors, cosine similarity, serverless. |
| Structured extraction | **Claude Sonnet 4.6** | Fast, cheap, strong at JSON output once OCR is done. |
| Claim mapping | **Claude Opus 4.6** | Needs deep reasoning over COB rules + RAG context. |
| Validation | **Claude Opus 4.6** + deterministic checks | Combine regex + math checks with semantic rule evaluation. |

### Why Pinecone?

- Serverless (no capacity planning), predictable sub-100 ms top-k queries.
- First-class metadata filtering — we query by `payer_name` to keep payer-
  specific rules isolated.
- Namespace support lets us separate three concerns inside one index:
  - `learnings` — distilled successful parses.
  - `feedback` — per-field user corrections (the training loop).
  - `payer-rules` — curated payer-specific rules (seeded externally).

### Full-field provenance

Every value in `DraftClaim` is a `TracedValue`:

```python
class TracedValue(BaseModel):
    value: str | int | float | bool | None
    citations: list[SourceCitation]  # page, snippet, model, confidence, rag refs
    user_edited: bool
    original_value: ...
```

The UI renders a confidence pill on every input, and a click reveals:
page number, the verbatim EOB snippet, extraction stage, model id,
confidence, any RAG document ids that influenced the value, and the
model's short reasoning. No magic — the user always sees exactly why
a field holds the value it does.

---

## Repo layout

```
backend/
  app/
    api/            FastAPI routers (eob, stream, claims, feedback)
    core/           config, logging
    db/             SQLAlchemy models + async session
    prompts/        LLM prompt templates (one per stage)
    schemas/        Pydantic domain models (EOB, claim, provenance, events)
    services/       orchestrator, OCR, extractor, mapper, validator,
                    rag (Pinecone), event_bus (SSE), claim_export
    main.py         FastAPI factory
  requirements.txt
  Dockerfile
  .env.example
frontend/
  app/              Next.js App Router pages (home + claim/[id])
  components/       Dropzone, PipelineProgress, TracedField, ValidationPanel
  lib/api.ts        Typed backend client
  package.json
  Dockerfile
docker-compose.yml
```

---

## Running locally

### 1. Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in ANTHROPIC_API_KEY, OPENAI_API_KEY, PINECONE_API_KEY
uvicorn app.main:app --reload --port 8000
```

The app boots even without API keys — the LLM calls and Pinecone calls
will degrade gracefully (empty RAG, obvious error on upload). That's
deliberate so the UI can be exercised end-to-end in development.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000>.

### 3. Docker Compose

```bash
docker compose up --build
```

### 4. Deploy to the cloud

See [`deploy/DEPLOY.md`](deploy/DEPLOY.md) for step-by-step guides for:

 * **Fly.io** (primary) — Docker-native, managed Postgres, global SSE.
 * **Render.com** — simplest Blueprint deploy (`deploy/render/render.yaml`).
 * **Self-host** via docker-compose + Caddy for TLS.

The backend supports S3-compatible storage for durable uploaded-EOB
persistence (`STORAGE_BACKEND=s3`), Postgres via `DATABASE_URL`, JSON
structured logs via `LOG_FORMAT=json`, and `/api/health` + `/api/ready`
probes for load balancers.

> **HIPAA / PHI:** do not send real patient data to any hosted
> environment without a BAA with the cloud provider, Anthropic, OpenAI,
> and Pinecone — see the notes at the bottom of `DEPLOY.md`.

---

## API surface

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/eob/upload` | Upload an EOB, returns `job_id` + `stream_url`. |
| `GET`  | `/api/stream/jobs/{job_id}` | Server-Sent Events pipeline progress. |
| `GET`  | `/api/eob/jobs/{job_id}` | Poll job status + full event history. |
| `GET`  | `/api/claims/{claim_id}` | Fetch draft claim with provenance. |
| `PUT`  | `/api/claims/{claim_id}` | Persist user edits. |
| `GET`  | `/api/claims/{claim_id}/download.json` | Canonical claim JSON. |
| `GET`  | `/api/claims/{claim_id}/download.pdf`  | Human-readable PDF summary. |
| `POST` | `/api/feedback` | Submit a field-level correction into RAG. |
| `GET`  | `/api/health` | Liveness probe. |

---

## Learning loop

1. A user edits a field. The UI marks the field `user_edited=true`.
2. The user clicks **Teach the model this correction**, which POSTs to
   `/api/feedback` with the original value, corrected value, EOB
   snippet, and payer name.
3. `RAGService.ingest_feedback` embeds the correction into Pinecone's
   `feedback` namespace with payer metadata.
4. On the next EOB upload, `retrieve_parse_context` pulls the highest-
   scoring matching feedback and injects it into the extraction prompt
   as `RAG_CONTEXT`, so the model sees *"when you see a field that
   looks like X for Payer Y, the correct value is Z"*.
5. When a claim is downloaded (final), a distilled summary is written
   into the `learnings` namespace — teaching the system about complete
   successful parses, not just individual corrections.

---

## Next round

- Connect to clearinghouse / payer via X12 837 for real submission.
- Replace BackgroundTasks with Arq/Celery for horizontal scaling.
- Render an overlay of the original PDF page with bounding boxes when
  the user clicks a citation (requires a PDF renderer like `pdf.js`).
- Add multi-tenant Pinecone namespaces keyed by organization id.
- Ship a curated seed corpus for `payer-rules` from CMS docs.
