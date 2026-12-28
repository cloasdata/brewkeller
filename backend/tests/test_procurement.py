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

    # Outbound product lookup is restricted to Master Brewer
    blocked_lookup = await auth_client.post(
        "/api/procurement/product-lookup",
        headers=viewer_headers,
        json={"url": "https://www.braupartner.de/pilsner-malz-geschrotet"},
    )
    assert blocked_lookup.status_code == 403

    # Label plugin listing and read-only export are allowed for Braugeselle
    plugins = await auth_client.get("/api/procurement/label-plugins", headers=viewer_headers)
    assert plugins.status_code == 200
    assert len(plugins.json()) >= 5

    exported = await auth_client.post(
        "/api/procurement/labels/export",
        headers=viewer_headers,
        json={"plugin_id": "json-v1", "items": [], "lang": "de"},
    )
    assert exported.status_code == 200


@pytest.mark.parametrize(
    "blocked_url",
    [
        "http://127.0.0.1/admin",
        "http://localhost/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://192.168.1.10/router",
        "http://printer.local/status",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://user:pass@www.braupartner.de/pilsner-malz",
        "https://www.braupartner.de:8443/pilsner-malz",
    ],
)
def test_product_lookup_ssrf_guard_blocks_unsafe_urls(blocked_url: str) -> None:
    from brewkeller.services.product_lookup import ProductLookupError, validate_public_product_url

    with pytest.raises(ProductLookupError):
        validate_public_product_url(blocked_url, resolve_dns=False)


def test_braupartner_html_parser_extracts_malt_hop_and_yeast_specs() -> None:
    from brewkeller.services.product_lookup import parse_product_html

    malt_html = """
    <html><head>
    <script type="application/ld+json">
    {
      "@context": "https://schema.org/",
      "@type": "Product",
      "name": "Weyermann Abbey Malt 100g-Pack geschrotet",
      "sku": "10-201A-KLG",
      "brand": {"@type": "Brand", "name": "Weyermann"},
      "description": "Farbstärke Würzefarbe: 40-50 EBC. Zugabe zur Schüttung: Bis zu 50 %.",
      "offers": {"@type": "Offer", "price": "2.70", "priceCurrency": "EUR"}
    }
    </script></head><body></body></html>
    """
    malt = parse_product_html(
        "https://www.braupartner.de/abbey-malt-r-malz-100g-pack-geschrotet", malt_html
    )
    assert malt.adapter_id == "braupartner_jsonld"
    assert malt.supplier_sku == "10-201A-KLG"
    assert malt.price_eur == pytest.approx(2.70)
    assert malt.suggested_ingredient_type == "malt"
    assert malt.attributes["color_ebc_min"] == pytest.approx(40.0)
    assert malt.attributes["color_ebc_max"] == pytest.approx(50.0)
    assert malt.attributes["color_ebc"] == pytest.approx(45.0)
    assert malt.attributes["max_share_pct"] == pytest.approx(50.0)
    assert malt.attributes["malt_form"] == "geschrotet"

    hop_html = """
    <html><head>
    <script type="application/ld+json">
    {
      "@type": "Product",
      "name": "Amarillo Hopfenpellets Typ 90",
      "sku": "30-503A",
      "description": "Alphasäure: ca. 8,5 %, Erntejahr: 2025, Aromahopfen Pellets",
      "offers": {"@type": "AggregateOffer", "lowPrice": "6.30", "highPrice": "6.90", "priceCurrency": "EUR"}
    }
    </script></head><body></body></html>
    """
    hop = parse_product_html("https://www.braupartner.de/amarillo-hopfenpellets", hop_html)
    assert hop.suggested_ingredient_type == "hop"
    assert hop.price_eur == pytest.approx(6.30)
    assert hop.attributes["alpha_acid_pct"] == pytest.approx(8.5)
    assert hop.attributes["harvest_year"] == 2025
    assert hop.attributes["hop_type"] == "Aroma"
    assert hop.attributes["hop_form"] == "Pellets"

    yeast_html = """
    <html><head>
    <script type="application/ld+json">
    {
      "@type": "Product",
      "name": "Fermentis SafAle US-05 Trockenhefe",
      "sku": "237-US-05-115",
      "description": "Hefe-Art: obergärig, Temperaturbereich: 18-26°C, Vergärungsgrad: 78-82%, Bruchbildung: mittel",
      "offers": {"@type": "Offer", "price": "3.95", "priceCurrency": "EUR"}
    }
    </script></head><body></body></html>
    """
    yeast = parse_product_html(
        "https://www.braupartner.de/fermentis-safale-us-05-trockenhefe-og", yeast_html
    )
    assert yeast.suggested_ingredient_type == "yeast"
    assert yeast.attributes["yeast_type"] == "Obergärig"
    assert yeast.attributes["yeast_form"] == "Trocken"
    assert yeast.attributes["temp_min_c"] == pytest.approx(18.0)
    assert yeast.attributes["temp_max_c"] == pytest.approx(26.0)
    assert yeast.attributes["attenuation_min_pct"] == pytest.approx(78.0)
    assert yeast.attributes["attenuation_max_pct"] == pytest.approx(82.0)
    assert yeast.attributes["flocculation"] == "Mittel"


@pytest.mark.asyncio
async def test_product_lookup_api_matches_supplier_and_blocks_ssrf(
    client: AsyncTestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from brewkeller.services import product_lookup as lookup_mod

    # SSRF target must be rejected with HTTP 400
    ssrf = await client.post(
        "/api/procurement/product-lookup",
        json={"url": "http://169.254.169.254/latest/meta-data/"},
    )
    assert ssrf.status_code == 400

    sample_html = """
    <html><head>
    <script type="application/ld+json">
    {
      "@type": "Product",
      "name": "Pilsner Malz geschrotet",
      "sku": "10-301A-GS",
      "description": "Farbstärke: 2,5-4,5 EBC, geschrotet",
      "offers": {"@type": "Offer", "price": "2.70", "priceCurrency": "EUR"}
    }
    </script></head><body></body></html>
    """
    monkeypatch.setattr(
        lookup_mod,
        "_fetch_product_html_sync",
        lambda url: (url, sample_html),
    )

    res = await client.post(
        "/api/procurement/product-lookup",
        json={"url": "https://www.braupartner.de/pilsner-malz-geschrotet"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["adapter_id"] == "braupartner_jsonld"
    assert body["matched_supplier_name"] == "Braupartner"
    assert body["matched_supplier_id"] is not None
    assert body["supplier_sku"] == "10-301A-GS"
    assert body["price_eur"] == pytest.approx(2.70)
    assert body["color_ebc_min"] == pytest.approx(2.5)
    assert body["color_ebc_max"] == pytest.approx(4.5)


@pytest.mark.asyncio
async def test_label_printer_plugins_and_custom_plugin_registration(
    client: AsyncTestClient,
) -> None:
    from brewkeller.schemas.procurement import LabelPluginMetadataRead
    from brewkeller.services.label_plugins import LabelExportResult, register_label_plugin

    hop_res = await client.post(
        "/api/ingredients/hops",
        json={
            "name": "Citra Plugin Test",
            "alpha_acid_pct": 12.2,
            "harvest_year": 2025,
            "stock_g": 150.0,
            "lot_number": "LOT-CITRA-25",
            "storage_location": "Gefrierfach 2",
            "supplier_sku": "30-CIT-100",
        },
    )
    assert hop_res.status_code == 201
    hop_id = hop_res.json()["id"]

    plugins_res = await client.get("/api/procurement/label-plugins")
    assert plugins_res.status_code == 200
    plugin_ids = {p["plugin_id"] for p in plugins_res.json()}
    assert {"html-a4-sheet", "html-thermal-62", "zpl-thermal", "csv-mailmerge", "json-v1"} <= plugin_ids

    selection = [{"ingredient_type": "hop", "ingredient_id": hop_id, "copies": 1}]

    # 1. Zebra ZPL II export
    zpl_res = await client.post(
        "/api/procurement/labels/export",
        json={
            "plugin_id": "zpl-thermal",
            "items": selection,
            "base_url": "https://keller.example.de",
            "lang": "de",
            "options": {"dpi": "300", "size": "62x40"},
        },
    )
    assert zpl_res.status_code == 200
    assert ".zpl" in zpl_res.headers.get("content-disposition", "")
    zpl_text = zpl_res.text
    assert "^XA" in zpl_text and "^CI28" in zpl_text and "^BQN" in zpl_text and "^XZ" in zpl_text
    assert "Citra Plugin Test" in zpl_text
    assert "LOT-CITRA-25" in zpl_text

    # 2. A4 HTML Sheet (3x7)
    a4_res = await client.post(
        "/api/procurement/labels/export",
        json={
            "plugin_id": "html-a4-sheet",
            "items": selection,
            "lang": "en",
            "options": {"grid": "3x7", "show_cut_lines": "no"},
        },
    )
    assert a4_res.status_code == 200
    assert "repeat(3, 1fr)" in a4_res.text
    assert "Citra Plugin Test" in a4_res.text

    # 3. 62mm Thermal Roll HTML
    thermal_res = await client.post(
        "/api/procurement/labels/export",
        json={"plugin_id": "html-thermal-62", "items": selection, "lang": "de"},
    )
    assert thermal_res.status_code == 200
    assert "size: 62mm" in thermal_res.text

    # 4. CSV Mail-Merge (with UTF-8 BOM)
    csv_res = await client.post(
        "/api/procurement/labels/export",
        json={"plugin_id": "csv-mailmerge", "items": selection, "options": {"delimiter": ";"}},
    )
    assert csv_res.status_code == 200
    assert csv_res.content.startswith(b"\xef\xbb\xbf")
    assert "LOT-CITRA-25" in csv_res.text and "30-CIT-100" in csv_res.text

    # 5. Unknown plugin -> 404
    unknown = await client.post(
        "/api/procurement/labels/export",
        json={"plugin_id": "does-not-exist", "items": selection},
    )
    assert unknown.status_code == 404

    # 6. Custom runtime plugin extensibility
    class DummyCustomPlugin:
        metadata = LabelPluginMetadataRead(
            plugin_id="custom-test-txt",
            name_de="Custom Test",
            name_en="Custom Test",
            description_de="Test",
            description_en="Test",
            category="data",
            mime_type="text/plain; charset=utf-8",
            file_extension="txt",
        )

        def render(self, document, *, lang="de", options=None):  # type: ignore[no-untyped-def]
            lines = [f"{i.title}|{i.lot_number}" for i in document.items]
            return LabelExportResult(
                filename="custom.txt",
                mime_type=self.metadata.mime_type,
                content="\n".join(lines).encode("utf-8"),
            )

    register_label_plugin(DummyCustomPlugin())
    custom_res = await client.post(
        "/api/procurement/labels/export",
        json={"plugin_id": "custom-test-txt", "items": selection},
    )
    assert custom_res.status_code == 200
    assert custom_res.text == "Citra Plugin Test|LOT-CITRA-25"

