"""Orchestrator — coordinates Supervisor → Converter → Auditor → Polisher pipeline.

This module provides the top-level ``run_pipeline`` function that ties
together every agent in the system: it splits a Markdown document into
batched sections, converts them to HTML in parallel, validates each one
with audit (retrying up to 3 times), polishes the final result, and
writes it to the Redis cache.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from redis.asyncio import Redis

from app.agents.auditor import audit_section
from app.agents.converter import convert_section
from app.agents.polisher import polish_html
from app.agents.supervisor import run_supervisor
from app.redis_client import REDIS_URL, cache_html

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MAX_CONVERSION_RETRIES = 3  # total attempts (1 initial + 2 retries)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


async def run_pipeline(document_id: str, raw_md: str, api_key: str) -> str:
    """Execute the full Supervisor → Converter → Auditor → Polisher pipeline.

    Parameters
    ----------
    document_id : str
        UUID (as a string) of the Document row in the database.
        Used for caching and status updates.
    raw_md : str
        The full Markdown document to process.
    api_key : str
        DeepSeek API key passed to every LLM agent call.

    Returns
    -------
    str
        Final polished HTML document (``<!DOCTYPE html>`` through
        ``</html>``).

    Raises
    ------
    RuntimeError
        If the Supervisor step fails or any unrecoverable error occurs.
    """
    _log.info("Pipeline start — document_id=%s", document_id)

    # ── Step 1: Supervisor — split into sections & batches ──────────
    supervisor_result = await run_supervisor(raw_md, api_key)
    sections: list[dict[str, Any]] = supervisor_result["sections"]
    batches: list[list[dict[str, Any]]] = supervisor_result["batches"]

    if not sections:
        raise RuntimeError("Supervisor produced zero sections — cannot continue.")

    _log.info("Supervisor returned %d sections in %d batch(es)", len(sections), len(batches))

    # Build a global summary from every section's LLM-generated summary
    global_summary = "\n".join(
        sec.get("summary", "") for sec in sections if sec.get("summary")
    )
    if not global_summary.strip():
        global_summary = raw_md[:500]  # fallback: first 500 chars of raw MD

    # ── Step 2: Process each batch sequentially ─────────────────────
    # Sections *within* a batch are processed concurrently (asyncio.gather).
    passed_chapters: list[dict[str, Any]] = []

    for batch_idx, batch in enumerate(batches):
        _log.info("Processing batch %d/%d (%d sections)", batch_idx + 1, len(batches), len(batch))

        batch_results = await asyncio.gather(
            *[_process_section(sec, global_summary, api_key) for sec in batch],
        )
        passed_chapters.extend(batch_results)

    # ── Step 3: Polisher — wrap everything into a styled HTML page ──
    _log.info("Polishing %d chapter(s) into final HTML", len(passed_chapters))
    final_html = await polish_html(passed_chapters, api_key)

    # ── Step 4: Redis cache (24-hour TTL) ──────────────────────────
    redis = Redis.from_url(REDIS_URL, decode_responses=True)
    try:
        await cache_html(redis, document_id, final_html)
        _log.info("Cached HTML for document_id=%s (24h TTL)", document_id)
    finally:
        await redis.aclose()

    _log.info("Pipeline complete — document_id=%s", document_id)
    return final_html


# ---------------------------------------------------------------------------
# Per-section processing with retry
# ---------------------------------------------------------------------------


async def _process_section(
    section: dict[str, Any],
    global_summary: str,
    api_key: str,
) -> dict[str, Any]:
    """Convert one section and audit it, retrying on failure.

    Returns a chapter dict suitable for ``polish_html``:

    .. code-block:: python

        {"id": "s1", "title": "...", "html": "..."}

    If all ``MAX_CONVERSION_RETRIES`` attempts fail the converted HTML
    is replaced by the raw Markdown wrapped in a warning ``<div>`` so
    that no content is ever silently dropped.
    """
    section_md = section["content"]
    section_id = section["id"]
    section_title = section["title"]

    for attempt in range(1, MAX_CONVERSION_RETRIES + 1):
        html_fragment = await convert_section(section_md, global_summary, api_key)

        audit_result = await audit_section(section_md, html_fragment, api_key)

        if audit_result["result"] == "PASS":
            _log.debug("Section %s passed audit on attempt %d", section_id, attempt)
            return {"id": section_id, "title": section_title, "html": html_fragment}

        _log.warning(
            "Section %s audit FAILED (attempt %d/%d): %s",
            section_id,
            attempt,
            MAX_CONVERSION_RETRIES,
            "; ".join(audit_result.get("issues", [])),
        )

    # ── All retries exhausted — produce fallback ────────────────────
    _log.error(
        "Section %s failed audit after %d attempts. Emitting raw-MD fallback.",
        section_id,
        MAX_CONVERSION_RETRIES,
    )
    # HTML-escape the raw Markdown for safe embedding inside <pre>
    escaped_md = (
        section_md.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    fallback_html = (
        '<div class="warning">⚠️ 此章节 AI 转换失败，以下为原始内容</div>\n'
        f"<pre>{escaped_md}</pre>"
    )
    return {"id": section_id, "title": section_title, "html": fallback_html}


# ---------------------------------------------------------------------------
# Database helper
# ---------------------------------------------------------------------------


async def _update_document_status(doc_id: str, status: str, html: str | None = None) -> None:
    """Update a Document's status (and optionally ``html_output``) in the database.

    Parameters
    ----------
    doc_id : str
        Document UUID (as a string).
    status : str
        New status value (e.g. ``"processing"``, ``"done"``, ``"failed"``).
    html : str, optional
        If provided, also set ``html_output`` on the Document row.
    """
    from app.db import async_session  # noqa: PLC0415 (late import to avoid circular dep)
    from app.models import Document  # noqa: PLC0415

    async with async_session() as db:
        doc = await db.get(Document, doc_id)
        if doc is not None:
            doc.status = status
            if html is not None:
                doc.html_output = html
            await db.commit()
            _log.debug("Document %s → status=%s", doc_id, status)
        else:
            _log.warning("Document %s not found — status update skipped", doc_id)
