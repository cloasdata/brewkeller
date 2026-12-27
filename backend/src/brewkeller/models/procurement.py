from __future__ import annotations

from datetime import date

from sqlalchemy import Boolean, Date, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from brewkeller.db.base import Base, TimestampMixin


class GoodsReceipt(TimestampMixin, Base):
    """Incoming ingredient delivery with inspection checkpoints and line items."""

    __tablename__ = "goods_receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    supplier_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    supplier_name_snapshot: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    reference_number: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    received_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    packaging_ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    temperature_ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    condition_status: Mapped[str] = mapped_column(String(24), nullable=False, default="ok")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    supplier = relationship("Supplier", lazy="selectin")
    items: Mapped[list[GoodsReceiptItem]] = relationship(
        "GoodsReceiptItem",
        back_populates="receipt",
        cascade="all, delete-orphan",
        order_by="GoodsReceiptItem.id.asc()",
        lazy="selectin",
    )


class GoodsReceiptItem(TimestampMixin, Base):
    """Single inspected ingredient line item inside a goods receipt."""

    __tablename__ = "goods_receipt_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    receipt_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("goods_receipts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ingredient_type: Mapped[str] = mapped_column(String(20), nullable=False)
    ingredient_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    ingredient_name_snapshot: Mapped[str] = mapped_column(String(140), nullable=False)
    supplier_sku: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    ordered_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    received_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    unit: Mapped[str] = mapped_column(String(20), nullable=False, default="kg")
    unit_price_eur: Mapped[float | None] = mapped_column(Float, nullable=True)
    lot_number: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    best_before_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    storage_location: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    harvest_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    measured_alpha_acid_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    malt_form: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    inspection_ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    inspection_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    applied_to_inventory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    receipt: Mapped[GoodsReceipt] = relationship("GoodsReceipt", back_populates="items")
