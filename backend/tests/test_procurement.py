"""Tests for procurement, shopping lists, goods receipt inspection, and abstract labels."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from litestar.testing import AsyncTestClient


@pytest.mark.asyncio
async def test_default_supplier_seeding_and_uniqueness(client: AsyncTestClient) -> None:
    res = await client.get("/api/suppliers")
    assert res.status_code == 200
    suppliers = res.json()
    braupartner = next((s for s in suppliers if s["name"] == "Braupartner"), None)
    assert braupartner is not None
    assert braupartner["is_default"] is True
    assert "{query}" in braupartner["search_url_template"]

    # Creating a new default supplier clears the previous default flag
    created = await client.post(
        "/api/suppliers",
        json={
            "name": "Test Braushop",
            "website_url": "https://shop.example.de",
            "search_url_template": "https://shop.example.de/search?q={query}",
            "is_default": True,
        },
    )
    assert created.status_code == 201
    new_sup = created.json()
    assert new_sup["is_default"] is True

    after = (await client.get("/api/suppliers")).json()
    defaults = [s["name"] for s in after if s["is_default"]]
    assert defaults == ["Test Braushop"]


@pytest.mark.asyncio
async def test_url_validation_rejects_javascript_scheme(client: AsyncTestClient) -> None:
    bad_sup = await client.post(
        "/api/suppliers",
        json={
            "name": "Bad Scheme Shop",
            "search_url_template": "javascript:alert(1)",
        },
    )
    assert bad_sup.status_code == 400

    bad_malt = await client.post(
        "/api/ingredients/malts",
        json={
            "name": "Bad URL Malt",
            "product_url": "javascript:alert(1)",
        },
    )
    assert bad_malt.status_code == 400


@pytest.mark.asyncio
async def test_shopping_list_aggregates_inventory_alerts_and_recipes(client: AsyncTestClient) -> None:
    soon_date = (date.today() + timedelta(days=10)).isoformat()

    # Create a low-stock malt with no supplier (should fall back to default Braupartner)
    malt_res = await client.post(
        "/api/ingredients/malts",
        json={
            "name": "Abbey Test Malt",
            "category": "Spezialmalz",
            "malt_form": "geschrotet",
            "stock_kg": 0.5,
            "price_per_kg": 3.4,
            "supplier_sku": "10-201A-KLG",
            "best_before_date": soon_date,
        },
    )
    assert malt_res.status_code == 201
    malt = malt_res.json()

    # Create a hop with a direct product URL
    hop_res = await client.post(
        "/api/ingredients/hops",
        json={
            "name": "Amarillo Test Hop",
            "alpha_acid_pct": 8.5,
            "stock_g": 0.0,
            "price_per_100g": 6.5,
            "product_url": "https://www.braupartner.de/amarillo-hopfenpellets",
        },
    )
    assert hop_res.status_code == 201

    # Fetch first seeded recipe to test recipe shortfall calculation
    recipes = (await client.get("/api/recipes")).json()
    assert len(recipes) >= 1
    recipe_id = recipes[0]["id"]

    shop_res = await client.post(
        "/api/procurement/shopping-list",
        json={
            "include_empty": True,
            "include_low": True,
            "include_expiring_days": 30,
            "recipe_ids": [recipe_id],
            "brew_ids": [],
            "only_missing": True,
        },
    )
    assert shop_res.status_code == 200
    body = shop_res.json()
    assert body["default_supplier_name"] == "Braupartner"
    assert body["total_items"] >= 2

    all_items = [item for group in body["groups"] for item in group["items"]]
    abbey = next((i for i in all_items if i["ingredient_id"] == malt["id"]), None)
    assert abbey is not None
    assert "low" in abbey["reasons"]
    assert "expiring_soon" in abbey["reasons"]
    assert abbey["supplier_name"] == "Braupartner"
    assert "10-201A-KLG" in abbey["shop_url"]
    assert abbey["malt_form"] == "geschrotet"

    amarillo = next((i for i in all_items if i["name"] == "Amarillo Test Hop"), None)
    assert amarillo is not None
    assert "empty" in amarillo["reasons"]
    assert amarillo["shop_url"] == "https://www.braupartner.de/amarillo-hopfenpellets"


@pytest.mark.asyncio
async def test_goods_receipt_updates_inventory_and_generates_abstract_labels(
    client: AsyncTestClient,
) -> None:
    suppliers = (await client.get("/api/suppliers")).json()
    braupartner = next(s for s in suppliers if s["name"] == "Braupartner")

    hop_res = await client.post(
        "/api/ingredients/hops",
        json={
            "name": "Hallertau Blanc Receipt Test",
            "alpha_acid_pct": 9.0,
            "harvest_year": 2024,
            "stock_g": 40.0,
            "price_per_100g": 5.0,
        },
    )
    assert hop_res.status_code == 201
    hop = hop_res.json()

    malt_res = await client.post(
        "/api/ingredients/malts",
        json={
            "name": "Pilsner Receipt Test",
            "malt_form": "ungeschrotet",
            "stock_kg": 2.0,
            "price_per_kg": 2.5,
        },
    )
    assert malt_res.status_code == 201
    malt = malt_res.json()

    receipt_res = await client.post(
        "/api/procurement/receipts",
        json={
            "supplier_id": braupartner["id"],
            "reference_number": "BP-2026-999",
            "received_date": "2026-12-27",
            "packaging_ok": True,
            "temperature_ok": True,
            "condition_status": "ok",
            "notes": "Vakuum einwandfrei",
            "apply_to_inventory": True,
            "update_master_data": True,
            "items": [
                {
                    "ingredient_type": "hop",
                    "ingredient_id": hop["id"],
                    "ingredient_name_snapshot": hop["name"],
                    "supplier_sku": "30-999A",
                    "ordered_amount": 200.0,
                    "received_amount": 200.0,
                    "unit": "g",
                    "unit_price_eur": 6.4,
                    "lot_number": "LOT-HB-2025",
                    "best_before_date": "2027-10-31",
                    "storage_location": "Gefrierfach 1",
                    "harvest_year": 2025,
                    "measured_alpha_acid_pct": 10.4,
                    "inspection_ok": True,
                    "inspection_notes": "Frisches Aroma",
                },
                {
                    "ingredient_type": "malt",
                    "ingredient_id": malt["id"],
                    "ingredient_name_snapshot": malt["name"],
                    "supplier_sku": "10-301A-GS",
                    "ordered_amount": 5.0,
                    "received_amount": 5.0,
                    "unit": "kg",
                    "unit_price_eur": 2.7,
                    "lot_number": "LOT-PM-42",
                    "best_before_date": "2027-06-30",
                    "storage_location": "Malztonne A",
                    "malt_form": "geschrotet",
                    "inspection_ok": True,
                    "inspection_notes": "",
                },
            ],
        },
    )
    assert receipt_res.status_code == 201
    receipt = receipt_res.json()
    assert receipt["supplier_name_snapshot"] == "Braupartner"
    assert len(receipt["items"]) == 2

    # Verify inventory stock and master data were updated
    hops_after = (await client.get("/api/ingredients/hops")).json()
    updated_hop = next(h for h in hops_after if h["id"] == hop["id"])
    assert updated_hop["stock_g"] == pytest.approx(240.0)
    assert updated_hop["alpha_acid_pct"] == pytest.approx(10.4)
    assert updated_hop["harvest_year"] == 2025
    assert updated_hop["lot_number"] == "LOT-HB-2025"
    assert updated_hop["best_before_date"] == "2027-10-31"
    assert updated_hop["storage_location"] == "Gefrierfach 1"
    assert updated_hop["price_per_100g"] == pytest.approx(6.4)
    assert updated_hop["supplier_id"] == braupartner["id"]

    malts_after = (await client.get("/api/ingredients/malts")).json()
    updated_malt = next(m for m in malts_after if m["id"] == malt["id"])
    assert updated_malt["stock_kg"] == pytest.approx(7.0)
    assert updated_malt["malt_form"] == "geschrotet"
    assert updated_malt["storage_location"] == "Malztonne A"

    # Generate abstract plugin-ready labels from goods receipt
    label_res = await client.post(
        "/api/procurement/labels",
        json={"receipt_id": receipt["id"], "base_url": "https://keller.example.de"},
    )
    assert label_res.status_code == 200
    doc = label_res.json()
    assert doc["schema_version"] == "1.0"
    assert doc["source_type"] == "goods_receipt"
    assert doc["source_reference"] == "BP-2026-999"
    assert len(doc["items"]) == 2
    hop_label = next(i for i in doc["items"] if i["ingredient_type"] == "hop")
    assert hop_label["lot_number"] == "LOT-HB-2025"
    assert hop_label["storage_location"] == "Gefrierfach 1"
    assert hop_label["qr_payload"] == f"https://keller.example.de/rohstoffe?tab=hops&item={hop['id']}"
    attr_keys = {a["key"]: a["value"] for a in hop_label["attributes"]}
    assert attr_keys["alpha_acid_pct"] == "10.4 %"
    assert attr_keys["harvest_year"] == "2025"

    # Generate abstract labels from manual inventory selection with copies
    manual_labels = await client.post(
        "/api/procurement/labels",
        json={"items": [{"ingredient_type": "malt", "ingredient_id": malt["id"], "copies": 2}]},
    )
    assert manual_labels.status_code == 200
    manual_doc = manual_labels.json()
    assert manual_doc["source_type"] == "inventory"
    assert len(manual_doc["items"]) == 2

    # List & delete receipt
    listed = (await client.get("/api/procurement/receipts")).json()
    assert any(r["id"] == receipt["id"] for r in listed)
    deleted = await client.delete(f"/api/procurement/receipts/{receipt['id']}")
    assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_procurement_permissions_for_braugeselle(auth_client: AsyncTestClient) -> None:
    setup = await auth_client.post(
        "/api/auth/setup",
        json={"username": "master", "display_name": "Master", "password": "strongpassword123"},
    )
    assert setup.status_code == 201
    master_headers = {"Authorization": f"Bearer {setup.json()['access_token']}"}

    create_user = await auth_client.post(
        "/api/auth/users",
        headers=master_headers,
        json={
            "username": "assistant",
            "display_name": "Assistant",
            "password": "strongpassword123",
            "role": "braugeselle",
        },
    )
    assert create_user.status_code == 201

    login = await auth_client.post(
        "/api/auth/login",
        json={"username": "assistant", "password": "strongpassword123"},
    )
    assert login.status_code == 200
    viewer_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Read-only shopping list and label preview are allowed
    shop = await auth_client.post(
        "/api/procurement/shopping-list",
        headers=viewer_headers,
        json={"include_empty": True},
    )
    assert shop.status_code == 200

    labels = await auth_client.post(
        "/api/procurement/labels",
        headers=viewer_headers,
        json={"items": []},
    )
    assert labels.status_code == 200

    # Mutating goods receipt creation is blocked for Braugeselle
    blocked = await auth_client.post(
        "/api/procurement/receipts",
        headers=viewer_headers,
        json={
            "items": [
                {
                    "ingredient_type": "malt",
                    "ingredient_name_snapshot": "Unauthorized Malt",
                    "received_amount": 1.0,
                    "unit": "kg",
                }
            ]
        },
    )
    assert blocked.status_code == 403
