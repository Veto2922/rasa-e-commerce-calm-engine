"""SQLAlchemy 2.0 ORM model for the `orders` table."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database.base import Base

if TYPE_CHECKING:
    from src.database.models.return_request import ReturnRequest
    from src.database.models.shoe import Shoe


class OrderStatus(StrEnum):
    """Valid lifecycle statuses for a shoe order."""

    CONFIRMED = "confirmed"
    DELIVERED = "delivered"
    RETURNED = "returned"
    CANCELLED = "cancelled"


RETURN_ELIGIBLE_STATUSES: frozenset[str] = frozenset(
    {OrderStatus.CONFIRMED.value, OrderStatus.DELIVERED.value}
)


class Order(Base):
    """Represents a placed customer shoe order (quantity = 1 per order)."""

    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_code: Mapped[str] = mapped_column(String(16), nullable=False)
    customer_name: Mapped[str] = mapped_column(String(80), nullable=False)
    shoe_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("shoes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=OrderStatus.CONFIRMED.value,
        server_default=text(f"'{OrderStatus.CONFIRMED.value}'"),
    )
    total_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    shoe: Mapped[Shoe] = relationship("Shoe", back_populates="orders")
    return_requests: Mapped[list[ReturnRequest]] = relationship(
        "ReturnRequest",
        back_populates="order",
        passive_deletes=True,
    )

    __table_args__ = (
        Index("uq_orders_order_code", "order_code", unique=True),
        Index("ix_orders_shoe_id", "shoe_id"),
        CheckConstraint(
            "order_code ~ '^ORD-[0-9]{4,}$'",
            name="order_code_format",
        ),
        CheckConstraint(
            "char_length(trim(customer_name)) >= 2",
            name="customer_name_min_length",
        ),
        CheckConstraint(
            "status IN ('confirmed', 'delivered', 'returned', 'cancelled')",
            name="status_valid",
        ),
        CheckConstraint("total_price > 0", name="total_price_positive"),
    )

    def __repr__(self) -> str:
        """Return a readable debug representation of the order."""
        return (
            f"Order(id={self.id!r}, order_code={self.order_code!r}, "
            f"customer_name={self.customer_name!r}, shoe_id={self.shoe_id!r}, "
            f"status={self.status!r}, total_price={self.total_price!r})"
        )
