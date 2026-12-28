"""Tests for BeerXML 1.0 and MaischeMalzundMehr (MMuM) JSON recipe import/export."""

from __future__ import annotations

import json

import pytest
from litestar.testing import AsyncTestClient


@pytest.mark.asyncio
async def test_beerxml_export_and_import_roundtrip(client: AsyncTestClient) -> None:
    recipes = (await client.get("/api/recipes")).json()
    assert len(recipes) >= 1
    orig_id = recipes[0]["id"]
    orig = (await client.get(f"/api/recipes/{orig_id}")).json()

    export_res = await client.get(f"/api/recipes/{orig_id}/export?format=beerxml")
    assert export_res.status_code == 200
    assert "xml" in export_res.headers.get("content-type", "")
    assert ".xml" in export_res.headers.get("content-disposition", "")
    xml_body = export_res.text
    assert "<RECIPES>" in xml_body
    assert "<RECIPE>" in xml_body
    assert "<FERMENTABLES>" in xml_body
    assert "<HOPS>" in xml_body
    assert "<YEASTS>" in xml_body
    assert "<MASH>" in xml_body

    import_res = await client.post(
        "/api/recipes/import-file",
        json={"content": xml_body, "format": "auto", "filename": "export.xml"},
    )
    assert import_res.status_code == 201
    imported = import_res.json()
    assert imported["id"] != orig_id
    assert imported["name"] == orig["name"]
    assert imported["target_volume_l"] == pytest.approx(orig["target_volume_l"], abs=0.2)
    assert imported["boil_time_min"] == orig["boil_time_min"]
    assert len(imported["malts"]) == len(orig["malts"])
    assert len(imported["hops"]) == len(orig["hops"])
    assert len(imported["yeasts"]) == len(orig["yeasts"])
    assert len(imported["mash_steps"]) >= 1
    # Existing inventory items should be auto-linked by name
    assert any(m["malt_id"] is not None for m in imported["malts"])


@pytest.mark.asyncio
async def test_mmum_export_and_import_roundtrip_and_variants(client: AsyncTestClient) -> None:
    recipes = (await client.get("/api/recipes")).json()
    orig_id = recipes[0]["id"]
    orig = (await client.get(f"/api/recipes/{orig_id}")).json()

    export_res = await client.get(f"/api/recipes/{orig_id}/export?format=mmum")
    assert export_res.status_code == 200
    assert ".mmum.json" in export_res.headers.get("content-disposition", "")
    mmum_data = export_res.json()
    assert mmum_data["Name"] == orig["name"]
    assert "Ausschlagswuerze" in mmum_data
    assert "Malz1" in mmum_data

    # Import via /import-file (auto-detect MMuM)
    import_file_res = await client.post(
        "/api/recipes/import-file",
        json={"content": json.dumps(mmum_data), "format": "auto", "filename": "test.mmum.json"},
    )
    assert import_file_res.status_code == 201
    imported = import_file_res.json()
    assert imported["name"] == orig["name"]
    assert len(imported["malts"]) == len(orig["malts"])
    assert len(imported["hops"]) == len(orig["hops"])

    # Classic flat MMuM recipe with VWH, Whirlpool, Stopfhopfen, German decimal strings & WeitereZutat
    classic_mmum = {
        "Rezeptquelle": "www.maischemalzundmehr.de",
        "Name": "MMuM Klassik Pale Ale",
        "Sorte": "Pale Ale",
        "Autor": "Testbrauer",
        "Kurzbeschreibung": "Fruchtiges Pale Ale",
        "Anmerkung_Autor": "Kalt vergären",
        "Ausschlagswuerze": "22,5",
        "Sudhausausbeute": "66",
        "Stammwuerze": "13,2",
        "Bittere": "35",
        "Karbonisierung": "5,2",
        "Kochzeit_Wuerze": "70",
        "Infusion_Hauptguss": "16",
        "Infusion_Einmaischtemperatur": "58",
        "Infusion_Rasttemperatur1": "63",
        "Infusion_Rastzeit1": "35",
        "Infusion_Rasttemperatur2": "72",
        "Infusion_Rastzeit2": "25",
        "Abmaischtemperatur": "78",
        "Malz1": "Pilsner Malz",
        "Malz1_Menge": "4,2",
        "Malz1_Einheit": "kg",
        "Malz2": "Carahell",
        "Malz2_Menge": "400",
        "Malz2_Einheit": "g",
        "Hopfen_VWH_1_Sorte": "Magnum",
        "Hopfen_VWH_1_Menge": "15",
        "Hopfen_VWH_1_alpha": "12,5",
        "Hopfen_1_Sorte": "Cascade",
        "Hopfen_1_Menge": "25",
        "Hopfen_1_alpha": "6,4",
        "Hopfen_1_Kochzeit": "15",
        "Hopfen_2_Sorte": "Citra",
        "Hopfen_2_Menge": "30",
        "Hopfen_2_alpha": "11,8",
        "Hopfen_2_Kochzeit": "Whirlpool",
        "Stopfhopfen_1_Sorte": "Citra",
        "Stopfhopfen_1_Menge": "50",
        "Hefe": "Fermentis SafAle US-05",
        "Gaertemperatur": "19",
        "WeitereZutat_Wuerze_1_Name": "Irish Moss",
        "WeitereZutat_Wuerze_1_Menge": "5",
        "WeitereZutat_Wuerze_1_Einheit": "g",
        "WeitereZutat_Wuerze_1_Kochzeit": "10",
    }

    # Import directly via legacy /api/recipes/import endpoint (auto-detects MMuM JSON)
    direct_res = await client.post("/api/recipes/import", json=classic_mmum)
    assert direct_res.status_code == 201
    pale = direct_res.json()
    assert pale["name"] == "MMuM Klassik Pale Ale"
    assert pale["target_volume_l"] == pytest.approx(22.5)
    assert pale["boil_time_min"] == 70
    assert pale["target_co2_g_l"] == pytest.approx(5.2)
    assert len(pale["malts"]) == 2
    assert pale["malts"][1]["amount_kg"] == pytest.approx(0.4)
    hop_stages = [h["addition_stage"] for h in pale["hops"]]
    assert hop_stages == ["vorderwuerze", "kochen", "whirlpool", "stopfen"]
    assert len(pale["yeasts"]) == 1
    assert len(pale["miscs"]) == 1
    assert pale["miscs"][0]["name"] == "Irish Moss"
    assert len(pale["mash_steps"]) == 4  # Einmaischen + 2 Rasten + Abmaischen


@pytest.mark.asyncio
async def test_beerxml_xxe_rejection_and_braugeselle_rbac(auth_client: AsyncTestClient) -> None:
    setup = await auth_client.post(
        "/api/auth/setup",
        json={"username": "master", "display_name": "Master", "password": "strongpassword123"},
    )
    assert setup.status_code == 201
    master_headers = {"Authorization": f"Bearer {setup.json()['access_token']}"}

    # Create a recipe as master
    rec = (
        await auth_client.post(
            "/api/recipes",
            headers=master_headers,
            json={"name": "RBAC Export Test"},
        )
    ).json()

    # XXE payload must be rejected with HTTP 400
    xxe_xml = """<?xml version="1.0"?>
    <!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
    <RECIPES><RECIPE><NAME>&xxe;</NAME></RECIPE></RECIPES>"""
    xxe_res = await auth_client.post(
        "/api/recipes/import-file",
        headers=master_headers,
        json={"content": xxe_xml, "format": "beerxml"},
    )
    assert xxe_res.status_code == 400

    # Create Braugeselle and verify export + import-file are blocked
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
    viewer_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    for fmt in ("brewkeller", "mmum", "beerxml"):
        exp_blocked = await auth_client.get(
            f"/api/recipes/{rec['id']}/export?format={fmt}",
            headers=viewer_headers,
        )
        assert exp_blocked.status_code == 403

    imp_blocked = await auth_client.post(
        "/api/recipes/import-file",
        headers=viewer_headers,
        json={"content": '{"name": "Blocked"}', "format": "auto"},
    )
    assert imp_blocked.status_code == 403
