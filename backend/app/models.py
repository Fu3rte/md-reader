"""SQLAlchemy ORM models for MD Reader."""
import uuid

from sqlalchemy import (
    ARRAY,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.db import Base


class Document(Base):
    __tablename__ = "documents"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    title = Column(Text, nullable=False)
    raw_md = Column(Text, nullable=False)
    html_output = Column(Text, nullable=True)
    status = Column(Text, nullable=False, default="pending", server_default=text("'pending'"))
    section_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )
    completed_at = Column(DateTime(timezone=True), nullable=True)


class Batch(Base):
    __tablename__ = "batches"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    document_id = Column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    batch_no = Column(Integer, nullable=False)
    section_ids = Column(ARRAY(Text), nullable=False, default=[])
    status = Column(Text, nullable=False, default="pending", server_default=text("'pending'"))
    started_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)


class AuditReport(Base):
    __tablename__ = "audit_reports"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="CASCADE"),
        nullable=False,
    )
    section_id = Column(Text, nullable=False)
    result = Column(Text, nullable=False)  # "PASS" or "FAIL"
    diff_json = Column(JSONB, nullable=True)
    retry_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )
