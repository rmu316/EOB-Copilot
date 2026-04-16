# Deploying EOB Copilot

Two shippable targets are included in this repo:

| Target | When to pick it |
| --- | --- |
| **Fly.io**   | You want Docker-native deploys with fine-grained region/VM control, a managed Postgres sidecar, and global low-latency SSE. |
| **Render**   | You want the simplest possible one-click Blueprint deploy with Postgres included. |

Both targets are **non-HIPAA** by default. Read the
[HIPAA / PHI notes](#hipaa--phi-notes) section before piping real EOBs through
any hosted environment.

---

## Prerequisites

Regardless of target, have these in hand before you start:

1. **Anthropic API key** — `ANTHROPIC_API_KEY`. Sign up at
   <https://console.anthropic.com/>.
2. **OpenAI API key** — `OPENAI_API_KEY` (embeddings only; Voyage or
   Cohere can replace it with a small code change in `llm_clients.py`).
3. **Pinecone API key** — `PINECONE_API_KEY`. A serverless index in
   `us-east-1` is cheap/free-tier. Index name defaults to `eob-copilot`
   and is created on first run if missing.
4. **S3-compatible bucket + credentials** for durable uploaded-EOB storage.
   AWS S3, Cloudflare R2, GCS with HMAC, or MinIO all work. You need:
   - `S3_BUCKET`, `S3_REGION`
   - `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`
   - `S3_ENDPOINT_URL` (only for non-AWS — e.g. R2 or MinIO)

---

## Option A — Fly.io

```bash
# 1. Install the CLI and log in.
brew install flyctl      # or: curl -L https://fly.io/install.sh | sh
fly auth login

# 2. Launch the backend app (no deploy yet).
fly launch \
  --copy-config \
  --config deploy/fly/backend.fly.toml \
  --no-deploy \
  --name eob-copilot-backend

# 3. Attach a managed Postgres cluster.
fly postgres create --name eob-copilot-db --region iad --vm-size shared-cpu-1x
fly postgres attach eob-copilot-db --app eob-copilot-backend
# ^ This automatically sets DATABASE_URL on the backend app.

# 4. Create a persistent volume (used only when STORAGE_BACKEND=local;
#    you can skip this once you set STORAGE_BACKEND=s3).
fly volumes create eob_data --app eob-copilot-backend --region iad --size 3

# 5. Wire up the secrets.
fly secrets set --app eob-copilot-backend \
  ANTHROPIC_API_KEY=sk-ant-... \
  OPENAI_API_KEY=sk-... \
  PINECONE_API_KEY=pc-... \
  STORAGE_BACKEND=s3 \
  S3_BUCKET=eob-copilot-uploads \
  S3_REGION=us-east-1 \
  S3_ACCESS_KEY_ID=AKIA... \
  S3_SECRET_ACCESS_KEY=... \
  CORS_ORIGINS='https://eob-copilot.fly.dev'

# 6. Deploy the backend.
fly deploy --config deploy/fly/backend.fly.toml

# 7. Launch the frontend.
fly launch \
  --copy-config \
  --config deploy/fly/frontend.fly.toml \
  --no-deploy \
  --name eob-copilot

# 8. Point the frontend at the backend.
fly secrets set --app eob-copilot \
  NEXT_PUBLIC_BACKEND_URL=https://eob-copilot-backend.fly.dev

# 9. Deploy the frontend.
fly deploy --config deploy/fly/frontend.fly.toml

# 10. Open the app.
fly open --app eob-copilot
```

### Smoke-testing the deployment

```bash
# Health
curl https://eob-copilot-backend.fly.dev/api/health
# {"status":"ok"}

# Readiness (DB + key presence)
curl https://eob-copilot-backend.fly.dev/api/ready

# Upload a sample EOB and watch SSE:
curl -F "file=@./sample.pdf" \
  https://eob-copilot-backend.fly.dev/api/eob/upload
# returns {"job_id": "...", "stream_url": "/api/stream/jobs/..."}
```

### Scaling knobs

- Stream throughput: bump `http_service.concurrency.hard_limit` in
  `backend.fly.toml`.
- Worker CPU / memory: the `[[vm]]` block. Opus 4.6 calls are I/O
  bound; memory bumps help when you increase concurrency.
- Regions: `fly scale count 2 --region iad,ord --app eob-copilot-backend`.

---

## Option B — Render.com

```text
1. Push this branch to GitHub.
2. Go to https://dashboard.render.com/select-repo?type=blueprint and
   pick the repo. Render reads deploy/render/render.yaml.
3. Render creates:
     • eob-copilot-db           (Postgres)
     • eob-copilot-backend      (FastAPI, Docker)
     • eob-copilot-frontend     (Next.js, Docker)
   and wires DATABASE_URL + NEXT_PUBLIC_BACKEND_URL automatically.
4. In the backend service dashboard, set the remaining secrets:
     ANTHROPIC_API_KEY, OPENAI_API_KEY, PINECONE_API_KEY,
     CORS_ORIGINS (= the frontend URL),
     STORAGE_BACKEND=s3,
     S3_BUCKET, S3_REGION, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY.
5. Hit "Manual Deploy" on each service once the secrets are set.
```

---

## Option C — Self-host with docker-compose

For on-prem / single-VPS deployments, the existing `docker-compose.yml`
works as-is after you:

1. Point `DATABASE_URL` at a managed Postgres (RDS, Supabase, etc.)
   or run a Postgres sidecar.
2. Put a TLS terminator in front (Caddy, Nginx, or Traefik). A sample
   Caddyfile is below — save as `Caddyfile` next to `docker-compose.yml`
   and add a `caddy:` service bound to ports 80/443 with this file mounted.

```caddy
eob.example.com {
    reverse_proxy frontend:3000
}
api.eob.example.com {
    reverse_proxy backend:8000
}
```

3. Set `CORS_ORIGINS=https://eob.example.com` and
   `NEXT_PUBLIC_BACKEND_URL=https://api.eob.example.com`.

---

## HIPAA / PHI notes

EOBs contain Protected Health Information. **Do not send real patient data
to any hosted environment until all of the following are true:**

- [ ] Signed BAA with your cloud provider (AWS, GCP, Azure all offer BAAs;
      Fly and Render do **not** currently sign BAAs).
- [ ] Signed BAA with Anthropic for Claude usage (available on the
      enterprise plan — contact Anthropic sales).
- [ ] Signed BAA with OpenAI for embedding usage (enterprise) — or
      replace with Voyage / Cohere under their respective agreements.
- [ ] Signed BAA with Pinecone for the serverless index hosting patient
      fingerprints inside the `learnings` / `feedback` namespaces.
- [ ] Encryption at rest (S3 SSE, RDS KMS, Pinecone encryption).
- [ ] Encryption in transit (all HTTPS, `force_https = true`).
- [ ] Audit logging of every upload / read / download.
- [ ] Access control: authenticate API callers (the current build leaves
      endpoints open for simplicity). Add FastAPI auth middleware
      (OAuth2/OIDC with Cognito or Auth0) before going live.

For an internal demo over **synthetic** EOBs only, Fly or Render are fine.

---

## Production next steps

- Replace `BackgroundTasks` with Arq or Celery so a pod restart mid-
  pipeline doesn't lose the job. The `EventBus` already accepts
  any backend — swap the in-memory implementation for Redis Pub/Sub
  for horizontal scale-out.
- Put Alembic in front of `Base.metadata.create_all` for zero-downtime
  schema migrations.
- Add rate limiting (`slowapi` or the load balancer) on the upload
  endpoint.
- Add request-scoped auth context so `Feedback` rows and Pinecone
  namespaces can be partitioned per tenant.
