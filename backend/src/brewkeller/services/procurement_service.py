"""Service layer for ingredient procurement, shopping lists, and goods receipt inspection."""

from __future__ import annotations

import urllib.parse
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.models import (
    Brew,
    GoodsReceipt,
    GoodsReceiptItem,
    Hop,
    Malt,
    MiscIngredient,
    Recipe,
    Supplier,
    Yeast,
)
from brewkeller.schemas.procurement import (
    GoodsReceiptCreate,
    IngredientType,
    ShoppingListItemRead,
    ShoppingListRequest,
    ShoppingListResponse,
    ShoppingListSupplierGroupRead,
)
from brewkeller.services.calculation_service import compute_calculations

LOW_STOCK_THRESHOLDS: dict[IngredientType, float] = {
    "malt": 2.0,
    "hop": 50.0,
    "yeast": 1.0,
    "misc": 10.0,
}


def build_shop_url(product_url: str, search_url_template: str, query: str) -> str:
    """Resolve direct product link or interpolated supplier search URL."""
    cleaned_product = (product_url or "").strip()
    if cleaned_product:
        return cleaned_product
    template = (search_url_template or "").strip()
    if not template:
        return ""
    cleaned_query = (query or "").strip()
    if "{query}" in template:
        return template.replace("{query}", urllib.parse.quote_plus(cleaned_query))
    return template


def _round_amount(ingredient_type: IngredientType, amount: float) -> float:
    if ingredient_type == "malt":
        return round(max(0.0, amount), 2)
    if ingredient_type == "hop":
        return round(max(0.0, amount), 1)
    if ingredient_type == "yeast":
        return round(max(0.0, amount), 1)
    return round(max(0.0, amount), 2)


def _default_replenish_amount(ingredient_type: IngredientType, category: str = "") -> float:
    if ingredient_type == "malt":
        return 5.0 if category.lower().startswith("basis") else 1.0
    if ingredient_type == "hop":
        return 100.0
    if ingredient_type == "yeast":
        return 2.0
    return 100.0


def _estimate_cost(ingredient_type: IngredientType, amount: float, unit_price: float) -> float:
    if amount <= 0 or unit_price <= 0:
        return 0.0
    if ingredient_type == "hop":
        return round((amount / 100.0) * unit_price, 2)
    return round(amount * unit_price, 2)


def _price_unit_label(ingredient_type: IngredientType, unit: str) -> str:
    if ingredient_type == "malt":
        return "kg"
    if ingredient_type == "hop":
        return "100 g"
    if ingredient_type == "yeast":
        return "Pkg"
    return unit or "Stk"


async def build_shopping_list(
    session: AsyncSession, req: ShoppingListRequest
) -> ShoppingListResponse:
    """Compute an aggregated shopping list from inventory alerts, recipes, and planned brews."""
    today = date.today()
    suppliers = (await session.execute(select(Supplier).order_by(Supplier.name.asc()))).scalars().all()
    supplier_by_id: dict[int, Supplier] = {s.id: s for s in suppliers}
    default_supplier: Supplier | None = next((s for s in suppliers if s.is_default), None)

    malts = (await session.execute(select(Malt).order_by(Malt.name.asc()))).scalars().all()
    hops = (await session.execute(select(Hop).order_by(Hop.name.asc()))).scalars().all()
    yeasts = (await session.execute(select(Yeast).order_by(Yeast.name.asc()))).scalars().all()
    miscs = (await session.execute(select(MiscIngredient).order_by(MiscIngredient.name.asc()))).scalars().all()

    malt_by_id = {m.id: m for m in malts}
    hop_by_id = {h.id: h for h in hops}
    yeast_by_id = {y.id: y for y in yeasts}
    misc_by_id = {m.id: m for m in miscs}

    malt_by_name = {m.name.strip().lower(): m for m in malts}
    hop_by_name = {h.name.strip().lower(): h for h in hops}
    yeast_by_name = {y.name.strip().lower(): y for y in yeasts}
    misc_by_name = {m.name.strip().lower(): m for m in miscs}

    # Aggregated entries keyed by (ingredient_type, inventory_id or normalized name)
    entries: dict[tuple[IngredientType, str], dict[str, Any]] = {}

    def ensure_entry(
        itype: IngredientType,
        inv: Malt | Hop | Yeast | MiscIngredient | None,
        fallback_name: str,
        fallback_unit: str,
        fallback_price: float = 0.0,
    ) -> dict[str, Any]:
        key = (itype, f"id:{inv.id}") if inv is not None else (itype, f"name:{fallback_name.strip().lower()}")
        if key not in entries:
            if itype == "malt":
                stock = inv.stock_kg if isinstance(inv, Malt) else 0.0
                unit = "kg"
                price = inv.price_per_kg if isinstance(inv, Malt) else fallback_price
                category = inv.category if isinstance(inv, Malt) else ""
                malt_form = inv.malt_form if isinstance(inv, Malt) else ""
            elif itype == "hop":
                stock = inv.stock_g if isinstance(inv, Hop) else 0.0
                unit = "g"
                price = inv.price_per_100g if isinstance(inv, Hop) else fallback_price
                category = inv.hop_type if isinstance(inv, Hop) else ""
                malt_form = ""
            elif itype == "yeast":
                stock = inv.stock_units if isinstance(inv, Yeast) else 0.0
                unit = "Pkg"
                price = inv.price_per_unit if isinstance(inv, Yeast) else fallback_price
                category = inv.yeast_type if isinstance(inv, Yeast) else ""
                malt_form = ""
            else:
                stock = inv.stock_amount if isinstance(inv, MiscIngredient) else 0.0
                unit = inv.unit if isinstance(inv, MiscIngredient) else (fallback_unit or "g")
                price = inv.price_per_unit if isinstance(inv, MiscIngredient) else fallback_price
                category = inv.category if isinstance(inv, MiscIngredient) else ""
                malt_form = ""

            entries[key] = {
                "ingredient_type": itype,
                "ingredient_id": inv.id if inv is not None else None,
                "name": inv.name if inv is not None else fallback_name,
                "category": category,
                "malt_form": malt_form,
                "unit": unit,
                "required_amount": 0.0,
                "stock_amount": float(stock),
                "unit_price_eur": float(price),
                "supplier_id": inv.supplier_id if inv is not None else None,
                "supplier_sku": inv.supplier_sku if inv is not None else "",
                "product_url": inv.product_url if inv is not None else "",
                "storage_location": inv.storage_location if inv is not None else "",
                "best_before_date": inv.best_before_date if inv is not None else None,
                "reasons": [],
                "source_names": [],
            }
        return entries[key]

    def add_reason(entry: dict[str, Any], reason: str) -> None:
        if reason not in entry["reasons"]:
            entry["reasons"].append(reason)

    def add_source(entry: dict[str, Any], source: str) -> None:
        if source and source not in entry["source_names"]:
            entry["source_names"].append(source)

    # 1. Inventory-based alerts (empty, low, expiring MHD)
    expiring_cutoff = (
        today + timedelta(days=req.include_expiring_days)
        if req.include_expiring_days is not None
        else None
    )

    def scan_inventory(
        itype: IngredientType,
        items: list[Any],
        stock_getter: Any,
        unit_getter: Any,
    ) -> None:
        low_limit = LOW_STOCK_THRESHOLDS[itype]
        for inv in items:
            stock = float(stock_getter(inv))
            reasons: list[str] = []
            if req.include_empty and stock <= 0:
                reasons.append("empty")
            if req.include_low and 0 < stock < low_limit:
                reasons.append("low")
            if expiring_cutoff is not None and inv.best_before_date is not None:
                if inv.best_before_date < today:
                    reasons.append("expired")
                elif inv.best_before_date <= expiring_cutoff:
                    reasons.append("expiring_soon")
            if reasons:
                entry = ensure_entry(itype, inv, inv.name, unit_getter(inv))
                for r in reasons:
                    add_reason(entry, r)

    if req.include_empty or req.include_low or req.include_expiring_days is not None:
        scan_inventory("malt", malts, lambda m: m.stock_kg, lambda _m: "kg")
        scan_inventory("hop", hops, lambda h: h.stock_g, lambda _h: "g")
        scan_inventory("yeast", yeasts, lambda y: y.stock_units, lambda _y: "Pkg")
        scan_inventory("misc", miscs, lambda m: m.stock_amount, lambda m: m.unit)

    # 2. Recipe & Brew requirements
    async def accumulate_entity(entity: Recipe | Brew, label: str) -> None:
        calc = compute_calculations(entity)
        malt_amounts = {item.id: item.amount_kg for item in calc.malts if item.id is not None}
        hop_amounts = {item.id: item.amount_g for item in calc.hops if item.id is not None}
        yeast_amounts = {item.id: item.effective_units for item in calc.yeasts if item.id is not None}
        misc_amounts = {item.id: item.effective_amount for item in calc.miscs if item.id is not None}

        for rm in entity.malts:
            amt = float(malt_amounts.get(rm.id, rm.amount_kg or 0.0))
            if amt <= 0:
                continue
            inv = (
                malt_by_id.get(rm.malt_id)
                if rm.malt_id
                else malt_by_name.get(rm.name.strip().lower())
            )
            entry = ensure_entry("malt", inv, rm.name, "kg", rm.price_per_kg)
            entry["required_amount"] += amt
            add_reason(entry, "recipe_need")
            add_source(entry, label)

        for rh in entity.hops:
            amt = float(hop_amounts.get(rh.id, rh.amount_g or 0.0))
            if amt <= 0:
                continue
            inv = (
                hop_by_id.get(rh.hop_id)
                if rh.hop_id
                else hop_by_name.get(rh.name.strip().lower())
            )
            entry = ensure_entry("hop", inv, rh.name, "g", rh.price_per_100g)
            entry["required_amount"] += amt
            add_reason(entry, "recipe_need")
            add_source(entry, label)

        for ry in entity.yeasts:
            amt = float(yeast_amounts.get(ry.id, ry.units or 0.0))
            if amt <= 0:
                continue
            inv = (
                yeast_by_id.get(ry.yeast_id)
                if ry.yeast_id
                else yeast_by_name.get(ry.name.strip().lower())
            )
            entry = ensure_entry("yeast", inv, ry.name, "Pkg", ry.price_per_unit)
            entry["required_amount"] += amt
            add_reason(entry, "recipe_need")
            add_source(entry, label)

        for rmi in entity.miscs:
            amt = float(misc_amounts.get(rmi.id, rmi.amount or 0.0))
            if amt <= 0:
                continue
            inv = (
                misc_by_id.get(rmi.misc_id)
                if rmi.misc_id
                else misc_by_name.get(rmi.name.strip().lower())
            )
            entry = ensure_entry("misc", inv, rmi.name, rmi.unit, rmi.price_per_unit)
            entry["required_amount"] += amt
            add_reason(entry, "recipe_need")
            add_source(entry, label)

    if req.recipe_ids:
        unique_recipe_ids = list(dict.fromkeys(req.recipe_ids))
        res_recipes = await session.execute(select(Recipe).where(Recipe.id.in_(unique_recipe_ids)))
        for recipe in res_recipes.scalars().all():
            await accumulate_entity(recipe, recipe.name)

    if req.brew_ids:
        unique_brew_ids = list(dict.fromkeys(req.brew_ids))
        res_brews = await session.execute(select(Brew).where(Brew.id.in_(unique_brew_ids)))
        for brew in res_brews.scalars().all():
            await accumulate_entity(brew, f"#{brew.brew_number} {brew.name}")

    # 3. Build items and group by supplier
    grouped: dict[int | None, dict[str, Any]] = {}
    total_items = 0
    grand_total = 0.0

    for entry in entries.values():
        itype: IngredientType = entry["ingredient_type"]
        req_amt = _round_amount(itype, float(entry["required_amount"]))
        stock_amt = _round_amount(itype, float(entry["stock_amount"]))
        missing_amt = _round_amount(itype, max(0.0, req_amt - stock_amt))

        has_stock_alert = any(
            r in ("empty", "low", "expired", "expiring_soon") for r in entry["reasons"]
        )
        if req.only_missing and not has_stock_alert and missing_amt <= 0:
            continue

        if missing_amt > 0:
            recommended = missing_amt
        elif has_stock_alert:
            low_limit = LOW_STOCK_THRESHOLDS[itype]
            recommended = _round_amount(
                itype,
                max(
                    _default_replenish_amount(itype, entry["category"]) - stock_amt,
                    low_limit if stock_amt <= 0 else 1.0,
                ),
            )
        else:
            recommended = req_amt

        assigned_sup = supplier_by_id.get(entry["supplier_id"]) if entry["supplier_id"] else None
        effective_sup = assigned_sup or default_supplier
        is_fallback = assigned_sup is None and default_supplier is not None

        sup_id = effective_sup.id if effective_sup is not None else None
        sup_name = effective_sup.name if effective_sup is not None else ""
        sup_search = effective_sup.search_url_template if effective_sup is not None else ""

        search_query = entry["supplier_sku"] or entry["name"]
        shop_url = build_shop_url(entry["product_url"], sup_search, search_query)
        est_cost = _estimate_cost(itype, recommended, float(entry["unit_price_eur"]))

        item_dto = ShoppingListItemRead(
            ingredient_type=itype,
            ingredient_id=entry["ingredient_id"],
            name=entry["name"],
            category=entry["category"],
            malt_form=entry["malt_form"],
            unit=entry["unit"],
            required_amount=req_amt,
            stock_amount=stock_amt,
            missing_amount=missing_amt,
            recommended_order_amount=recommended,
            estimated_cost_eur=est_cost,
            unit_price_eur=float(entry["unit_price_eur"]),
            price_unit_label=_price_unit_label(itype, entry["unit"]),
            supplier_id=sup_id,
            supplier_name=sup_name,
            supplier_sku=entry["supplier_sku"],
            product_url=entry["product_url"],
            shop_url=shop_url,
            storage_location=entry["storage_location"],
            best_before_date=entry["best_before_date"],
            reasons=entry["reasons"],
            source_names=entry["source_names"],
        )

        if sup_id not in grouped:
            grouped[sup_id] = {
                "supplier_id": sup_id,
                "supplier_name": sup_name,
                "website_url": effective_sup.website_url if effective_sup else "",
                "search_url_template": sup_search,
                "is_default_fallback": is_fallback,
                "estimated_total_eur": 0.0,
                "items": [],
            }
        elif is_fallback:
            grouped[sup_id]["is_default_fallback"] = True

        grouped[sup_id]["items"].append(item_dto)
        grouped[sup_id]["estimated_total_eur"] = round(
            grouped[sup_id]["estimated_total_eur"] + est_cost, 2
        )
        total_items += 1
        grand_total = round(grand_total + est_cost, 2)

    type_order = {"malt": 0, "hop": 1, "yeast": 2, "misc": 3}
    groups_list: list[ShoppingListSupplierGroupRead] = []
    for g in sorted(
        grouped.values(),
        key=lambda x: (x["supplier_id"] is None, (x["supplier_name"] or "").lower()),
    ):
        g["items"].sort(key=lambda i: (type_order[i.ingredient_type], i.name.lower()))
        groups_list.append(ShoppingListSupplierGroupRead(**g))

    return ShoppingListResponse(
        generated_at=datetime.now(UTC),
        total_items=total_items,
        estimated_total_eur=grand_total,
        default_supplier_id=default_supplier.id if default_supplier else None,
        default_supplier_name=default_supplier.name if default_supplier else "",
        groups=groups_list,
    )


async def _load_ingredient(
    session: AsyncSession, ingredient_type: IngredientType, ingredient_id: int
) -> Malt | Hop | Yeast | MiscIngredient | None:
    if ingredient_type == "malt":
        return await session.get(Malt, ingredient_id)
    if ingredient_type == "hop":
        return await session.get(Hop, ingredient_id)
    if ingredient_type == "yeast":
        return await session.get(Yeast, ingredient_id)
    return await session.get(MiscIngredient, ingredient_id)


async def create_goods_receipt(
    session: AsyncSession, data: GoodsReceiptCreate
) -> GoodsReceipt:
    """Persist an inspected goods receipt and optionally update inventory stock and master data."""
    received_dt = data.received_date or date.today()
    supplier: Supplier | None = None
    if data.supplier_id is not None:
        supplier = await session.get(Supplier, data.supplier_id)

    supplier_name = (
        supplier.name
        if supplier is not None
        else (data.supplier_name_snapshot or "").strip()
    )

    receipt = GoodsReceipt(
        supplier_id=supplier.id if supplier is not None else None,
        supplier_name_snapshot=supplier_name,
        reference_number=data.reference_number.strip(),
        received_date=received_dt,
        packaging_ok=data.packaging_ok,
        temperature_ok=data.temperature_ok,
        condition_status=data.condition_status,
        notes=data.notes.strip(),
    )
    session.add(receipt)
    await session.flush()

    for item_in in data.items:
        inv: Malt | Hop | Yeast | MiscIngredient | None = None
        if item_in.ingredient_id is not None:
            inv = await _load_ingredient(session, item_in.ingredient_type, item_in.ingredient_id)

        applied = False
        if inv is not None and data.apply_to_inventory:
            applied = True
            if isinstance(inv, Malt):
                inv.stock_kg = round(max(0.0, inv.stock_kg + item_in.received_amount), 3)
                if data.update_master_data:
                    if item_in.unit_price_eur is not None:
                        inv.price_per_kg = round(item_in.unit_price_eur, 3)
                    if item_in.malt_form.strip():
                        inv.malt_form = item_in.malt_form.strip()
            elif isinstance(inv, Hop):
                inv.stock_g = round(max(0.0, inv.stock_g + item_in.received_amount), 1)
                if data.update_master_data:
                    if item_in.unit_price_eur is not None:
                        inv.price_per_100g = round(item_in.unit_price_eur, 3)
                    if item_in.measured_alpha_acid_pct is not None:
                        inv.alpha_acid_pct = round(item_in.measured_alpha_acid_pct, 2)
                    if item_in.harvest_year is not None:
                        inv.harvest_year = item_in.harvest_year
            elif isinstance(inv, Yeast):
                inv.stock_units = round(max(0.0, inv.stock_units + item_in.received_amount), 2)
                if data.update_master_data and item_in.unit_price_eur is not None:
                    inv.price_per_unit = round(item_in.unit_price_eur, 3)
            elif isinstance(inv, MiscIngredient):
                inv.stock_amount = round(max(0.0, inv.stock_amount + item_in.received_amount), 2)
                if data.update_master_data and item_in.unit_price_eur is not None:
                    inv.price_per_unit = round(item_in.unit_price_eur, 4)

            if data.update_master_data:
                inv.received_date = received_dt
                if item_in.lot_number.strip():
                    inv.lot_number = item_in.lot_number.strip()
                if item_in.best_before_date is not None:
                    inv.best_before_date = item_in.best_before_date
                if item_in.storage_location.strip():
                    inv.storage_location = item_in.storage_location.strip()
                if item_in.supplier_sku.strip():
                    inv.supplier_sku = item_in.supplier_sku.strip()
                if supplier is not None and inv.supplier_id is None:
                    inv.supplier_id = supplier.id

        line = GoodsReceiptItem(
            receipt_id=receipt.id,
            ingredient_type=item_in.ingredient_type,
            ingredient_id=inv.id if inv is not None else item_in.ingredient_id,
            ingredient_name_snapshot=(
                inv.name if inv is not None else item_in.ingredient_name_snapshot.strip()
            ),
            supplier_sku=item_in.supplier_sku.strip() or (inv.supplier_sku if inv else ""),
            ordered_amount=item_in.ordered_amount,
            received_amount=item_in.received_amount,
            unit=item_in.unit.strip() or ("kg" if item_in.ingredient_type == "malt" else "g"),
            unit_price_eur=item_in.unit_price_eur,
            lot_number=item_in.lot_number.strip(),
            best_before_date=item_in.best_before_date,
            storage_location=item_in.storage_location.strip(),
            harvest_year=item_in.harvest_year,
            measured_alpha_acid_pct=item_in.measured_alpha_acid_pct,
            malt_form=item_in.malt_form.strip(),
            inspection_ok=item_in.inspection_ok,
            inspection_notes=item_in.inspection_notes.strip(),
            applied_to_inventory=applied,
        )
        session.add(line)

    await session.flush()
    reloaded = (
        await session.execute(
            select(GoodsReceipt)
            .where(GoodsReceipt.id == receipt.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    return reloaded
