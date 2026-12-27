"""Production zero-data-loss incremental schema upgrade tests."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select

from brewkeller.db.session import DatabaseManager
from brewkeller.models import (
    AppSettings,
    BackupConfig,
    Brew,
    BrewCalendarEvent,
    Equipment,
    GoodsReceipt,
    GoodsReceiptItem,
    Hop,
    Malt,
    MiscIngredient,
    Order,
    Recipe,
    Supplier,
    User,
    Yeast,
)
from brewkeller.services.calculation_service import compute_calculations


@pytest.mark.asyncio
async def test_incremental_migration_preserves_existing_production_data(tmp_path: Path) -> None:
    """Simulate a pre-upgrade production SQLite database and verify zero-data-loss migration."""
    db_file = tmp_path / "prod_legacy.sqlite3"
    raw = sqlite3.connect(db_file)
    cur = raw.cursor()

    # Legacy schemas BEFORE vessel geometry, water blending, recipe carbonation, KBH2 mash steps & brew start num
    cur.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username VARCHAR(80) NOT NULL UNIQUE,
            display_name VARCHAR(120) NOT NULL DEFAULT '',
            password_hash VARCHAR(255) NOT NULL,
            is_admin BOOLEAN NOT NULL DEFAULT 1,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO users (username, display_name, password_hash, is_admin)
        VALUES ('master', 'Braumeister Prod', 'scrypt$dummy$dummy', 1);

        CREATE TABLE app_settings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            crm_enabled BOOLEAN NOT NULL DEFAULT 0,
            mcp_enabled BOOLEAN NOT NULL DEFAULT 0,
            wizard_completed BOOLEAN NOT NULL DEFAULT 1,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO app_settings (crm_enabled, mcp_enabled, wizard_completed) VALUES (0, 0, 1);

        CREATE TABLE equipment (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(120) NOT NULL UNIQUE,
            is_default BOOLEAN NOT NULL DEFAULT 1,
            mash_efficiency_pct FLOAT NOT NULL DEFAULT 65.0,
            evaporation_rate_l_per_h FLOAT NOT NULL DEFAULT 3.0,
            trub_loss_l FLOAT NOT NULL DEFAULT 1.5,
            underlet_water_l FLOAT NOT NULL DEFAULT 0.0,
            grain_absorption_l_per_kg FLOAT NOT NULL DEFAULT 0.96,
            mash_tun_volume_l FLOAT NOT NULL DEFAULT 30.0,
            boil_kettle_volume_l FLOAT NOT NULL DEFAULT 35.0,
            whirlpool_isomerization_min FLOAT NOT NULL DEFAULT 10.0,
            heating_rate_c_per_min FLOAT NOT NULL DEFAULT 1.0,
            cooling_shrinkage_pct FLOAT NOT NULL DEFAULT 4.0,
            energy_source VARCHAR(30) NOT NULL DEFAULT 'strom',
            energy_price_per_unit FLOAT NOT NULL DEFAULT 0.35,
            thermal_efficiency_pct FLOAT NOT NULL DEFAULT 85.0,
            energy_cost_per_brew FLOAT NOT NULL DEFAULT 4.5,
            notes TEXT NOT NULL DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO equipment (name, is_default) VALUES ('Einkocher Prod', 1);

        CREATE TABLE recipes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(160) NOT NULL,
            style VARCHAR(100) NOT NULL DEFAULT '',
            version VARCHAR(30) NOT NULL DEFAULT '1.0',
            is_locked BOOLEAN NOT NULL DEFAULT 0,
            label_image_url TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            equipment_id INTEGER,
            water_profile_id INTEGER,
            target_volume_l FLOAT NOT NULL DEFAULT 20.0,
            og_mode VARCHAR(20) NOT NULL DEFAULT 'target_og',
            target_og_plato FLOAT NOT NULL DEFAULT 12.5,
            ibu_mode VARCHAR(20) NOT NULL DEFAULT 'target_ibu',
            target_ibu FLOAT NOT NULL DEFAULT 28.0,
            ibu_formula VARCHAR(20) NOT NULL DEFAULT 'tinseth',
            boil_time_min INTEGER NOT NULL DEFAULT 60,
            mash_water_ratio_l_per_kg FLOAT NOT NULL DEFAULT 3.5,
            mash_efficiency_pct FLOAT NOT NULL DEFAULT 65.0,
            evaporation_rate_l_per_h FLOAT NOT NULL DEFAULT 3.0,
            trub_loss_l FLOAT NOT NULL DEFAULT 1.5,
            underlet_water_l FLOAT NOT NULL DEFAULT 0.0,
            grain_absorption_l_per_kg FLOAT NOT NULL DEFAULT 0.96,
            cooling_shrinkage_pct FLOAT NOT NULL DEFAULT 4.0,
            whirlpool_isomerization_min FLOAT NOT NULL DEFAULT 10.0,
            heating_rate_c_per_min FLOAT NOT NULL DEFAULT 1.0,
            energy_cost FLOAT NOT NULL DEFAULT 4.5,
            target_co2_g_l FLOAT NOT NULL DEFAULT 5.0,
            grain_temp_c FLOAT NOT NULL DEFAULT 20.0,
            mash_in_target_temp_c FLOAT NOT NULL DEFAULT 63.0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO recipes (name, style, equipment_id) VALUES ('Mein Haus-Pils', 'Pilsner', 1);

        CREATE TABLE recipe_malts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipe_id INTEGER NOT NULL,
            malt_id INTEGER,
            name VARCHAR(140) NOT NULL,
            category VARCHAR(50) NOT NULL DEFAULT 'Basismalz',
            share_pct FLOAT NOT NULL DEFAULT 100.0,
            amount_kg FLOAT NOT NULL DEFAULT 4.0,
            color_ebc FLOAT NOT NULL DEFAULT 3.5,
            color_ebc_min FLOAT,
            color_ebc_max FLOAT,
            extract_potential_pct FLOAT NOT NULL DEFAULT 80.0,
            max_share_pct FLOAT NOT NULL DEFAULT 100.0,
            price_per_kg FLOAT NOT NULL DEFAULT 2.8,
            sort_order INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO recipe_malts (recipe_id, name, share_pct, amount_kg) VALUES (1, 'Pilsner Malz', 100.0, 4.2);

        CREATE TABLE recipe_mash_steps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipe_id INTEGER NOT NULL,
            name VARCHAR(120) NOT NULL,
            step_type VARCHAR(30) NOT NULL DEFAULT 'temperatur',
            temp_c FLOAT NOT NULL DEFAULT 63.0,
            duration_min INTEGER NOT NULL DEFAULT 30,
            ramp_rate_c_per_min FLOAT,
            infusion_water_temp_c FLOAT DEFAULT 98.0,
            decoction_boil_min INTEGER DEFAULT 15,
            notes TEXT NOT NULL DEFAULT '',
            sort_order INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO recipe_mash_steps (recipe_id, name, step_type, temp_c, duration_min, sort_order)
        VALUES (1, 'Einmaischen', 'einmaischen', 63.0, 0, 0),
               (1, 'Maltoserast', 'temperatur', 63.0, 40, 1);

        CREATE TABLE brews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brew_number INTEGER NOT NULL UNIQUE,
            public_token VARCHAR(40) NOT NULL UNIQUE,
            is_public_profile BOOLEAN NOT NULL DEFAULT 1,
            recipe_id INTEGER,
            name VARCHAR(160) NOT NULL,
            style VARCHAR(100) NOT NULL DEFAULT '',
            label_image_url TEXT NOT NULL DEFAULT '',
            status VARCHAR(30) NOT NULL DEFAULT 'abgefuellt',
            equipment_id INTEGER,
            water_profile_id INTEGER,
            target_volume_l FLOAT NOT NULL DEFAULT 20.0,
            og_mode VARCHAR(20) NOT NULL DEFAULT 'target_og',
            target_og_plato FLOAT NOT NULL DEFAULT 12.5,
            ibu_mode VARCHAR(20) NOT NULL DEFAULT 'target_ibu',
            target_ibu FLOAT NOT NULL DEFAULT 28.0,
            ibu_formula VARCHAR(20) NOT NULL DEFAULT 'tinseth',
            boil_time_min INTEGER NOT NULL DEFAULT 60,
            mash_water_ratio_l_per_kg FLOAT NOT NULL DEFAULT 3.5,
            mash_efficiency_pct FLOAT NOT NULL DEFAULT 65.0,
            evaporation_rate_l_per_h FLOAT NOT NULL DEFAULT 3.0,
            trub_loss_l FLOAT NOT NULL DEFAULT 1.5,
            underlet_water_l FLOAT NOT NULL DEFAULT 0.0,
            grain_absorption_l_per_kg FLOAT NOT NULL DEFAULT 0.96,
            cooling_shrinkage_pct FLOAT NOT NULL DEFAULT 4.0,
            whirlpool_isomerization_min FLOAT NOT NULL DEFAULT 10.0,
            heating_rate_c_per_min FLOAT NOT NULL DEFAULT 1.0,
            energy_cost FLOAT NOT NULL DEFAULT 4.5,
            target_co2_g_l FLOAT NOT NULL DEFAULT 5.0,
            grain_temp_c FLOAT NOT NULL DEFAULT 20.0,
            mash_in_target_temp_c FLOAT NOT NULL DEFAULT 63.0,
            inventory_deducted BOOLEAN NOT NULL DEFAULT 0,
            brewed_at DATETIME,
            measured_pre_boil_volume_l FLOAT,
            measured_pre_boil_plato FLOAT,
            measured_post_boil_volume_l FLOAT,
            measured_og_plato FLOAT,
            measured_mash_ph FLOAT,
            svp_fg_plato FLOAT,
            measured_energy_amount FLOAT,
            brew_day_notes TEXT NOT NULL DEFAULT '',
            live_checklist_json TEXT NOT NULL DEFAULT '{}',
            bottled_at DATETIME,
            bottled_volume_l FLOAT,
            measured_fg_plato FLOAT,
            bottling_temp_c FLOAT NOT NULL DEFAULT 20.0,
            priming_agent VARCHAR(40) NOT NULL DEFAULT 'haushaltszucker',
            speise_og_plato FLOAT,
            notes TEXT NOT NULL DEFAULT '',
            tasting_notes TEXT NOT NULL DEFAULT '',
            rating INTEGER,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO brews (brew_number, public_token, recipe_id, name, style, equipment_id)
        VALUES (7, 'prod-token-007', 1, 'Produktiv-Sud #7', 'Pilsner', 1);

        CREATE TABLE yeasts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(140) NOT NULL UNIQUE,
            yeast_type VARCHAR(40) NOT NULL DEFAULT 'Obergärig',
            yeast_form VARCHAR(30) NOT NULL DEFAULT 'Trocken',
            attenuation_pct FLOAT NOT NULL DEFAULT 78.0,
            attenuation_min_pct FLOAT,
            attenuation_max_pct FLOAT,
            temp_min_c FLOAT NOT NULL DEFAULT 18.0,
            temp_max_c FLOAT NOT NULL DEFAULT 22.0,
            flocculation VARCHAR(30) NOT NULL DEFAULT 'Mittel',
            stock_units FLOAT NOT NULL DEFAULT 0.0,
            price_per_unit FLOAT NOT NULL DEFAULT 4.5,
            supplier_id INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO yeasts (name, yeast_type) VALUES ('Saflager W-34/70', 'Untergärig');

        CREATE TABLE brew_calendar_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title VARCHAR(160) NOT NULL,
            event_type VARCHAR(30) NOT NULL DEFAULT 'fest',
            event_date DATE NOT NULL,
            lead_time_weeks INTEGER NOT NULL DEFAULT 8,
            planned_volume_l FLOAT NOT NULL DEFAULT 20.0,
            is_recurring_yearly BOOLEAN NOT NULL DEFAULT 0,
            recipe_id INTEGER,
            brew_id INTEGER,
            consumed_volume_l FLOAT,
            guests_count INTEGER,
            feedback_rating INTEGER,
            feedback_notes TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO brew_calendar_events (title, event_date, lead_time_weeks)
        VALUES ('Sommerfest Legacy', '2027-07-15', 8);

        CREATE TABLE orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            customer_name_fallback VARCHAR(140) NOT NULL DEFAULT '',
            title VARCHAR(160) NOT NULL,
            recipe_id INTEGER,
            brew_id INTEGER,
            quantity_l FLOAT NOT NULL DEFAULT 20.0,
            unit_label VARCHAR(40) NOT NULL DEFAULT 'L',
            due_date DATE NOT NULL,
            lead_time_weeks INTEGER NOT NULL DEFAULT 6,
            status VARCHAR(30) NOT NULL DEFAULT 'offen',
            price_eur FLOAT NOT NULL DEFAULT 0.0,
            notes TEXT NOT NULL DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO orders (customer_name_fallback, title, due_date, lead_time_weeks)
        VALUES ('Stammtisch Legacy', 'Keg Helles', '2027-08-01', 6);

        CREATE TABLE suppliers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(120) NOT NULL UNIQUE,
            website_url VARCHAR(300) NOT NULL DEFAULT '',
            catalog_url VARCHAR(300) NOT NULL DEFAULT '',
            country VARCHAR(60) NOT NULL DEFAULT 'Germany',
            email VARCHAR(160) NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO suppliers (name, website_url) VALUES ('Legacy Shop', 'https://legacy.example.de');

        CREATE TABLE malts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(140) NOT NULL UNIQUE,
            category VARCHAR(50) NOT NULL DEFAULT 'Basismalz',
            color_ebc FLOAT NOT NULL DEFAULT 3.5,
            color_ebc_min FLOAT,
            color_ebc_max FLOAT,
            extract_potential_pct FLOAT NOT NULL DEFAULT 80.0,
            max_share_pct FLOAT NOT NULL DEFAULT 100.0,
            stock_kg FLOAT NOT NULL DEFAULT 0.0,
            price_per_kg FLOAT NOT NULL DEFAULT 2.8,
            supplier_id INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO malts (name, stock_kg, supplier_id) VALUES ('Legacy Pilsner', 5.0, 1);

        CREATE TABLE hops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(140) NOT NULL UNIQUE,
            alpha_acid_pct FLOAT NOT NULL DEFAULT 6.0,
            alpha_acid_min FLOAT,
            alpha_acid_max FLOAT,
            hop_form VARCHAR(30) NOT NULL DEFAULT 'Pellets',
            hop_type VARCHAR(30) NOT NULL DEFAULT 'Universal',
            harvest_year INTEGER,
            stock_g FLOAT NOT NULL DEFAULT 0.0,
            price_per_100g FLOAT NOT NULL DEFAULT 5.5,
            supplier_id INTEGER,
            aroma_notes VARCHAR(240) NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO hops (name, stock_g, supplier_id) VALUES ('Legacy Perle', 100.0, 1);

        CREATE TABLE misc_ingredients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(140) NOT NULL UNIQUE,
            category VARCHAR(50) NOT NULL DEFAULT 'Sonstiges',
            unit VARCHAR(20) NOT NULL DEFAULT 'g',
            extract_potential_pct FLOAT NOT NULL DEFAULT 0.0,
            color_ebc FLOAT NOT NULL DEFAULT 0.0,
            stock_amount FLOAT NOT NULL DEFAULT 0.0,
            price_per_unit FLOAT NOT NULL DEFAULT 0.0,
            supplier_id INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO misc_ingredients (name, stock_amount, supplier_id) VALUES ('Legacy Irish Moss', 50.0, 1);
        """
    )
    raw.commit()
    raw.close()

    # Run BrewKeller startup migration on the existing production DB
    dm = DatabaseManager(database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}")
    await dm.create_tables()

    try:
        async with dm.session_factory() as session:
            app_s = (await session.execute(select(AppSettings))).scalar_one()
            assert app_s.wizard_completed is True
            assert app_s.landing_show_historical_brews is False
            assert app_s.brew_number_start == 1
            assert app_s.brew_number_start_locked is False

            eq = (await session.execute(select(Equipment))).scalar_one()
            assert eq.name == "Einkocher Prod"
            assert eq.mash_water_ratio_l_per_kg == pytest.approx(3.5)
            assert eq.lauter_method == "fly_sparge"
            assert eq.sparge_water_correction_l == pytest.approx(0.0)
            assert eq.boil_kettle_diameter_cm is None

            rec = (await session.execute(select(Recipe))).scalar_one()
            assert rec.name == "Mein Haus-Pils"
            assert rec.efficiency_mode == "manual"
            assert rec.lauter_method == "fly_sparge"
            assert rec.sparge_water_correction_l == pytest.approx(0.0)
            assert rec.priming_agent == "haushaltszucker"
            assert rec.water_blend_ratio_pct == 0.0
            assert rec.water_description == ""
            assert rec.fermentation_days is None
            assert rec.maturation_days is None
            assert rec.shelf_life_weeks is None
            assert len(rec.malts) == 1 and rec.malts[0].mash_step_index is None
            assert len(rec.mash_steps) == 2 and rec.mash_steps[0].decoction_form == "dickmaische"
            calc = compute_calculations(rec)
            assert calc.total_grain_kg > 3.0
            assert len(calc.mash_temperature_series) >= 2
            assert len(calc.volume_timeline) >= 4
            assert calc.fermentation_plan.effective_fermentation_days >= 5

            brew = (await session.execute(select(Brew))).scalar_one()
            assert brew.brew_number == 7
            assert brew.name == "Produktiv-Sud #7"
            assert brew.bottle_lot_code.startswith("BK-07-")
            assert len(brew.rating_qr_key) >= 6
            assert brew.water_blend_ratio_pct == 0.0
            assert brew.water_description == ""
            assert brew.fermentation_days is None
            assert brew.maturation_temp_c is None
            assert brew.shelf_life_weeks is None
            assert brew.actual_grain_delta_kg is None
            assert brew.actual_grain_notes == ""
            assert brew.actual_mash_water_l is None
            assert brew.actual_extra_mash_water_l is None
            assert brew.actual_sparge_water_l is None
            assert brew.actual_mid_boil_min is None
            assert brew.actual_mid_boil_volume_l is None
            assert brew.actual_mid_boil_plato is None
            assert brew.actual_boil_time_min is None
            assert brew.actual_top_up_water_l is None
            assert brew.efficiency_mode == "manual"
            assert brew.lauter_method == "fly_sparge"
            assert brew.sparge_water_correction_l == pytest.approx(0.0)

            yeast = (await session.execute(select(Yeast))).scalar_one()
            assert yeast.name == "Saflager W-34/70"
            assert yeast.aroma_profile == ""
            assert yeast.supplier_sku == ""
            assert yeast.storage_location == ""
            assert yeast.lot_number == ""
            assert yeast.best_before_date is None

            sup = (await session.execute(select(Supplier))).scalar_one()
            assert sup.name == "Legacy Shop"
            assert sup.search_url_template == ""
            assert sup.is_default is False

            malt = (await session.execute(select(Malt))).scalar_one()
            assert malt.name == "Legacy Pilsner"
            assert malt.malt_form == "ungeschrotet"
            assert malt.supplier_sku == ""
            assert malt.product_url == ""
            assert malt.storage_location == ""

            hop = (await session.execute(select(Hop))).scalar_one()
            assert hop.name == "Legacy Perle"
            assert hop.lot_number == ""
            assert hop.received_date is None

            misc = (await session.execute(select(MiscIngredient))).scalar_one()
            assert misc.name == "Legacy Irish Moss"
            assert misc.product_url == ""

            # Verify new goods_receipts / goods_receipt_items tables work on upgraded legacy DB
            receipt = GoodsReceipt(
                supplier_id=sup.id,
                supplier_name_snapshot=sup.name,
                reference_number="WE-LEGACY-1",
                received_date=date(2026, 12, 27),
                packaging_ok=True,
                temperature_ok=True,
                condition_status="ok",
            )
            session.add(receipt)
            await session.flush()
            receipt_item = GoodsReceiptItem(
                receipt_id=receipt.id,
                ingredient_type="malt",
                ingredient_id=malt.id,
                ingredient_name_snapshot=malt.name,
                received_amount=5.0,
                unit="kg",
            )
            session.add(receipt_item)
            await session.flush()
            assert receipt_item.id is not None

            user = (await session.execute(select(User))).scalar_one()
            assert user.username == "master"
            assert user.role == "braumeister"
            assert user.is_admin is True
            assert user.token_version == 1

            ev = (await session.execute(select(BrewCalendarEvent))).scalar_one()
            assert ev.title == "Sommerfest Legacy"
            assert ev.shelf_life_weeks == 8

            order = (await session.execute(select(Order))).scalar_one()
            assert order.title == "Keg Helles"
            assert order.shelf_life_weeks == 8

            # Verify new backup_config table exists and is usable on upgraded legacy DB
            backup_cfg = BackupConfig(local_enabled=True, local_path="./backups")
            session.add(backup_cfg)
            await session.flush()
            assert backup_cfg.id is not None
    finally:
        await dm.dispose()


def test_settings_legacy_brewforge_env_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Existing deployments with BREWFORGE_* env vars keep working, while BREWKELLER_* takes precedence."""
    from brewkeller.config import Settings

    monkeypatch.delenv("BREWKELLER_SECRET_KEY", raising=False)
    monkeypatch.delenv("BREWKELLER_PUBLIC_BASE_URL", raising=False)
    monkeypatch.setenv("BREWFORGE_SECRET_KEY", "legacy-secret-from-vps")
    monkeypatch.setenv("BREWFORGE_PUBLIC_BASE_URL", "https://legacy.example.de")

    fallback_cfg = Settings(_env_file=None)
    assert fallback_cfg.secret_key == "legacy-secret-from-vps"
    assert fallback_cfg.public_base_url == "https://legacy.example.de"

    monkeypatch.setenv("BREWKELLER_SECRET_KEY", "new-brewkeller-secret")
    override_cfg = Settings(_env_file=None)
    assert override_cfg.secret_key == "new-brewkeller-secret"
    assert override_cfg.public_base_url == "https://legacy.example.de"
