"""Abstract, printer-agnostic ingredient label builder (plugin-ready schema v1.0)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.models import GoodsReceipt, GoodsReceiptItem, Hop, Malt, MiscIngredient, Yeast
from brewkeller.schemas.procurement import (
    IngredientLabelDocumentRead,
    IngredientLabelItemRead,
    IngredientLabelRequest,
    IngredientType,
    LabelAttributeRead,
)

TAB_BY_TYPE: dict[IngredientType, str] = {
    "malt": "malts",
    "hop": "hops",
    "yeast": "yeasts",
    "misc": "misc",
}


def _fmt_num(val: float, decimals: int = 1) -> str:
    formatted = f"{val:.{decimals}f}"
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return formatted


def _build_qr(base_url: str, itype: IngredientType, ingredient_id: int | None) -> tuple[str, str]:
    tab = TAB_BY_TYPE[itype]
    qr_path = f"/rohstoffe?tab={tab}&item={ingredient_id}" if ingredient_id else f"/rohstoffe?tab={tab}"
    cleaned_base = (base_url or "").strip().rstrip("/")
    qr_payload = f"{cleaned_base}{qr_path}" if cleaned_base else qr_path
    return qr_path, qr_payload


def _attributes_from_inventory(
    inv: Malt | Hop | Yeast | MiscIngredient | None,
    receipt_item: GoodsReceiptItem | None = None,
) -> tuple[str, str, list[LabelAttributeRead]]:
    attrs: list[LabelAttributeRead] = []
    if isinstance(inv, Malt):
        category = inv.category
        malt_form = (receipt_item.malt_form if receipt_item and receipt_item.malt_form else inv.malt_form) or "ungeschrotet"
        subtitle = f"{category} · {malt_form}"
        attrs.append(
            LabelAttributeRead(
                key="color_ebc",
                label_de="Farbe",
                label_en="Color",
                value=f"{_fmt_num(inv.color_ebc, 1)} EBC",
            )
        )
        attrs.append(
            LabelAttributeRead(
                key="malt_form",
                label_de="Schrotung",
                label_en="Milling",
                value=malt_form,
            )
        )
        attrs.append(
            LabelAttributeRead(
                key="max_share_pct",
                label_de="Zugabelimit",
                label_en="Max Share",
                value=f"max. {_fmt_num(inv.max_share_pct, 0)} %",
            )
        )
        return category, subtitle, attrs

    if isinstance(inv, Hop):
        category = inv.hop_type
        alpha = (
            receipt_item.measured_alpha_acid_pct
            if receipt_item and receipt_item.measured_alpha_acid_pct is not None
            else inv.alpha_acid_pct
        )
        harvest = (
            receipt_item.harvest_year
            if receipt_item and receipt_item.harvest_year is not None
            else inv.harvest_year
        )
        subtitle = f"{inv.hop_type} · {inv.hop_form}"
        attrs.append(
            LabelAttributeRead(
                key="alpha_acid_pct",
                label_de="Alphasäure",
                label_en="Alpha Acid",
                value=f"{_fmt_num(alpha, 1)} %",
            )
        )
        if harvest is not None:
            attrs.append(
                LabelAttributeRead(
                    key="harvest_year",
                    label_de="Erntejahr",
                    label_en="Harvest Year",
                    value=str(harvest),
                )
            )
        attrs.append(
            LabelAttributeRead(
                key="hop_form",
                label_de="Form",
                label_en="Form",
                value=inv.hop_form,
            )
        )
        return category, subtitle, attrs

    if isinstance(inv, Yeast):
        category = inv.yeast_type
        subtitle = f"{inv.yeast_type} · {inv.yeast_form}"
        attrs.append(
            LabelAttributeRead(
                key="temp_range_c",
                label_de="Gärtemperatur",
                label_en="Fermentation Temp",
                value=f"{_fmt_num(inv.temp_min_c, 0)}–{_fmt_num(inv.temp_max_c, 0)} °C",
            )
        )
        attrs.append(
            LabelAttributeRead(
                key="attenuation_pct",
                label_de="EVG",
                label_en="Attenuation",
                value=f"{_fmt_num(inv.attenuation_pct, 0)} %",
            )
        )
        attrs.append(
            LabelAttributeRead(
                key="flocculation",
                label_de="Flockung",
                label_en="Flocculation",
                value=inv.flocculation,
            )
        )
        return category, subtitle, attrs

    if isinstance(inv, MiscIngredient):
        category = inv.category
        subtitle = inv.category
        if inv.extract_potential_pct > 0:
            attrs.append(
                LabelAttributeRead(
                    key="extract_potential_pct",
                    label_de="Extrakt",
                    label_en="Extract",
                    value=f"{_fmt_num(inv.extract_potential_pct, 0)} %",
                )
            )
        return category, subtitle, attrs

    # Fallback when receipt item is not linked to an inventory record
    if receipt_item is not None:
        if receipt_item.measured_alpha_acid_pct is not None:
            attrs.append(
                LabelAttributeRead(
                    key="alpha_acid_pct",
                    label_de="Alphasäure",
                    label_en="Alpha Acid",
                    value=f"{_fmt_num(receipt_item.measured_alpha_acid_pct, 1)} %",
                )
            )
        if receipt_item.harvest_year is not None:
            attrs.append(
                LabelAttributeRead(
                    key="harvest_year",
                    label_de="Erntejahr",
                    label_en="Harvest Year",
                    value=str(receipt_item.harvest_year),
                )
            )
        if receipt_item.malt_form:
            attrs.append(
                LabelAttributeRead(
                    key="malt_form",
                    label_de="Schrotung",
                    label_en="Milling",
                    value=receipt_item.malt_form,
                )
            )
    return "", "", attrs


async def _load_inv(
    session: AsyncSession, itype: IngredientType, ingredient_id: int
) -> Malt | Hop | Yeast | MiscIngredient | None:
    if itype == "malt":
        return await session.get(Malt, ingredient_id)
    if itype == "hop":
        return await session.get(Hop, ingredient_id)
    if itype == "yeast":
        return await session.get(Yeast, ingredient_id)
    return await session.get(MiscIngredient, ingredient_id)


async def build_ingredient_labels(
    session: AsyncSession, req: IngredientLabelRequest
) -> IngredientLabelDocumentRead:
    """Build a structured, printer-agnostic label document from a receipt or inventory selection."""
    label_items: list[IngredientLabelItemRead] = []

    if req.receipt_id is not None:
        receipt = await session.get(GoodsReceipt, req.receipt_id)
        if receipt is None:
            return IngredientLabelDocumentRead(
                schema_version="1.0",
                generated_at=datetime.now(UTC),
                source_type="goods_receipt",
                source_reference="",
                items=[],
            )
        for idx, line in enumerate(receipt.items, start=1):
            itype: IngredientType = line.ingredient_type  # type: ignore[assignment]
            inv = (
                await _load_inv(session, itype, line.ingredient_id)
                if line.ingredient_id is not None
                else None
            )
            category, subtitle, attrs = _attributes_from_inventory(inv, line)
            qr_path, qr_payload = _build_qr(req.base_url, itype, line.ingredient_id)
            label_items.append(
                IngredientLabelItemRead(
                    label_id=f"receipt-{receipt.id}-item-{line.id}-{idx}",
                    ingredient_type=itype,
                    ingredient_id=line.ingredient_id,
                    title=line.ingredient_name_snapshot,
                    subtitle=subtitle,
                    category=category,
                    attributes=attrs,
                    lot_number=line.lot_number or (inv.lot_number if inv else ""),
                    best_before_date=line.best_before_date or (inv.best_before_date if inv else None),
                    received_date=receipt.received_date,
                    storage_location=line.storage_location or (inv.storage_location if inv else ""),
                    supplier_name=receipt.supplier_name_snapshot
                    or (inv.supplier.name if inv and inv.supplier else ""),
                    supplier_sku=line.supplier_sku or (inv.supplier_sku if inv else ""),
                    quantity=line.received_amount,
                    unit=line.unit,
                    qr_path=qr_path,
                    qr_payload=qr_payload,
                )
            )
        return IngredientLabelDocumentRead(
            schema_version="1.0",
            generated_at=datetime.now(UTC),
            source_type="goods_receipt",
            source_reference=receipt.reference_number or f"WE-{receipt.id}",
            items=label_items,
        )

    for sel in req.items:
        inv = await _load_inv(session, sel.ingredient_type, sel.ingredient_id)
        if inv is None:
            continue
        category, subtitle, attrs = _attributes_from_inventory(inv, None)
        qr_path, qr_payload = _build_qr(req.base_url, sel.ingredient_type, inv.id)
        if isinstance(inv, Malt):
            qty, unit = inv.stock_kg, "kg"
        elif isinstance(inv, Hop):
            qty, unit = inv.stock_g, "g"
        elif isinstance(inv, Yeast):
            qty, unit = inv.stock_units, "Pkg"
        else:
            qty, unit = inv.stock_amount, inv.unit

        sup_name = inv.supplier.name if inv.supplier else ""
        for copy_idx in range(1, sel.copies + 1):
            label_items.append(
                IngredientLabelItemRead(
                    label_id=f"{sel.ingredient_type}-{inv.id}-{copy_idx}",
                    ingredient_type=sel.ingredient_type,
                    ingredient_id=inv.id,
                    title=inv.name,
                    subtitle=subtitle,
                    category=category,
                    attributes=attrs,
                    lot_number=inv.lot_number,
                    best_before_date=inv.best_before_date,
                    received_date=inv.received_date,
                    storage_location=inv.storage_location,
                    supplier_name=sup_name,
                    supplier_sku=inv.supplier_sku,
                    quantity=qty,
                    unit=unit,
                    qr_path=qr_path,
                    qr_payload=qr_payload,
                )
            )

    return IngredientLabelDocumentRead(
        schema_version="1.0",
        generated_at=datetime.now(UTC),
        source_type="inventory",
        source_reference="inventory-selection",
        items=label_items,
    )
