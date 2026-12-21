"""SQLAlchemy 2.0 ORM model for the `return_requests` table."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database.base import Base

if TYPE_CHECKING:
    from src.database.models.order import Order


class ReturnStatus(StrEnum):
    """Valid lifecycle statuses for a return request."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    COMPLETED = "completed"


ACTIVE_RETURN_STATUSES: frozenset[str] = frozenset(
    {
        ReturnStatus.PENDING.value,
        ReturnStatus.APPROVED.value,
        ReturnStatus.COMPLETED.value,
    }
)


class ReturnRequest(Base):
    """Represents a customer return request linked to an existing order."""

    __tablename__ = "return_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    return_code: Mapped[str] = mapped_column(String(16), nullable=False)
    order_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ReturnStatus.PENDING.value,
        server_default=text(f"'{ReturnStatus.PENDING.value}'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    order: Mapped[Order] = relationship("Order", back_populates="return_requests")

    __table_args__ = (
        Index("uq_return_requests_return_code", "return_code", unique=True),
        Index("ix_return_requests_order_id", "order_id"),
        Index(
            "uq_return_requests_active_order",
            "order_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'approved', 'completed')"),
            sqlite_where=text("status IN ('pending', 'approved', 'completed')"),
        ),
        CheckConstraint(
            "return_code ~ '^RET-[0-9]{4,}$'",
            name="return_code_format",
        ),
        CheckConstraint(
            "char_length(trim(reason)) >= 3",
            name="reason_min_length",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'completed')",
            name="status_valid",
        ),
    )

    def __repr__(self) -> str:
        """Return a readable debug representation of the return request."""
        return (
            f"ReturnRequest(id={self.id!r}, return_code={self.return_code!r}, "
            f"order_id={self.order_id!r}, status={self.status!r})"
        )
