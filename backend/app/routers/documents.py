"""CRUD endpoints for document upload and retrieval."""
import asyncio
import hashlib
import logging
import re
import uuid

from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import Document, Batch
from app.redis_client import (
    get_md5_dedup,
    get_progress as get_redis_progress,
    get_redis,
    set_md5_dedup,
)

_log = logging.getLogger(__name__)


# ── Background pipeline runner ──────────────────────────────────────


async def _run_pipeline_background(
    document_id: uuid.UUID,
    raw_md: str,
    api_key: str,
) -> None:
    """Execute the full document pipeline as a background task.

    Updates the Document status throughout: ``processing`` → ``done``
    on success, or ``processing`` → ``failed`` on any unhandled error.
    Stores the resulting HTML in ``Document.html_output`` on success.
    """
    from app.agents.orchestrator import run_pipeline  # noqa: PLC0415
    from app.db import async_session  # noqa: PLC0415
    from app.models import Document  # noqa: PLC0415

    # ── Mark as processing (with retry for race condition) ──────
    async with async_session() as db:
        try:
            doc = await db.get(Document, document_id)
            # Retry loop — the upload session may still be committing
            for _ in range(3):
                if doc is not None:
                    break
                await asyncio.sleep(0.5)
                await db.rollback()  # close stale tx before retry
                doc = await db.get(Document, document_id)
            if doc is None:
                _log.error("Background pipeline: Document %s not found after retry — aborting.", document_id)
                return
            doc.status = "processing"
            await db.commit()
            _log.info("Background pipeline: Document %s → processing", document_id)
        except Exception:
            await db.rollback()
            raise

    # ── Run the pipeline ────────────────────────────────────────
    try:
        final_html, section_count = await run_pipeline(str(document_id), raw_md, api_key)
    except Exception:
        _log.exception("Background pipeline: Document %s failed.", document_id)
        async with async_session() as db:
            try:
                doc = await db.get(Document, document_id)
                if doc:
                    doc.status = "failed"
                    await db.commit()
            except Exception:
                await db.rollback()
        return

    # ── Mark as done with the result HTML ───────────────────────
    async with async_session() as db:
        try:
            doc = await db.get(Document, document_id)
            if doc:
                doc.status = "done"
                doc.html_output = final_html
                doc.section_count = section_count
                await db.commit()
                _log.info("Background pipeline: Document %s → done", document_id)
        except Exception:
            await db.rollback()
            raise


router = APIRouter(prefix="/api", tags=["documents"])


# ── Pydantic response schemas ──────────────────────────────────────


class DocumentSummary(BaseModel):
    """Lightweight document info for list views."""

    id: uuid.UUID
    title: str
    summary: str
    section_count: int
    created_at: str

    model_config = {"from_attributes": True}


class DocumentDetail(BaseModel):
    """Full document detail for a single-document view."""

    id: uuid.UUID
    title: str
    html: str | None
    status: str
    section_count: int
    created_at: str  # ISO-format datetime string

    model_config = {"from_attributes": True}


class UploadResponse(BaseModel):
    """Response returned after a successful upload."""

    document_id: uuid.UUID
    title: str
    cached: bool = False


class ProgressResponse(BaseModel):
    """Current processing progress for a document."""

    current_batch: int
    total_batches: int
    status: str


# ── Helper ─────────────────────────────────────────────────────────


def _extract_title(md_content: str, filename: str) -> str:
    """Extract the first H1 line from Markdown, or fall back to filename."""
    match = re.search(r"^#\s+(.+)$", md_content, re.MULTILINE)
    if match:
        return match.group(1).strip()
    name = filename.rsplit(".", 1)[0] if "." in filename else filename
    return name.strip()


def _extract_summary(md_content: str) -> str:
    """Extract first non-empty paragraph after title (skip headings/blockquotes)."""
    lines = md_content.split("\n")
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith(">"):
            continue
        # Return up to 140 chars of first real paragraph
        return stripped[:140] + ("..." if len(stripped) > 140 else "")
    return ""


# ── Endpoints ──────────────────────────────────────────────────────


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    x_api_key: str = Header(..., alias="X-API-Key", description="DeepSeek API key"),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> UploadResponse:
    """Upload a Markdown file, parse its title, and create a pending Document.

    MD5-based deduplication: if the same exact content has been uploaded
    before (within 7 days), the existing ``document_id`` is returned with
    ``cached: true`` and no new row is created.
    """
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename is required.",
        )

    # ── Size limit: 10 MB (pre-check via Content-Length, then full read) ──
    MAX_SIZE = 10 * 1024 * 1024  # 10 MiB
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > MAX_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File too large ({content_length} bytes). Maximum is {MAX_SIZE} bytes.",
        )
    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File too large ({len(raw_bytes)} bytes). Maximum is {MAX_SIZE} bytes.",
        )
    md_content = raw_bytes.decode("utf-8")

    # ── MD5 dedup check ──────────────────────────────────────────
    md5_hash = hashlib.md5(md_content.encode()).hexdigest()
    existing_doc_id = await get_md5_dedup(redis, md5_hash)
    if existing_doc_id is not None:
        # Fetch the existing document to return its title
        stmt = select(Document).where(Document.id == uuid.UUID(existing_doc_id))
        result = await db.execute(stmt)
        existing_doc = result.scalar_one_or_none()
        title = existing_doc.title if existing_doc else _extract_title(md_content, file.filename)
        return UploadResponse(
            document_id=uuid.UUID(existing_doc_id),
            title=title,
            cached=True,
        )

    # ── Create new document ──────────────────────────────────────
    title = _extract_title(md_content, file.filename)

    document = Document(
        id=uuid.uuid4(),
        title=title,
        raw_md=md_content,
        status="pending",
        section_count=0,
    )
    db.add(document)
    await db.flush()  # ensure ID is populated before commit
    await db.commit()  # commit now so the background task can see the row

    # Record the MD5 mapping so future uploads of the same content
    # short-circuit via the dedup check above.
    await set_md5_dedup(redis, md5_hash, str(document.id))

    # ── Kick off the conversion pipeline in the background ────────
    asyncio.create_task(
        _run_pipeline_background(document.id, md_content, x_api_key)
    )

    return UploadResponse(document_id=document.id, title=document.title)


@router.get("/documents", response_model=list[DocumentSummary])
async def list_documents(
    db: AsyncSession = Depends(get_db),
) -> list[DocumentSummary]:
    """Return up to 50 documents, newest first."""
    stmt = (
        select(Document)
        .order_by(Document.created_at.desc())
        .limit(50)
    )
    result = await db.execute(stmt)
    documents = result.scalars().all()

    return [
        DocumentSummary(
            id=d.id,
            title=d.title,
            summary=_extract_summary(d.raw_md),
            section_count=d.section_count,
            created_at=d.created_at.isoformat() if d.created_at else "",
        )
        for d in documents
    ]


@router.get("/documents/{doc_id}", response_model=DocumentDetail)
async def get_document(
    doc_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> DocumentDetail:
    """Return full detail for a single document."""
    stmt = select(Document).where(Document.id == doc_id)
    result = await db.execute(stmt)
    document = result.scalar_one_or_none()

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    return DocumentDetail(
        id=document.id,
        title=document.title,
        html=document.html_output,
        status=document.status,
        section_count=document.section_count,
        created_at=document.created_at.isoformat() if document.created_at else "",
    )


@router.get("/documents/{doc_id}/progress", response_model=ProgressResponse)
async def get_document_progress(
    doc_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> ProgressResponse:
    """Return processing progress for a document.

    Checks Redis first (written by the conversion worker).  Falls back
    to the Batch table when no Redis entry exists.
    """
    # Try Redis first — the conversion worker writes progress here.
    redis_progress = await get_redis_progress(redis, str(doc_id))
    if redis_progress is not None:
        return ProgressResponse(
            current_batch=redis_progress["current"],
            total_batches=redis_progress["total"],
            status=redis_progress["status"],
        )

    # Fall back to database (document + batch tables).
    doc_stmt = select(Document).where(Document.id == doc_id)
    doc_result = await db.execute(doc_stmt)
    document = doc_result.scalar_one_or_none()

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    # Count batches for this document
    count_stmt = select(func.count()).select_from(Batch).where(Batch.document_id == doc_id)
    count_result = await db.execute(count_stmt)
    total_batches: int = count_result.scalar() or 0

    # Count completed (non-pending, non-failed) batches as "current"
    done_stmt = (
        select(func.count())
        .select_from(Batch)
        .where(Batch.document_id == doc_id, Batch.status == "done")
    )
    done_result = await db.execute(done_stmt)
    current_batch: int = done_result.scalar() or 0

    return ProgressResponse(
        current_batch=current_batch,
        total_batches=total_batches,
        status=document.status,
    )
