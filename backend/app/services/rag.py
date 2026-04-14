"""RAG service backed by Pinecone.

Why Pinecone over a self-hosted vector store (pgvector, Weaviate, Chroma)?

  * Serverless indices remove the ops burden (autoscaling, backups).
  * Namespace isolation lets us separate payer-specific knowledge from
    tenant-specific learned corrections cleanly.
  * Metadata filtering is first-class, which is essential because we
    frequently want "find only feedback entries for Payer X for CPT 99213".
  * Inference-time latency is predictable and ~30-80 ms for top-k=6.

We maintain three namespaces inside the same index:

  * `learnings`   — distilled successful parses (full-claim context)
  * `feedback`    — user corrections with before/after
  * `payer-rules` — static payer rule snippets (curated or scraped)

The service is designed to be a single entry point for:
  1. `retrieve_parse_context` — called during a pipeline run
  2. `retrieve_validation_rules` — called before validation
  3. `ingest_feedback` — called when the user submits corrections
  4. `ingest_successful_parse` — called when a claim is downloaded
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any, Iterable, Optional

from pinecone import Pinecone, ServerlessSpec

from app.core.config import get_settings
from app.services.llm_clients import openai_embed

log = logging.getLogger(__name__)


@dataclass
class RAGHit:
    id: str
    score: float
    text: str
    metadata: dict[str, Any]


class RAGService:
    """High-level RAG helper — keeps Pinecone details out of the pipeline."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._pc: Pinecone | None = None
        self._index = None

    # ---------------- init / lazy connect ----------------
    def _connect(self):
        if self._index is not None:
            return self._index
        if not self._settings.pinecone_api_key:
            log.warning("PINECONE_API_KEY not set — RAG calls will be no-ops")
            return None
        self._pc = Pinecone(api_key=self._settings.pinecone_api_key)
        existing = {i.name for i in self._pc.list_indexes()}
        if self._settings.pinecone_index_name not in existing:
            log.info("Creating Pinecone index %s", self._settings.pinecone_index_name)
            self._pc.create_index(
                name=self._settings.pinecone_index_name,
                dimension=self._settings.embedding_dimensions,
                metric="cosine",
                spec=ServerlessSpec(
                    cloud=self._settings.pinecone_cloud,
                    region=self._settings.pinecone_region,
                ),
            )
        self._index = self._pc.Index(self._settings.pinecone_index_name)
        return self._index

    # ---------------- retrieval ----------------
    async def retrieve_parse_context(
        self,
        query_text: str,
        payer_name: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> list[RAGHit]:
        """Retrieve learned parsing context to steer the extraction model."""
        return await self._query_namespaces(
            query_text=query_text,
            namespaces=[
                self._settings.pinecone_namespace_learnings,
                self._settings.pinecone_namespace_feedback,
            ],
            payer_name=payer_name,
            limit=limit or self._settings.rag_top_k,
        )

    async def retrieve_validation_rules(
        self,
        query_text: str,
        payer_name: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> list[RAGHit]:
        return await self._query_namespaces(
            query_text=query_text,
            namespaces=[self._settings.pinecone_namespace_payers],
            payer_name=payer_name,
            limit=limit or self._settings.rag_top_k,
        )

    async def _query_namespaces(
        self,
        query_text: str,
        namespaces: Iterable[str],
        payer_name: Optional[str],
        limit: int,
    ) -> list[RAGHit]:
        index = self._connect()
        if index is None or not query_text.strip():
            return []
        embedding = (await openai_embed([query_text]))[0]
        metadata_filter = {"payer_name": {"$eq": payer_name}} if payer_name else None

        hits: list[RAGHit] = []
        for ns in namespaces:
            try:
                res = index.query(
                    namespace=ns,
                    vector=embedding,
                    top_k=limit,
                    include_metadata=True,
                    filter=metadata_filter,
                )
            except Exception as exc:  # pragma: no cover - network
                log.warning("Pinecone query failed in %s: %s", ns, exc)
                continue
            for m in res.get("matches", []) or []:
                score = float(m.get("score") or 0.0)
                if score < self._settings.rag_min_score:
                    continue
                md = m.get("metadata") or {}
                hits.append(
                    RAGHit(
                        id=str(m.get("id")),
                        score=score,
                        text=str(md.get("text") or ""),
                        metadata=md,
                    )
                )
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:limit]

    # ---------------- ingestion ----------------
    async def ingest_feedback(
        self,
        *,
        field_path: str,
        original_value: Optional[str],
        corrected_value: Optional[str],
        source_snippet: Optional[str],
        payer_name: Optional[str],
        note: Optional[str] = None,
    ) -> Optional[str]:
        """Persist a user correction into the feedback namespace.

        Returns the Pinecone vector id, or None if Pinecone is not configured.
        """
        index = self._connect()
        if index is None:
            return None
        doc_text = self._format_feedback_document(
            field_path=field_path,
            original_value=original_value,
            corrected_value=corrected_value,
            source_snippet=source_snippet,
            payer_name=payer_name,
            note=note,
        )
        embedding = (await openai_embed([doc_text]))[0]
        vec_id = f"fb_{uuid.uuid4().hex}"
        metadata = {
            "text": doc_text,
            "field_path": field_path,
            "original_value": original_value or "",
            "corrected_value": corrected_value or "",
            "payer_name": payer_name or "",
            "kind": "feedback",
        }
        try:
            index.upsert(
                vectors=[(vec_id, embedding, metadata)],
                namespace=self._settings.pinecone_namespace_feedback,
            )
        except Exception as exc:  # pragma: no cover - network
            log.warning("Feedback upsert failed: %s", exc)
            return None
        return vec_id

    async def ingest_successful_parse(
        self,
        *,
        claim_id: str,
        payer_name: Optional[str],
        summary_text: str,
    ) -> Optional[str]:
        index = self._connect()
        if index is None:
            return None
        embedding = (await openai_embed([summary_text]))[0]
        vec_id = f"learn_{claim_id}"
        metadata = {
            "text": summary_text,
            "claim_id": claim_id,
            "payer_name": payer_name or "",
            "kind": "successful_parse",
        }
        try:
            index.upsert(
                vectors=[(vec_id, embedding, metadata)],
                namespace=self._settings.pinecone_namespace_learnings,
            )
        except Exception as exc:  # pragma: no cover - network
            log.warning("Learning upsert failed: %s", exc)
            return None
        return vec_id

    # ---------------- helpers ----------------
    @staticmethod
    def _format_feedback_document(
        *,
        field_path: str,
        original_value: Optional[str],
        corrected_value: Optional[str],
        source_snippet: Optional[str],
        payer_name: Optional[str],
        note: Optional[str],
    ) -> str:
        return (
            f"Payer: {payer_name or 'unknown'}\n"
            f"Field: {field_path}\n"
            f"Original extracted value: {original_value or '(empty)'}\n"
            f"User corrected value: {corrected_value or '(empty)'}\n"
            f"Source snippet: {source_snippet or '(none)'}\n"
            f"Note: {note or '(none)'}"
        )

    @staticmethod
    def format_hits_for_prompt(hits: list[RAGHit]) -> str:
        if not hits:
            return ""
        lines = []
        for h in hits:
            lines.append(
                f"[{h.id} | score={h.score:.2f} | {h.metadata.get('kind', '?')}]"
                f"\n{h.text}"
            )
        return "\n\n".join(lines)


_rag_singleton: RAGService | None = None


def get_rag() -> RAGService:
    global _rag_singleton
    if _rag_singleton is None:
        _rag_singleton = RAGService()
    return _rag_singleton
