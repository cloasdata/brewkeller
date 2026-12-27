from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

IngredientType = Literal["malt", "hop", "yeast", "misc"]
ReceiptConditionStatus = Literal["ok", "hinweis", "reklamation"]


class ShoppingListRequest(BaseModel):
    """Input filters for computing an aggregated ingredient shopping list."""

    include_empty: bool = False
    include_low: bool = False
    include_expiring_days: int | None = Field(default=None, ge=0, le=365)
    recipe_ids: list[int] = Field(default_factory=list)
    brew_ids: list[int] = Field(default_factory=list)
    only_missing: bool = True


class ShoppingListItemRead(BaseModel):
    ingredient_type: IngredientType
    ingredient_id: int | None = None
    name: str
    category: str = ""
    malt_form: str = ""
    unit: str
    required_amount: float = 0.0
    stock_amount: float = 0.0
    missing_amount: float = 0.0
    recommended_order_amount: float = 0.0
    estimated_cost_eur: float = 0.0
    unit_price_eur: float = 0.0
    price_unit_label: str = ""
    supplier_id: int | None = None
    supplier_name: str = ""
    supplier_sku: str = ""
    product_url: str = ""
    shop_url: str = ""
    storage_location: str = ""
    best_before_date: date | None = None
    reasons: list[str] = Field(default_factory=list)
    source_names: list[str] = Field(default_factory=list)


class ShoppingListSupplierGroupRead(BaseModel):
    supplier_id: int | None = None
    supplier_name: str
    website_url: str = ""
    search_url_template: str = ""
    is_default_fallback: bool = False
    estimated_total_eur: float = 0.0
    items: list[ShoppingListItemRead] = Field(default_factory=list)


class ShoppingListResponse(BaseModel):
    generated_at: datetime
    total_items: int
    estimated_total_eur: float
    default_supplier_id: int | None = None
    default_supplier_name: str = ""
    groups: list[ShoppingListSupplierGroupRead] = Field(default_factory=list)


class GoodsReceiptItemCreate(BaseModel):
    ingredient_type: IngredientType
    ingredient_id: int | None = None
    ingredient_name_snapshot: str = Field(min_length=1, max_length=140)
    supplier_sku: str = Field(default="", max_length=80)
    ordered_amount: float | None = Field(default=None, ge=0.0)
    received_amount: float = Field(ge=0.0)
    unit: str = Field(default="kg", max_length=20)
    unit_price_eur: float | None = Field(default=None, ge=0.0)
    lot_number: str = Field(default="", max_length=80)
    best_before_date: date | None = None
    storage_location: str = Field(default="", max_length=120)
    harvest_year: int | None = Field(default=None, ge=1990, le=2100)
    measured_alpha_acid_pct: float | None = Field(default=None, ge=0.0, le=35.0)
    malt_form: str = Field(default="", max_length=30)
    inspection_ok: bool = True
    inspection_notes: str = ""


class GoodsReceiptCreate(BaseModel):
    supplier_id: int | None = None
    supplier_name_snapshot: str = Field(default="", max_length=120)
    reference_number: str = Field(default="", max_length=100)
    received_date: date | None = None
    packaging_ok: bool = True
    temperature_ok: bool = True
    condition_status: ReceiptConditionStatus = "ok"
    notes: str = ""
    apply_to_inventory: bool = True
    update_master_data: bool = True
    items: list[GoodsReceiptItemCreate] = Field(min_length=1)


class GoodsReceiptItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    receipt_id: int
    ingredient_type: IngredientType
    ingredient_id: int | None = None
    ingredient_name_snapshot: str
    supplier_sku: str
    ordered_amount: float | None = None
    received_amount: float
    unit: str
    unit_price_eur: float | None = None
    lot_number: str
    best_before_date: date | None = None
    storage_location: str
    harvest_year: int | None = None
    measured_alpha_acid_pct: float | None = None
    malt_form: str
    inspection_ok: bool
    inspection_notes: str
    applied_to_inventory: bool


class GoodsReceiptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    supplier_id: int | None = None
    supplier_name_snapshot: str
    reference_number: str
    received_date: date
    packaging_ok: bool
    temperature_ok: bool
    condition_status: str
    notes: str
    items: list[GoodsReceiptItemRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class LabelSelectionItem(BaseModel):
    ingredient_type: IngredientType
    ingredient_id: int
    copies: int = Field(default=1, ge=1, le=50)


class IngredientLabelRequest(BaseModel):
    receipt_id: int | None = None
    items: list[LabelSelectionItem] = Field(default_factory=list)
    base_url: str = Field(default="", max_length=300)


class LabelAttributeRead(BaseModel):
    key: str
    label_de: str
    label_en: str
    value: str


class IngredientLabelItemRead(BaseModel):
    label_id: str
    ingredient_type: IngredientType
    ingredient_id: int | None = None
    title: str
    subtitle: str = ""
    category: str = ""
    attributes: list[LabelAttributeRead] = Field(default_factory=list)
    lot_number: str = ""
    best_before_date: date | None = None
    received_date: date | None = None
    storage_location: str = ""
    supplier_name: str = ""
    supplier_sku: str = ""
    quantity: float | None = None
    unit: str = ""
    qr_path: str = ""
    qr_payload: str = ""


class IngredientLabelDocumentRead(BaseModel):
    """Abstract, printer-agnostic label payload ready for future printer plugins."""

    schema_version: str = "1.0"
    generated_at: datetime
    source_type: Literal["goods_receipt", "inventory"]
    source_reference: str = ""
    items: list[IngredientLabelItemRead] = Field(default_factory=list)
