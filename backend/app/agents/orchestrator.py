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
from app.redis_client import REDIS_URL, cache_html, set_progress

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MAX_CONVERSION_RETRIES = 3  # total attempts (1 initial + 2 retries)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


async def run_pipeline(document_id: str, raw_md: str, api_key: str) -> tuple[str, int]:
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
    tuple[str, int]
        (Final polished HTML document, Number of sections).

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

    total_batches = len(batches)

    # ── Open Redis for progress + caching ──────────────────────────
    redis = Redis.from_url(REDIS_URL, decode_responses=True)
    try:
        await set_progress(redis, document_id, 0, total_batches, "processing")
        _log.info("Progress: 0/%d — started", total_batches)

        # ── Step 2: Process each batch sequentially ────────────────
        # Sections *within* a batch are processed concurrently (asyncio.gather).
        passed_chapters: list[dict[str, Any]] = []

        for batch_idx, batch in enumerate(batches):
            _log.info(
                "Processing batch %d/%d (%d sections)",
                batch_idx + 1, total_batches, len(batch),
            )

            batch_results = await asyncio.gather(
                *[_process_section(sec, global_summary, api_key) for sec in batch],
            )
            passed_chapters.extend(batch_results)

            await set_progress(redis, document_id, batch_idx + 1, total_batches, "processing")
            _log.info("Progress: %d/%d — batch done", batch_idx + 1, total_batches)

        # ── Step 3: Polisher — wrap everything into a styled HTML page ──
        _log.info("Polishing %d chapter(s) into final HTML", len(passed_chapters))
        final_html = await polish_html(passed_chapters, api_key)

        # ── Step 4: Redis cache (24-hour TTL) ──────────────────────
        await cache_html(redis, document_id, final_html)
        await set_progress(redis, document_id, total_batches, total_batches, "done")
        _log.info("Cached HTML for document_id=%s (24h TTL)", document_id)
    finally:
        await redis.aclose()

    _log.info("Pipeline complete — document_id=%s (%d sections)", document_id, len(sections))
    return final_html, len(sections)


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
