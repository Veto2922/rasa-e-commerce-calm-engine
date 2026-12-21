"""SQLAlchemy 2.0 ORM model for the `shoes` catalog table."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database.base import Base

if TYPE_CHECKING:
    from src.database.models.order import Order


class Shoe(Base):
    """Represents a single `(name, size)` shoe SKU variant in inventory."""

    __tablename__ = "shoes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    size: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    stock_quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )

    orders: Mapped[list[Order]] = relationship(
        "Order",
        back_populates="shoe",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("name", "size", name="uq_shoes_name_size"),
        CheckConstraint("size > 0", name="size_positive"),
        CheckConstraint("price > 0", name="price_positive"),
        CheckConstraint("stock_quantity >= 0", name="stock_quantity_non_negative"),
        Index("ix_shoes_name_lower", func.lower(name)),
    )

    def __repr__(self) -> str:
        """Return a readable debug representation of the shoe SKU."""
        return (
            f"Shoe(id={self.id!r}, name={self.name!r}, size={self.size!r}, "
            f"price={self.price!r}, stock_quantity={self.stock_quantity!r})"
        )
