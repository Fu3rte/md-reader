"""Supervisor Agent — splits a Markdown document into H2-headed sections
and groups them into execution batches (max 3 per batch).

Uses LangGraph ``StateGraph`` for orchestration and ``DeepSeekClient``
to produce a brief summary / topic label for each section.
"""

from __future__ import annotations

import logging
import re
from typing import Any, TypedDict

from langgraph.graph import StateGraph

from app.agents.deepseek_client import DeepSeekClient

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
H2_RE = re.compile(r"^## (.+)$", re.MULTILINE)
BATCH_SIZE = 3
SECTION_ID_PREFIX = "s"

# ---------------------------------------------------------------------------
# Typed state
# ---------------------------------------------------------------------------


class SupervisorState(TypedDict):
    """State managed by the supervisor graph.

    Attributes
    ----------
    raw_md : str
        The full Markdown document provided as input.
    sections : list[dict[str, Any]]
        Detected sections, each with keys ``id``, ``title``, ``content``,
        ``summary``.
    batches : list[list[dict[str, Any]]]
        Sections grouped into batches of at most ``BATCH_SIZE``.
    error : str | None
        Error message if any step failed; ``None`` on success.
    """

    raw_md: str
    sections: list[dict[str, Any]]
    batches: list[list[dict[str, Any]]]
    error: str | None
    _api_key: str | None  # Internal: passed via state for LangGraph node access


# ---------------------------------------------------------------------------
# Graph node implementations
# ---------------------------------------------------------------------------


def _split_into_sections(raw_md: str) -> list[dict[str, Any]]:
    """Split *raw_md* on H2 headings (``## Title``).

    Returns a list of section dicts:
    ``[{"id": "s1", "title": str, "content": str}, …]``

    If no H2 heading is found the entire document is returned as a single
    section with id ``s1`` and title ``"Document"``.
    """
    matches = list(H2_RE.finditer(raw_md))

    # No H2 headings → treat the whole document as one section.
    if not matches:
        return [
            {
                "id": f"{SECTION_ID_PREFIX}1",
                "title": "Document",
                "content": raw_md.strip(),
            }
        ]

    lines = raw_md.splitlines(keepends=True)
    sections: list[dict[str, Any]] = []

    for idx, match in enumerate(matches):
        # start_line is 1-indexed for readability; end_line computed below
        start_line = raw_md[: match.start()].count("\n") + 1
        title = match.group(1).strip()
        section_id = f"{SECTION_ID_PREFIX}{idx + 1}"

        # Determine end_line — content runs until the next H2 (or EOF)
        if idx + 1 < len(matches):
            end_line = raw_md[: matches[idx + 1].start()].count("\n") + 1
        else:
            end_line = len(lines)

        # Extract the raw content lines for this section (trim trailing blank)
        content_lines = lines[start_line - 1 : end_line]
        content = "".join(content_lines).rstrip()

        sections.append(
            {
                "id": section_id,
                "title": title,
                "content": content,
            }
        )

    return sections


def detect_headings(state: SupervisorState) -> dict[str, Any]:
    """Graph node — detect H2 headings and split the document into sections.

    Writes to ``sections``.  On failure sets ``error``.
    """
    try:
        raw_md = state["raw_md"]
        if not raw_md or not raw_md.strip():
            return {"sections": [], "error": "Input Markdown is empty."}
        sections = _split_into_sections(raw_md)
        return {"sections": sections, "error": None}
    except Exception as exc:
        _log.exception("Heading detection failed")
        return {"sections": [], "error": str(exc)}


async def summarize_sections(state: SupervisorState) -> dict[str, Any]:
    """Graph node — use DeepSeekClient to produce a short summary for each
    section.

    The summaries are stored back into the section dicts under the ``summary``
    key.

    Requires an ``api_key`` injected via the ``_api_key`` entry in the graph's
    **metadata** (set during compilation).
    """
    sections = state.get("sections", [])
    if not sections:
        return {}

    # Retrieve api_key from metadata (injected at invocation time).
    # This keeps the node signature uniform so LangGraph can run it.
    api_key: str | None = state.get("_api_key")
    if not api_key:
        _log.warning("No api_key available — skipping LLM summarization.")
        for sec in sections:
            sec["summary"] = f"Section {sec['title']}"
        return {"sections": sections}

    client = DeepSeekClient(api_key=api_key)

    for sec in sections:
        try:
            prompt = (
                "You are a document-analysis assistant. Read the Markdown "
                "section below and produce a concise summary (2-3 sentences) "
                "of its key content. Return ONLY the summary text, no preamble.\n\n"
                f"## {sec['title']}\n\n{sec['content']}"
            )
            summary = await client.invoke(prompt)
            sec["summary"] = summary.strip()
        except Exception as exc:
            _log.warning("Summary failed for section %s: %s", sec["id"], exc)
            sec["summary"] = f"Section {sec['title']}"

    return {"sections": sections}


def create_batches(state: SupervisorState) -> dict[str, Any]:
    """Graph node — group sections into batches of at most ``BATCH_SIZE``.

    Each batch is a list of section dicts.  Writes to ``batches``.
    """
    sections = state.get("sections", [])
    if not sections:
        return {"batches": [], "error": "No sections to batch."}

    batches: list[list[dict[str, Any]]] = []
    for i in range(0, len(sections), BATCH_SIZE):
        batches.append(sections[i : i + BATCH_SIZE])

    return {"batches": batches, "error": None}


# ---------------------------------------------------------------------------
# Graph construction
# ---------------------------------------------------------------------------

_supervisor_graph: StateGraph | None = None


def _build_graph() -> StateGraph:
    """Build and compile the supervisor ``StateGraph`` (cached)."""
    global _supervisor_graph

    if _supervisor_graph is not None:
        return _supervisor_graph

    builder = StateGraph(SupervisorState)

    # Register nodes
    builder.add_node("detect_headings", detect_headings)
    builder.add_node("summarize_sections", summarize_sections)
    builder.add_node("create_batches", create_batches)

    # Flow: detect → summarize → batch
    builder.set_entry_point("detect_headings")
    builder.add_edge("detect_headings", "summarize_sections")
    builder.add_edge("summarize_sections", "create_batches")
    builder.set_finish_point("create_batches")

    _supervisor_graph = builder.compile()
    return _supervisor_graph


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


async def run_supervisor(raw_md: str, api_key: str) -> dict[str, Any]:
    """Split a Markdown document into H2-headed sections and group them into
    execution batches of at most 3.

    Parameters
    ----------
    raw_md : str
        The full Markdown document to process.
    api_key : str
        DeepSeek API key (passed to ``DeepSeekClient``).

    Returns
    -------
    dict
        ``{"sections": list[dict], "batches": list[list[dict]]}``

        Each section dict::

            {
                "id": "s1",
                "title": "...",
                "content": "raw markdown...",
                "summary": "LLM-generated 2-3 sentence summary"
            }

        Each batch is a list of section dicts (max 3).

    Raises
    ------
    RuntimeError
        If the graph execution fails and no error was captured in state.
    """
    graph = _build_graph()

    # Seed state + inject api_key under a private key so the graph nodes
    # can access it without polluting the public state schema.
    initial_state: dict[str, Any] = {
        "raw_md": raw_md,
        "sections": [],
        "batches": [],
        "error": None,
        "_api_key": api_key,
    }

    result = await graph.ainvoke(initial_state)

    if result.get("error"):
        raise RuntimeError(f"Supervisor graph failed: {result['error']}")

    return {
        "sections": result.get("sections", []),
        "batches": result.get("batches", []),
    }
