from __future__ import annotations

import pytest

from brewkeller.services import brewing_math as bm


def test_plato_sg_roundtrip() -> None:
    sg = bm.plato_to_sg(12.5)
    assert 1.050 <= sg <= 1.051
    assert bm.sg_to_plato(sg) == pytest.approx(12.5, abs=0.05)


def test_refractometer_fermenting_correction() -> None:
    fg = bm.refractometer_fermenting_to_plato(12.5, 6.5)
    assert fg == pytest.approx(3.12, abs=0.05)
    fg_lower = bm.refractometer_fermenting_to_plato(12.5, 6.0)
    assert fg_lower < fg
    assert fg_lower == pytest.approx(2.71, abs=0.05)


def test_balling_attenuation_and_abv() -> None:
    evg, real_fg, abv, kcal = bm.calculate_attenuation_and_abv(12.0, 2.4)
    assert evg == pytest.approx(80.0, abs=0.1)
    assert 4.0 <= real_fg <= 4.3
    assert 4.9 <= abv <= 5.3
    assert 40.0 <= kcal <= 46.0


def test_og_modes_roundtrip_target_and_free_grain() -> None:
    grain_kg = bm.calculate_total_grain_kg(
        target_volume_l=20.0,
        target_og_plato=12.5,
        mash_efficiency_pct=65.0,
    )
    og_back = bm.calculate_og_from_grain_kg(
        total_grain_kg=grain_kg,
        target_volume_l=20.0,
        mash_efficiency_pct=65.0,
    )
    assert og_back == pytest.approx(12.5, abs=0.03)


def test_water_balance_with_underlet_water_reduces_sparge() -> None:
    no_underlet = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=4.0,
        mash_water_ratio_l_per_kg=3.5,
        boil_time_min=60,
        evaporation_rate_l_per_h=3.0,
        trub_loss_l=1.5,
        underlet_water_l=0.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=57.0,
    )
    with_underlet = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=4.0,
        mash_water_ratio_l_per_kg=3.5,
        boil_time_min=60,
        evaporation_rate_l_per_h=3.0,
        trub_loss_l=1.5,
        underlet_water_l=7.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=57.0,
    )
    # 7 L underlet water acts exactly as negative sparge water (-7 L sparge)
    assert with_underlet.underlet_water_l == 7.0
    assert with_underlet.sparge_water_l == pytest.approx(no_underlet.sparge_water_l - 7.0, abs=0.05)


def test_hop_target_ibu_inverse_roundtrip() -> None:
    grams = bm.calculate_hop_grams_for_target_ibu(
        target_ibu=30.0,
        alpha_acid_pct=10.0,
        boil_time_min=60,
        addition_stage="kochen",
        hop_form="Pellets",
        target_volume_l=20.0,
        og_plato=12.5,
        whirlpool_isomerization_min=10.0,
    )
    ibu_check = bm.calculate_hop_ibu(
        amount_g=grams,
        alpha_acid_pct=10.0,
        boil_time_min=60,
        addition_stage="kochen",
        hop_form="Pellets",
        target_volume_l=20.0,
        og_plato=12.5,
        whirlpool_isomerization_min=10.0,
    )
    assert ibu_check == pytest.approx(30.0, abs=0.3)


def test_whirlpool_temperature_and_stand_time_isomerization() -> None:
    ibu_90 = bm.calculate_hop_ibu(
        amount_g=40.0,
        alpha_acid_pct=12.0,
        boil_time_min=20,
        addition_stage="whirlpool",
        hop_form="Pellets",
        target_volume_l=20.0,
        og_plato=14.0,
        whirlpool_temp_c=90.0,
    )
    ibu_80 = bm.calculate_hop_ibu(
        amount_g=40.0,
        alpha_acid_pct=12.0,
        boil_time_min=20,
        addition_stage="whirlpool",
        hop_form="Pellets",
        target_volume_l=20.0,
        og_plato=14.0,
        whirlpool_temp_c=80.0,
    )
    assert ibu_90 > ibu_80 > 2.0


def test_mash_schedule_infusion_and_decoction() -> None:
    schedule = bm.calculate_mash_schedule(
        steps=[
            {"name": "Einmaischen", "step_type": "einmaischen", "temp_c": 45.0, "duration_min": 15},
            {
                "name": "Maltoserast (Infusion)",
                "step_type": "infusion",
                "temp_c": 63.0,
                "duration_min": 30,
                "infusion_water_temp_c": 98.0,
            },
            {
                "name": "Verzuckerung (Dekoktion)",
                "step_type": "dekoktion",
                "temp_c": 72.0,
                "duration_min": 20,
                "decoction_boil_min": 15,
            },
        ],
        total_grain_kg=4.2,
        mash_water_l=14.0,
        mash_in_target_temp_c=45.0,
    )
    assert len(schedule) == 3
    assert schedule[1].infusion_water_l is not None and schedule[1].infusion_water_l > 5.0
    assert schedule[2].decoction_volume_l is not None and schedule[2].decoction_volume_l > 4.0
    assert schedule[2].end_min > schedule[1].end_min


def test_water_chemistry_and_carbonation() -> None:
    wc = bm.calculate_water_chemistry(
        calcium_mg_l=78.0,
        magnesium_mg_l=19.0,
        sodium_mg_l=14.0,
        sulfate_mg_l=42.0,
        chloride_mg_l=28.0,
        bicarbonate_mg_l=235.0,
        additions=[("milchsaeure_80", 7.5, "gesamt")],
        total_water_l=30.0,
        mash_water_l=15.0,
        sparge_water_l=15.0,
        beer_color_ebc=7.0,
    )
    assert wc.residual_alkalinity_dh < wc.base_residual_alkalinity_dh
    carb = bm.calculate_carbonation(20.0, 5.0, 20.0, 12.5, 2.5)
    assert 6.0 <= carb.sugar_g_per_l <= 7.5


def test_brew_energy_estimation_and_measured_override() -> None:
    strom = bm.calculate_brew_energy(
        total_water_l=30.0,
        pre_boil_volume_l=24.5,
        evaporation_loss_l=3.0,
        total_mash_time_min=75,
        boil_time_min=60,
        mash_tun_volume_l=27.0,
        boil_kettle_volume_l=29.0,
        energy_source="strom",
        energy_price_per_unit=0.35,
        thermal_efficiency_pct=85.0,
    )
    assert strom.fuel_unit == "kWh"
    assert strom.estimated_primary_kwh > strom.estimated_thermal_kwh > 4.0
    assert strom.effective_cost_eur == strom.estimated_cost_eur > 1.5

    gas = bm.calculate_brew_energy(
        total_water_l=60.0,
        pre_boil_volume_l=50.0,
        evaporation_loss_l=5.0,
        total_mash_time_min=75,
        boil_time_min=60,
        mash_tun_volume_l=68.0,
        boil_kettle_volume_l=70.0,
        energy_source="fluessiggas",
        energy_price_per_unit=2.80,
        thermal_efficiency_pct=55.0,
        measured_fuel_amount=2.5,
    )
    assert gas.fuel_unit == "kg"
    assert gas.measured_fuel_amount == 2.5
    assert gas.effective_cost_eur == pytest.approx(7.0, abs=0.01)

    holz = bm.calculate_brew_energy(
        total_water_l=30.0,
        pre_boil_volume_l=24.5,
        evaporation_loss_l=3.0,
        total_mash_time_min=75,
        boil_time_min=60,
        energy_source="festbrennstoff",
        energy_price_per_unit=0.45,
        thermal_efficiency_pct=35.0,
    )
    assert holz.fuel_unit == "kg"
    assert holz.estimated_fuel_amount > 3.0


def test_kbh_mash_staged_grain_decoction_curve_and_dipstick_timeline() -> None:
    steps = [
        {"name": "Einmaischen", "step_type": "einmaischen", "temp_c": 55.0, "duration_min": 10},
        {
            "name": "Maltoserast (Dickmaische)",
            "step_type": "dekoktion",
            "temp_c": 64.0,
            "duration_min": 25,
            "decoction_form": "dickmaische",
            "decoction_rest_temp_c": 72.0,
            "decoction_rest_min": 15,
            "decoction_boil_min": 15,
            "malt_target": "teilmaische",
        },
        {"name": "Abmaischen", "step_type": "temperatur", "temp_c": 78.0, "duration_min": 5},
    ]
    # 4.0 kg base malt at step 0, 0.5 kg dark malt added at step 1 (in Teilmaische)
    malt_weights = {0: [("Pilsner", 4.0)], 1: [("Carafa II", 0.5)]}
    schedule = bm.calculate_mash_schedule(
        steps=steps,
        total_grain_kg=4.5,
        mash_water_l=15.0,
        mash_in_target_temp_c=55.0,
        grain_temp_c=20.0,
        malt_step_weights=malt_weights,
    )
    assert schedule[0].added_grain_kg == pytest.approx(4.0, abs=0.01)
    assert schedule[0].strike_water_temp_c is not None and schedule[0].strike_water_temp_c > 58.0
    assert schedule[1].added_grain_kg == pytest.approx(0.5, abs=0.01)
    assert schedule[1].cumulative_grain_kg == pytest.approx(4.5, abs=0.01)
    assert schedule[1].malt_target == "teilmaische"
    assert schedule[1].decoction_volume_l is not None and schedule[1].decoction_volume_l > 3.0

    # Temperature series must include partial mash (decoction) curve reaching 72 °C rest & 100 °C boil
    series = bm.calculate_mash_temperature_series(schedule)
    dec_temps = [p.decoction_temp_c for p in series if p.decoction_temp_c is not None]
    assert 72.0 in dec_temps
    assert 100.0 in dec_temps

    # Dipstick geometry & volume timeline
    fill_cm, rim_cm, l_per_cm = bm.calculate_vessel_dipstick(20.0, diameter_cm=35.0, height_cm=40.0)
    assert fill_cm is not None and 20.0 <= fill_cm <= 21.5
    assert rim_cm is not None and fill_cm + rim_cm == pytest.approx(40.0, abs=0.1)
    assert l_per_cm is not None and l_per_cm == pytest.approx(0.962, abs=0.01)

    wb = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=4.5,
        mash_water_ratio_l_per_kg=3.3,
        boil_time_min=60,
        evaporation_rate_l_per_h=3.0,
        trub_loss_l=1.5,
        underlet_water_l=0.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=55.0,
    )
    timeline = bm.calculate_volume_timeline(
        water_balance=wb,
        mash_schedule=schedule,
        boil_time_min=60,
        target_volume_l=20.0,
        boil_kettle_diameter_cm=35.0,
        boil_kettle_height_cm=40.0,
    )
    phases = [p.phase for p in timeline]
    assert "hauptguss" in phases
    assert "dekoktion_abzug" in phases
    assert "pfannevoll" in phases
    assert "kochende" in phases
    assert "anstellwuerze" in phases
    pre_boil_pt = next(p for p in timeline if p.phase == "pfannevoll")
    assert pre_boil_pt.fill_height_cm is not None and pre_boil_pt.rim_distance_cm is not None


def test_water_blending_with_ro_and_second_profile() -> None:
    primary = (80.0, 20.0, 10.0, 40.0, 30.0, 240.0)
    ro = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    blended_50 = bm.blend_water_ions(primary, ro, 50.0)
    assert blended_50 == (40.0, 10.0, 5.0, 20.0, 15.0, 120.0)

    second = (20.0, 10.0, 10.0, 80.0, 10.0, 40.0)
    blended_25 = bm.blend_water_ions(primary, second, 25.0)
    assert blended_25[0] == pytest.approx(65.0, abs=0.01)
    assert blended_25[3] == pytest.approx(50.0, abs=0.01)


def test_water_balance_cold_vs_hot_decoction_and_infusion_sparge_reduction() -> None:
    # Base: 20 L cold target + 1.5 L trub + 3.0 L boil-off (60 min @ 3 L/h) + 4.32 L grain = 28.82 L cold
    wb_base = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=4.5,
        mash_water_ratio_l_per_kg=3.5,
        boil_time_min=60,
        evaporation_rate_l_per_h=3.0,
        trub_loss_l=1.5,
        underlet_water_l=0.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=63.0,
    )
    assert wb_base.total_water_l == pytest.approx(28.82, abs=0.02)
    # Hot kettle volumes still include 4% thermal expansion (20 / 0.96 + 1.5 = 22.33, +3.0 = 25.33)
    assert wb_base.post_boil_hot_volume_l == pytest.approx(22.33, abs=0.02)
    assert wb_base.pre_boil_volume_l == pytest.approx(25.33, abs=0.02)

    # Longer boil (90 min instead of 60 min) increases total water by exact +1.5 L
    wb_90 = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=4.5,
        mash_water_ratio_l_per_kg=3.5,
        boil_time_min=90,
        evaporation_rate_l_per_h=3.0,
        trub_loss_l=1.5,
        underlet_water_l=0.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=63.0,
    )
    assert wb_90.total_water_l == pytest.approx(wb_base.total_water_l + 1.5, abs=0.02)

    # Infusion water (+5.0 L) reduces sparge water by 5.0 L; decoction evaporation (+0.75 L) adds to total water
    wb_combo = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=4.5,
        mash_water_ratio_l_per_kg=3.5,
        boil_time_min=60,
        evaporation_rate_l_per_h=3.0,
        trub_loss_l=1.5,
        underlet_water_l=2.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=63.0,
        infusion_water_l=5.0,
        decoction_evaporation_l=0.75,
    )
    assert wb_combo.total_water_l == pytest.approx(28.82 + 0.75, abs=0.02)
    assert (
        wb_combo.mash_water_l
        + wb_combo.infusion_water_l
        + wb_combo.underlet_water_l
        + wb_combo.sparge_water_l
    ) == pytest.approx(wb_combo.total_water_l, abs=0.02)


def test_fermentation_maturation_guideline_and_profile_syntax() -> None:
    from brewkeller.services.profile_syntax import extract_profile_attributes, strip_profile_syntax

    # Lager vs strong Ale vs Kveik fermentation/maturation guidelines
    lager = bm.estimate_fermentation_maturation_schedule("Untergärig", abv_pct=5.2, yeast_temp_min_c=9.0, yeast_temp_max_c=13.0)
    assert lager.yeast_category == "lager"
    assert lager.fermentation_temp_c == 11.0
    assert lager.fermentation_days == 14
    assert lager.maturation_days == 28
    assert lager.maturation_temp_c == 2.0

    strong_ale = bm.estimate_fermentation_maturation_schedule("Obergärig", abv_pct=8.2, yeast_temp_min_c=18.0, yeast_temp_max_c=22.0)
    assert strong_ale.yeast_category == "ale"
    assert strong_ale.fermentation_temp_c == 20.0
    assert strong_ale.fermentation_days > 14
    assert strong_ale.maturation_days >= 42
    assert strong_ale.maturation_temp_c == 10.0

    kveik = bm.estimate_fermentation_maturation_schedule("Kveik", abv_pct=5.5)
    assert kveik.yeast_category == "kveik"
    assert kveik.fermentation_days == 5
    assert kveik.fermentation_temp_c == 32.0

    # [[Text]] and [[Label: Value]] opt-in Beer Profile syntax never leaks surrounding private prose
    attrs = extract_profile_attributes(
        [
            "Interne Braunotiz: 2 kg Geheimmalz. [[Besonderheit: Mit frischer Orangenschale]]",
            "Rehydrierung 25 °C [[Hefe: Feine Banane & Nelke]] und [[Unfiltriert gereift]]",
            "Duplikat [[Hefe: Feine Banane & Nelke]]",
        ]
    )
    assert len(attrs) == 3
    assert attrs[0].label == "Besonderheit" and attrs[0].value == "Mit frischer Orangenschale"
    assert attrs[1].label == "Hefe" and attrs[1].value == "Feine Banane & Nelke"
    assert attrs[2].label is None and attrs[2].value == "Unfiltriert gereift"
    assert strip_profile_syntax("Weich [[Kaltgehopft]] und rund") == "Weich Kaltgehopft und rund"


def test_decoction_parallel_vessel_metrics_and_review_checks() -> None:
    from brewkeller.services.brewing_review import run_brewing_review

    steps = [
        {"name": "Einmaischen", "step_type": "einmaischen", "temp_c": 55.0, "duration_min": 10},
        {
            "name": "Maltoserast (Dickmaische)",
            "step_type": "dekoktion",
            "temp_c": 64.0,
            "duration_min": 25,
            "decoction_form": "dickmaische",
            "decoction_rest_temp_c": 72.0,
            "decoction_rest_min": 15,
            "decoction_boil_min": 15,
        },
        {
            "name": "Verzuckerung (Override zu klein)",
            "step_type": "dekoktion",
            "temp_c": 72.0,
            "duration_min": 20,
            "decoction_form": "duennmaische",
            "decoction_boil_min": 10,
            "decoction_share_override_pct": 12.0,
        },
    ]

    schedule = bm.calculate_mash_schedule(
        steps=steps,
        total_grain_kg=4.5,
        mash_water_l=16.0,
        mash_in_target_temp_c=55.0,
        evaporation_rate_l_per_h=3.0,
    )
    first_dec = schedule[1]
    second_dec = schedule[2]

    # Parallel vessel metrics on auto decoction step
    assert first_dec.decoction_volume_l is not None and first_dec.main_mash_remaining_l is not None
    assert first_dec.main_mash_hold_temp_c == pytest.approx(55.0, abs=0.1)
    assert first_dec.main_mash_hold_min == first_dec.ramp_min
    assert first_dec.decoction_ramp_to_rest_min is not None and first_dec.decoction_ramp_to_rest_min > 0
    assert first_dec.decoction_ramp_to_boil_min is not None and first_dec.decoction_ramp_to_boil_min > 0
    assert first_dec.decoction_evaporation_l == pytest.approx(0.38, abs=0.02)
    assert first_dec.estimated_return_temp_c == pytest.approx(64.0, abs=0.2)
    # Remaining + pull equals pre-evap mash volume (16.0 + 4.5*0.67 = 19.015 L)
    assert first_dec.decoction_volume_l + first_dec.main_mash_remaining_l == pytest.approx(19.02, abs=0.05)
    # Step-level evaporation reduces subsequent mash volume
    assert first_dec.mash_volume_l < schedule[0].mash_volume_l

    # Manual override of 12% cannot raise 64 °C -> 72 °C: estimated_return_temp_c reflects reality
    assert second_dec.estimated_return_temp_c is not None
    assert second_dec.estimated_return_temp_c < 70.0

    # Volume timeline pull point must show holding temp (55 °C), not future target temp (64 °C)
    wb = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=4.5,
        mash_water_ratio_l_per_kg=3.5,
        boil_time_min=60,
        evaporation_rate_l_per_h=3.0,
        trub_loss_l=1.5,
        underlet_water_l=0.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=55.0,
    )
    timeline = bm.calculate_volume_timeline(
        water_balance=wb,
        mash_schedule=schedule,
        boil_time_min=60,
        target_volume_l=20.0,
    )
    pull_pts = [p for p in timeline if p.phase == "dekoktion_abzug"]
    assert len(pull_pts) == 2
    assert pull_pts[0].temp_c == pytest.approx(55.0, abs=0.1)
    assert pull_pts[1].temp_c == pytest.approx(64.0, abs=0.1)

    # Brewing review catches manual override temperature mismatch & thin-before-thick ordering
    swapped_steps = [
        steps[0],
        {**steps[1], "decoction_form": "duennmaische"},
        {**steps[2], "decoction_form": "dickmaische"},
    ]
    review = run_brewing_review(
        og_mode="target_og",
        ibu_mode="target_ibu",
        og_plato=12.5,
        total_ibu=28.0,
        bu_gu_ratio=0.55,
        color_ebc=10.0,
        boil_time_min=60,
        target_volume_l=20.0,
        target_co2_g_l=5.0,
        malts=[{"name": "Pilsner", "category": "Basismalz", "share_pct": 100.0, "max_share_pct": 100.0}],
        hops=[{"name": "Hallertauer", "addition_stage": "kochen", "boil_time_min": 60, "ibu_share_pct": 100.0}],
        yeasts=[{"name": "W34/70", "yeast_type": "Untergärig", "effective_units": 2.0}],
        mash_steps=swapped_steps,
        computed_mash_steps=schedule,
        mash_volume_l=19.0,
        pre_boil_volume_l=24.0,
        underlet_water_l=0.0,
        sparge_water_l=10.0,
    )
    titles = [f.title for f in review.findings]
    assert any("Dünnmaische vor Dickmaische" in t for t in titles)
    assert any("Mischtemperatur weicht ab" in t for t in titles)


def test_mash_water_ratio_recommendation_for_large_high_power_batches() -> None:
    # Small batch (20 L, 4.5 kg grain, 3.0 L/h) -> 3.5 L/kg is optimal
    small = bm.recommend_mash_water_ratio(
        total_grain_kg=4.5,
        total_water_l=28.8,
        evaporation_rate_l_per_h=3.0,
        pre_boil_volume_l=25.3,
        current_ratio_l_per_kg=3.5,
        mash_tun_volume_l=30.0,
    )
    assert small.mash_thickness_status == "optimal"
    assert 3.4 <= small.recommended_ratio_l_per_kg <= 3.7

    # Large batch with high-power burner (50 L, 11.5 kg grain, 6.5 L/h) -> 3.4 L/kg flagged as thick
    large = bm.recommend_mash_water_ratio(
        total_grain_kg=11.5,
        total_water_l=72.0,
        evaporation_rate_l_per_h=6.5,
        pre_boil_volume_l=62.0,
        current_ratio_l_per_kg=3.4,
        mash_tun_volume_l=65.0,
    )
    assert large.recommended_ratio_l_per_kg >= 3.9
    assert large.mash_thickness_status == "thick"
    assert large.evaporation_pct_per_h == pytest.approx(10.5, abs=0.2)

    # Vessel limit clamp: small mash tun prevents recommending overflow
    tight_tun = bm.recommend_mash_water_ratio(
        total_grain_kg=12.0,
        total_water_l=75.0,
        evaporation_rate_l_per_h=6.5,
        pre_boil_volume_l=62.0,
        current_ratio_l_per_kg=3.2,
        mash_tun_volume_l=48.0,
    )
    assert tight_tun.recommended_ratio_l_per_kg <= 3.2


def test_expected_pre_boil_plato_and_live_mid_boil_evaporation_corrections() -> None:
    wb = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=4.5,
        mash_water_ratio_l_per_kg=3.8,
        boil_time_min=60,
        evaporation_rate_l_per_h=3.0,
        trub_loss_l=1.5,
        underlet_water_l=0.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=63.0,
    )

    exp_pre = bm.calculate_expected_pre_boil_plato(
        target_og_plato=12.5,
        pre_boil_volume_l=wb.pre_boil_volume_l,
        post_boil_hot_volume_l=wb.post_boil_hot_volume_l,
    )
    assert 10.8 <= exp_pre <= 11.3

    # High burner power scenario: 25.3 L pre-boil, after 30 min only 22.3 L left -> real boil-off = 6.0 L/h!
    live_high = bm.calculate_brew_day_live_status(
        target_volume_l=20.0,
        target_og_plato=12.5,
        planned_grain_kg=4.5,
        water_balance=wb,
        planned_boil_time_min=60,
        planned_evaporation_rate_l_per_h=3.0,
        trub_loss_l=1.5,
        cooling_shrinkage_pct=4.0,
        actual_grain_delta_kg=0.5,
        actual_extra_mash_water_l=2.0,
        measured_pre_boil_volume_l=25.3,
        measured_pre_boil_plato=11.1,
        actual_mid_boil_min=30,
        actual_mid_boil_volume_l=22.3,
    )
    assert live_high.effective_grain_kg == pytest.approx(5.0, abs=0.01)
    assert live_high.actual_total_water_l == pytest.approx(wb.total_water_l + 2.0, abs=0.05)
    assert live_high.evaporation_source == "mid_boil"
    assert live_high.measured_evaporation_rate_l_per_h == pytest.approx(6.0, abs=0.05)
    assert live_high.status == "high_evaporation"
    assert live_high.projected_post_boil_hot_l == pytest.approx(19.3, abs=0.1)
    assert live_high.projected_og_plato is not None and live_high.projected_og_plato > 13.5
    assert live_high.recommended_top_up_water_l is not None and live_high.recommended_top_up_water_l > 2.0

    # Low evaporation scenario: 25.3 L pre-boil, after 30 min still 24.5 L -> real boil-off = 1.6 L/h
    live_low = bm.calculate_brew_day_live_status(
        target_volume_l=20.0,
        target_og_plato=12.5,
        planned_grain_kg=4.5,
        water_balance=wb,
        planned_boil_time_min=60,
        planned_evaporation_rate_l_per_h=3.5,
        trub_loss_l=1.5,
        cooling_shrinkage_pct=4.0,
        measured_pre_boil_volume_l=25.3,
        measured_pre_boil_plato=11.0,
        actual_mid_boil_min=30,
        actual_mid_boil_volume_l=24.5,
    )
    assert live_low.status == "low_evaporation"
    assert live_low.measured_evaporation_rate_l_per_h == pytest.approx(1.6, abs=0.05)
    assert live_low.recommended_boil_delta_min is not None and live_low.recommended_boil_delta_min > 15


def test_lauter_efficiency_models_decoction_boost_and_dynamic_efficiency() -> None:
    # 1. Lauter efficiency ordering across sparging methods
    eta_no = bm.calculate_lauter_efficiency(16.0, 13.0, 4.3, "no_sparge")
    eta_b1 = bm.calculate_lauter_efficiency(16.0, 13.0, 4.3, "batch_sparge_1")
    eta_b2 = bm.calculate_lauter_efficiency(16.0, 13.0, 4.3, "batch_sparge_2")
    eta_fly = bm.calculate_lauter_efficiency(16.0, 13.0, 4.3, "fly_sparge")
    assert eta_no < eta_b1 < eta_b2 < eta_fly < 1.0

    # 2. Degressive decoction bonus (thick > thin, capped at +5% relative)
    c1, f1 = bm.calculate_decoction_efficiency_factor(
        [{"step_type": "dekoktion", "decoction_form": "dickmaische"}]
    )
    c2, f2 = bm.calculate_decoction_efficiency_factor(
        [
            {"step_type": "dekoktion", "decoction_form": "dickmaische"},
            {"step_type": "dekoktion", "decoction_form": "dickmaische"},
        ]
    )
    c_thin, f_thin = bm.calculate_decoction_efficiency_factor(
        [{"step_type": "dekoktion", "decoction_form": "duennmaische"}]
    )
    c_many, f_many = bm.calculate_decoction_efficiency_factor(
        [{"step_type": "dekoktion", "decoction_form": "dickmaische"}] * 5
    )
    assert c1 == 1 and f1 == pytest.approx(1.025, abs=0.001)
    assert c2 == 2 and f2 == pytest.approx(1.037, abs=0.001)
    assert c_thin == 1 and f_thin < f1
    assert c_many == 5 and f_many == pytest.approx(1.05, abs=0.001)

    # 3. High-evaporation decoction brew boosts efficiency; high-gravity Doppelbock reduces it
    wb_dec = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=4.5,
        mash_water_ratio_l_per_kg=3.5,
        boil_time_min=90,
        evaporation_rate_l_per_h=4.5,
        trub_loss_l=1.5,
        underlet_water_l=0.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=63.0,
        decoction_evaporation_l=1.0,
    )
    dyn_dec = bm.calculate_dynamic_efficiency(
        base_efficiency_pct=65.0,
        efficiency_mode="dynamic",
        lauter_method="fly_sparge",
        target_volume_l=20.0,
        total_grain_kg=4.5,
        water_balance=wb_dec,
        grain_absorption_l_per_kg=0.96,
        trub_loss_l=1.5,
        mash_steps=[
            {"step_type": "dekoktion", "decoction_form": "dickmaische"},
            {"step_type": "dekoktion", "decoction_form": "dickmaische"},
        ],
    )
    assert dyn_dec.lauter_factor > 1.005
    assert dyn_dec.decoction_factor > 1.03
    assert dyn_dec.predicted_efficiency_pct >= 67.5
    assert dyn_dec.effective_efficiency_pct == dyn_dec.predicted_efficiency_pct

    wb_bock = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=7.8,
        mash_water_ratio_l_per_kg=3.5,
        boil_time_min=60,
        evaporation_rate_l_per_h=2.5,
        trub_loss_l=1.5,
        underlet_water_l=0.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=63.0,
    )
    dyn_bock = bm.calculate_dynamic_efficiency(
        base_efficiency_pct=65.0,
        efficiency_mode="manual",
        lauter_method="fly_sparge",
        target_volume_l=20.0,
        total_grain_kg=7.8,
        water_balance=wb_bock,
        grain_absorption_l_per_kg=0.96,
        trub_loss_l=1.5,
        mash_steps=[{"step_type": "temperatur", "temp_c": 67.0}],
    )
    assert dyn_bock.lauter_factor < 0.90
    assert dyn_bock.predicted_efficiency_pct < 60.0
    # In manual mode, effective efficiency stays at base_efficiency_pct
    assert dyn_bock.effective_efficiency_pct == 65.0


def test_mineral_acids_and_cacl2_33_solution_water_chemistry() -> None:
    base_kwargs = {
        "calcium_mg_l": 78.0,
        "magnesium_mg_l": 19.0,
        "sodium_mg_l": 14.0,
        "sulfate_mg_l": 42.0,
        "chloride_mg_l": 28.0,
        "bicarbonate_mg_l": 235.0,
        "total_water_l": 30.0,
        "mash_water_l": 15.0,
        "sparge_water_l": 15.0,
        "beer_color_ebc": 7.0,
    }

    # 1. Hydrochloric acid 9% (HCl): lowers HCO3/RA and raises Chloride (Cl-)
    wc_hcl9 = bm.calculate_water_chemistry(
        **base_kwargs,
        additions=[("salzsaeure_9", 15.0, "gesamt")],
    )
    assert bm.get_water_agent_unit("salzsaeure_9") == "ml"
    assert wc_hcl9.bicarbonate_mg_l == pytest.approx(235.0 - (15.0 * 157.1 / 30.0), abs=0.2)
    assert wc_hcl9.chloride_mg_l == pytest.approx(28.0 + (15.0 * 91.3 / 30.0), abs=0.2)
    assert wc_hcl9.sulfate_mg_l == pytest.approx(42.0, abs=0.1)
    assert wc_hcl9.residual_alkalinity_dh < wc_hcl9.base_residual_alkalinity_dh

    # 2. Sulfuric acid 10% (H2SO4): lowers HCO3/RA (2 eq/mol) and raises Sulfate (SO4--)
    wc_h2so4 = bm.calculate_water_chemistry(
        **base_kwargs,
        additions=[("schwefelsaeure_10", 15.0, "gesamt")],
    )
    assert bm.get_water_agent_unit("schwefelsaeure_10") == "ml"
    assert wc_h2so4.bicarbonate_mg_l == pytest.approx(235.0 - (15.0 * 132.6 / 30.0), abs=0.2)
    assert wc_h2so4.sulfate_mg_l == pytest.approx(42.0 + (15.0 * 104.4 / 30.0), abs=0.2)
    assert wc_h2so4.chloride_mg_l == pytest.approx(28.0, abs=0.1)

    # 3. Phosphoric acid 75% (H3PO4): neutral to Cl-/SO4--, ~1.015 eq H+/mol at mash pH ~5.4
    wc_h3po4 = bm.calculate_water_chemistry(
        **base_kwargs,
        additions=[("phosphorsaeure_75", 4.0, "gesamt")],
    )
    assert bm.get_water_agent_unit("phosphorsaeure_75") == "ml"
    assert wc_h3po4.bicarbonate_mg_l == pytest.approx(235.0 - (4.0 * 748.4 / 30.0), abs=0.2)
    assert wc_h3po4.chloride_mg_l == pytest.approx(28.0, abs=0.1)
    assert wc_h3po4.sulfate_mg_l == pytest.approx(42.0, abs=0.1)
    assert wc_h3po4.residual_alkalinity_dh < wc_h3po4.base_residual_alkalinity_dh

    # 4. CaCl2 33% liquid solution: 1.74 mL matches 1.0 g solid dihydrate (Ca & Cl)
    wc_solid = bm.calculate_water_chemistry(
        **base_kwargs,
        additions=[("calciumchlorid", 3.0, "gesamt")],
    )
    wc_liquid = bm.calculate_water_chemistry(
        **base_kwargs,
        additions=[("calciumchlorid_33", 3.0 * 1.74, "gesamt")],
    )
    assert bm.get_water_agent_unit("calciumchlorid") == "g"
    assert bm.get_water_agent_unit("calciumchlorid_33") == "ml"
    assert wc_liquid.calcium_mg_l == pytest.approx(wc_solid.calcium_mg_l, abs=0.4)
    assert wc_liquid.chloride_mg_l == pytest.approx(wc_solid.chloride_mg_l, abs=0.6)


def test_water_addition_mash_sparge_split_and_separate_ra() -> None:
    # Proportional split for gesamt: 18 L mash, 12 L sparge (30 L total) -> 60% / 40%
    m_amt, s_amt = bm.split_water_addition_amount(
        agent="salzsaeure_9",
        effective_amount=10.0,
        target_water="gesamt",
        mash_water_l=18.0,
        sparge_water_l=12.0,
        total_water_l=30.0,
    )
    assert m_amt == pytest.approx(6.0, abs=0.01)
    assert s_amt == pytest.approx(4.0, abs=0.01)

    # Acidulated malt MUST stay 100% in mash water, never sparge water
    m_sm, s_sm = bm.split_water_addition_amount(
        agent="sauermalz",
        effective_amount=150.0,
        target_water="gesamt",
        mash_water_l=18.0,
        sparge_water_l=12.0,
        total_water_l=30.0,
    )
    assert m_sm == pytest.approx(150.0, abs=0.01)
    assert s_sm == 0.0

    # Acidifying only Hauptguss drops mash RA/pH while sparge RA stays at base RA
    wc_mash_only = bm.calculate_water_chemistry(
        calcium_mg_l=78.0,
        magnesium_mg_l=19.0,
        sodium_mg_l=14.0,
        sulfate_mg_l=42.0,
        chloride_mg_l=28.0,
        bicarbonate_mg_l=235.0,
        additions=[("milchsaeure_80", 4.0, "hauptguss")],
        total_water_l=30.0,
        mash_water_l=15.0,
        sparge_water_l=15.0,
        beer_color_ebc=7.0,
    )
    assert wc_mash_only.residual_alkalinity_dh < wc_mash_only.base_residual_alkalinity_dh - 5.0
    assert wc_mash_only.sparge_residual_alkalinity_dh == pytest.approx(
        wc_mash_only.base_residual_alkalinity_dh, abs=0.05
    )

    # Acidifying only Nachguss leaves mash RA unchanged and lowers sparge RA accurately (no double dilution)
    wc_sparge_only = bm.calculate_water_chemistry(
        calcium_mg_l=78.0,
        magnesium_mg_l=19.0,
        sodium_mg_l=14.0,
        sulfate_mg_l=42.0,
        chloride_mg_l=28.0,
        bicarbonate_mg_l=235.0,
        additions=[("salzsaeure_9", 10.0, "nachguss")],
        total_water_l=30.0,
        mash_water_l=15.0,
        sparge_water_l=15.0,
        beer_color_ebc=7.0,
    )
    assert wc_sparge_only.residual_alkalinity_dh == pytest.approx(
        wc_sparge_only.base_residual_alkalinity_dh, abs=0.05
    )
    assert wc_sparge_only.sparge_residual_alkalinity_dh is not None
    expected_sparge_drop_dh = (10.0 * 157.1 / 15.0) / 21.75
    assert wc_sparge_only.sparge_residual_alkalinity_dh == pytest.approx(
        wc_sparge_only.base_residual_alkalinity_dh - expected_sparge_drop_dh, abs=0.1
    )
    assert wc_sparge_only.chloride_mg_l == pytest.approx(28.0 + (10.0 * 91.3 / 30.0), abs=0.2)


def test_sparge_water_correction_and_pre_boil_plato_with_late_sugar() -> None:
    wb_base = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=4.5,
        mash_water_ratio_l_per_kg=3.5,
        boil_time_min=60,
        evaporation_rate_l_per_h=3.0,
        trub_loss_l=1.5,
        underlet_water_l=0.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=63.0,
    )
    wb_plus2 = bm.calculate_water_balance(
        target_volume_l=20.0,
        total_grain_kg=4.5,
        mash_water_ratio_l_per_kg=3.5,
        boil_time_min=60,
        evaporation_rate_l_per_h=3.0,
        trub_loss_l=1.5,
        underlet_water_l=0.0,
        grain_absorption_l_per_kg=0.96,
        cooling_shrinkage_pct=4.0,
        grain_temp_c=20.0,
        mash_in_target_temp_c=63.0,
        sparge_water_correction_l=2.0,
    )
    # +2 L sparge offset adds +2 L to prepared sparge & total water without altering pre-boil volume
    assert wb_plus2.sparge_water_correction_l == 2.0
    assert wb_plus2.sparge_water_l == pytest.approx(wb_base.sparge_water_l + 2.0, abs=0.01)
    assert wb_plus2.total_water_l == pytest.approx(wb_base.total_water_l + 2.0, abs=0.01)
    assert wb_plus2.pre_boil_volume_l == wb_base.pre_boil_volume_l
    assert wb_plus2.post_boil_hot_volume_l == wb_base.post_boil_hot_volume_l

    # Dynamic efficiency must not be artificially inflated by HLT/lauter deadspace reserve
    dyn_base = bm.calculate_dynamic_efficiency(
        base_efficiency_pct=65.0,
        efficiency_mode="dynamic",
        lauter_method="fly_sparge",
        target_volume_l=20.0,
        total_grain_kg=4.5,
        water_balance=wb_base,
        grain_absorption_l_per_kg=0.96,
        trub_loss_l=1.5,
        mash_steps=[{"step_type": "temperatur", "temp_c": 67.0}],
    )
    dyn_plus2 = bm.calculate_dynamic_efficiency(
        base_efficiency_pct=65.0,
        efficiency_mode="dynamic",
        lauter_method="fly_sparge",
        target_volume_l=20.0,
        total_grain_kg=4.5,
        water_balance=wb_plus2,
        grain_absorption_l_per_kg=0.96,
        trub_loss_l=1.5,
        mash_steps=[{"step_type": "temperatur", "temp_c": 67.0}],
    )
    assert dyn_plus2.predicted_efficiency_pct == dyn_base.predicted_efficiency_pct

    # Pre-boil Plato excludes sugars added during boil/fermentation
    pre_no_sugar = bm.calculate_expected_pre_boil_plato(
        target_og_plato=16.0,
        pre_boil_volume_l=wb_base.pre_boil_volume_l,
        post_boil_hot_volume_l=wb_base.post_boil_hot_volume_l,
        target_volume_l=20.0,
        post_lauter_sugar_extract_kg=0.0,
    )
    pre_with_boil_sugar = bm.calculate_expected_pre_boil_plato(
        target_og_plato=16.0,
        pre_boil_volume_l=wb_base.pre_boil_volume_l,
        post_boil_hot_volume_l=wb_base.post_boil_hot_volume_l,
        target_volume_l=20.0,
        post_lauter_sugar_extract_kg=0.5,  # 500 g candi sugar added in kettle
    )
    assert pre_with_boil_sugar < pre_no_sugar - 1.5
    assert pre_with_boil_sugar > 10.0


def test_shelf_life_guideline_and_brew_window_calculation() -> None:
    from datetime import date

    # 1. Shelf-life guidelines vary by yeast style, ABV, and dry hopping
    lager = bm.estimate_fermentation_maturation_schedule("Untergärig", abv_pct=5.0)
    bock = bm.estimate_fermentation_maturation_schedule("Untergärig", abv_pct=7.8)
    wheat = bm.estimate_fermentation_maturation_schedule("Weizen", abv_pct=5.2)
    ipa_dry = bm.estimate_fermentation_maturation_schedule("Obergärig", abv_pct=6.5, dry_hop_g_per_l=5.0)
    dipa_dry = bm.estimate_fermentation_maturation_schedule("Obergärig", abv_pct=8.2, dry_hop_g_per_l=5.0)
    sour = bm.estimate_fermentation_maturation_schedule("Sauerbier", abv_pct=5.5, dry_hop_g_per_l=3.0)

    assert lager.shelf_life_weeks == 16
    assert bock.shelf_life_weeks == 36
    assert wheat.shelf_life_weeks == 8
    assert ipa_dry.shelf_life_weeks == 6
    assert dipa_dry.shelf_life_weeks == 8
    assert sour.shelf_life_weeks == 52

    # 2. Brew window statuses & brew fit checks
    event_day = date(2027, 6, 1)
    # 8 weeks lead -> latest = 2027-04-06; 8 weeks freshness -> earliest = 2027-02-09
    w_sched = bm.calculate_brew_window(event_day, 8, 8, today=date(2027, 1, 1))
    assert w_sched.latest_brew_date == date(2027, 4, 6)
    assert w_sched.earliest_brew_date == date(2027, 2, 9)
    assert w_sched.window_status == "scheduled"
    assert w_sched.reminder_active is False

    w_upcoming = bm.calculate_brew_window(event_day, 8, 8, today=date(2027, 2, 1))
    assert w_upcoming.window_status == "upcoming"
    assert w_upcoming.reminder_active is True

    w_open = bm.calculate_brew_window(event_day, 8, 8, today=date(2027, 3, 1))
    assert w_open.window_status == "in_window"
    assert w_open.reminder_active is True

    w_overdue = bm.calculate_brew_window(event_day, 8, 8, today=date(2027, 4, 20))
    assert w_overdue.window_status == "overdue"
    assert w_overdue.reminder_active is True

    w_past = bm.calculate_brew_window(event_day, 8, 8, today=date(2027, 6, 10))
    assert w_past.window_status == "past"
    assert w_past.reminder_active is False

    # Linked brew fit checks: too_early, on_track, too_late
    w_early = bm.calculate_brew_window(
        event_day, 8, 8, today=date(2027, 3, 1), linked_brew_date=date(2027, 1, 20), linked_brew_started=True
    )
    assert w_early.window_status == "done"
    assert w_early.reminder_active is False
    assert w_early.brew_fit_status == "too_early"
    assert w_early.brew_fit_delta_days == 20

    w_track = bm.calculate_brew_window(
        event_day, 8, 8, today=date(2027, 3, 1), linked_brew_date=date(2027, 3, 15), linked_brew_started=True
    )
    assert w_track.brew_fit_status == "on_track"
    assert w_track.brew_fit_delta_days == 0

    w_late = bm.calculate_brew_window(
        event_day, 8, 8, today=date(2027, 4, 20), linked_brew_date=date(2027, 4, 16), linked_brew_started=True
    )
    assert w_late.brew_fit_status == "too_late"
    assert w_late.brew_fit_delta_days == 10



