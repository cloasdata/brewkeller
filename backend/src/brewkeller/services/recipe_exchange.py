"""Recipe interchange converters for BeerXML 1.0 and MaischeMalzundMehr (MMuM) JSON.

Uses only Python standard library XML/JSON primitives with explicit XXE and entity-expansion
protection so it works identically in Docker, Linux VPS, and Windows Portable builds.
"""

from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
from datetime import date
from typing import Any, Literal

from brewkeller.models import Recipe
from brewkeller.services import brewing_math as bm
from brewkeller.services.calculation_service import compute_calculations

RecipeExchangeFormat = Literal["auto", "brewkeller", "mmum", "beerxml"]

MAX_RECIPE_FILE_BYTES = 2_000_000
_UNSAFE_XML_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_NUM_EXTRACT_RE = re.compile(r"-?\d{1,12}(?:[.,]\d{1,6})?")


def _reject_non_finite_json(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant is not allowed: {token}")


def _parse_float(value: Any, default: float | None = None) -> float | None:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        try:
            fval = float(value)
        except OverflowError:
            return default
        return fval if math.isfinite(fval) else default
    text = str(value).strip()[:64]
    if not text:
        return default
    if text.lower() in ("nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"):
        return default
    match = _NUM_EXTRACT_RE.search(text)
    if not match:
        return default
    raw = match.group(0).replace(",", ".")
    try:
        fval = float(raw)
    except (ValueError, OverflowError):
        return default
    return fval if math.isfinite(fval) else default


def _parse_int(value: Any, default: int | None = None) -> int | None:
    val = _parse_float(value, None)
    if val is None or not math.isfinite(val) or abs(val) > 10_000_000:
        return default
    return round(val)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9äöüß]+", "-", (name or "rezept").lower()).strip("-")
    return slug or "rezept"


def _xml_text(parent: ET.Element, tag: str, default: str = "") -> str:
    for child in parent:
        if child.tag.upper() == tag.upper():
            return (child.text or "").strip()
    return default


def _xml_child(parent: ET.Element, tag: str) -> ET.Element | None:
    for child in parent:
        if child.tag.upper() == tag.upper():
            return child
    return None


def _add_el(parent: ET.Element, tag: str, value: Any) -> ET.Element:
    el = ET.SubElement(parent, tag)
    if value is not None:
        el.text = str(value)
    return el


def _sg_to_plato_safe(sg: float | None, fallback: float = 12.5) -> float:
    if sg is None:
        return fallback
    # Some exports already store °P instead of SG
    if sg > 2.0:
        return round(sg, 2)
    if sg <= 1.0:
        return fallback
    return round(bm.sg_to_plato(sg), 2)


# ---------------------------------------------------------------------------
# 1. BeerXML 1.0 Export & Import
# ---------------------------------------------------------------------------


def export_recipe_beerxml(recipe: Recipe) -> str:
    """Export a BrewKeller recipe as a standards-compliant BeerXML 1.0 document."""
    calc = compute_calculations(recipe)

    root = ET.Element("RECIPES")
    rec_el = ET.SubElement(root, "RECIPE")

    eff_pct = (
        calc.efficiency_model.effective_efficiency_pct
        if calc.efficiency_model is not None
        else recipe.mash_efficiency_pct
    )

    _add_el(rec_el, "NAME", recipe.name)
    _add_el(rec_el, "VERSION", 1)
    _add_el(rec_el, "TYPE", "All Grain")
    _add_el(rec_el, "BREWER", "BrewKeller")
    _add_el(rec_el, "BATCH_SIZE", f"{recipe.target_volume_l:.2f}")
    _add_el(rec_el, "BOIL_SIZE", f"{calc.water_balance.pre_boil_volume_l:.2f}")
    _add_el(rec_el, "BOIL_TIME", str(recipe.boil_time_min))
    _add_el(rec_el, "EFFICIENCY", f"{eff_pct:.1f}")
    _add_el(rec_el, "OG", f"{bm.plato_to_sg(calc.og_plato):.4f}")
    _add_el(rec_el, "FG", f"{bm.plato_to_sg(calc.expected_fg_plato):.4f}")
    _add_el(rec_el, "IBU", f"{calc.total_ibu:.1f}")
    _add_el(rec_el, "COLOR", f"{calc.color_ebc / 1.97:.1f}")
    _add_el(rec_el, "ABV", f"{calc.expected_abv_pct:.2f}")
    _add_el(rec_el, "CARBONATION", f"{recipe.target_co2_g_l / 1.96:.2f}")
    if recipe.fermentation_days is not None:
        _add_el(rec_el, "PRIMARY_AGE", str(recipe.fermentation_days))
    if recipe.fermentation_temp_c is not None:
        _add_el(rec_el, "PRIMARY_TEMP", f"{recipe.fermentation_temp_c:.1f}")
    if recipe.maturation_days is not None:
        _add_el(rec_el, "SECONDARY_AGE", str(recipe.maturation_days))
    if recipe.maturation_temp_c is not None:
        _add_el(rec_el, "SECONDARY_TEMP", f"{recipe.maturation_temp_c:.1f}")
    combined_notes = "\n\n".join(p for p in (recipe.description.strip(), recipe.notes.strip()) if p)
    _add_el(rec_el, "NOTES", combined_notes)

    style_el = ET.SubElement(rec_el, "STYLE")
    _add_el(style_el, "NAME", recipe.style or "Custom")
    _add_el(style_el, "VERSION", 1)
    _add_el(style_el, "CATEGORY", recipe.style or "Custom")
    _add_el(style_el, "CATEGORY_NUMBER", "1")
    _add_el(style_el, "STYLE_LETTER", "A")
    _add_el(style_el, "STYLE_GUIDE", "BJCP")
    _add_el(style_el, "TYPE", "Ale")

    # Hops
    hops_el = ET.SubElement(rec_el, "HOPS")
    hop_calc_by_id = {item.id: item.amount_g for item in calc.hops if item.id is not None}
    stage_to_use = {
        "vorderwuerze": "First Wort",
        "kochen": "Boil",
        "whirlpool": "Aroma",
        "stopfen": "Dry Hop",
    }
    for h in recipe.hops:
        amt_g = hop_calc_by_id.get(h.id, h.amount_g)
        hop_el = ET.SubElement(hops_el, "HOP")
        _add_el(hop_el, "NAME", h.name)
        _add_el(hop_el, "VERSION", 1)
        _add_el(hop_el, "ALPHA", f"{h.alpha_acid_pct:.2f}")
        _add_el(hop_el, "AMOUNT", f"{amt_g / 1000.0:.4f}")
        _add_el(hop_el, "USE", stage_to_use.get(h.addition_stage, "Boil"))
        if h.addition_stage == "stopfen":
            time_val = (h.dry_hop_days or 5) * 1440
        else:
            time_val = h.boil_time_min
        _add_el(hop_el, "TIME", str(time_val))
        _add_el(hop_el, "FORM", "Leaf" if "dolde" in h.hop_form.lower() else "Pellet")
        _add_el(hop_el, "NOTES", h.aroma_notes)

    # Fermentables (Malts)
    ferm_el = ET.SubElement(rec_el, "FERMENTABLES")
    malt_calc_by_id = {item.id: item.amount_kg for item in calc.malts if item.id is not None}
    for m in recipe.malts:
        amt_kg = malt_calc_by_id.get(m.id, m.amount_kg)
        f_el = ET.SubElement(ferm_el, "FERMENTABLE")
        _add_el(f_el, "NAME", m.name)
        _add_el(f_el, "VERSION", 1)
        f_type = "Adjunct" if m.category.lower() == "rohfrucht" else "Grain"
        _add_el(f_el, "TYPE", f_type)
        _add_el(f_el, "AMOUNT", f"{amt_kg:.3f}")
        _add_el(f_el, "YIELD", f"{m.extract_potential_pct:.1f}")
        _add_el(f_el, "COLOR", f"{m.color_ebc / 1.97:.1f}")
        _add_el(f_el, "MAX_IN_BATCH", f"{m.max_share_pct:.1f}")

    # Miscs
    miscs_el = ET.SubElement(rec_el, "MISCS")
    misc_calc_by_id = {item.id: item.effective_amount for item in calc.miscs if item.id is not None}
    misc_stage_to_use = {
        "maischen": "Mash",
        "kochen": "Boil",
        "whirlpool": "Boil",
        "gaerung": "Primary",
        "abfuellung": "Bottling",
    }
    misc_cat_to_type = {
        "gewürz": "Spice",
        "klärmittel": "Fining",
        "frucht": "Flavor",
        "zucker/honig": "Other",
    }
    for mi in recipe.miscs:
        amt = misc_calc_by_id.get(mi.id, mi.amount)
        unit_l = mi.unit.lower()
        if unit_l == "g":
            xml_amt, is_weight = amt / 1000.0, "TRUE"
        elif unit_l == "kg":
            xml_amt, is_weight = amt, "TRUE"
        elif unit_l == "ml":
            xml_amt, is_weight = amt / 1000.0, "FALSE"
        elif unit_l in ("l", "liter"):
            xml_amt, is_weight = amt, "FALSE"
        else:
            xml_amt, is_weight = amt, "FALSE"
        m_el = ET.SubElement(miscs_el, "MISC")
        _add_el(m_el, "NAME", mi.name)
        _add_el(m_el, "VERSION", 1)
        _add_el(m_el, "TYPE", misc_cat_to_type.get(mi.category.lower(), "Other"))
        _add_el(m_el, "USE", misc_stage_to_use.get(mi.addition_stage, "Boil"))
        _add_el(m_el, "TIME", str(mi.addition_time_min))
        _add_el(m_el, "AMOUNT", f"{xml_amt:.4f}")
        _add_el(m_el, "AMOUNT_IS_WEIGHT", is_weight)
        _add_el(m_el, "NOTES", mi.notes)

    # Yeasts
    yeasts_el = ET.SubElement(rec_el, "YEASTS")
    yeast_calc_by_id = {item.id: item.effective_units for item in calc.yeasts if item.id is not None}
    for y in recipe.yeasts:
        units = yeast_calc_by_id.get(y.id, y.units)
        y_el = ET.SubElement(yeasts_el, "YEAST")
        _add_el(y_el, "NAME", y.name)
        _add_el(y_el, "VERSION", 1)
        yt_lower = y.yeast_type.lower()
        xml_ytype = "Lager" if "unter" in yt_lower else ("Wheat" if "weizen" in yt_lower else "Ale")
        _add_el(y_el, "TYPE", xml_ytype)
        _add_el(y_el, "FORM", "Liquid" if "flüss" in y.yeast_form.lower() else "Dry")
        _add_el(y_el, "AMOUNT", f"{units:.2f}")
        _add_el(y_el, "ATTENUATION", f"{y.attenuation_pct:.1f}")
        _add_el(y_el, "NOTES", y.notes or y.aroma_profile)

    # Mash profile
    mash_el = ET.SubElement(rec_el, "MASH")
    _add_el(mash_el, "NAME", f"{recipe.name} Mash")
    _add_el(mash_el, "VERSION", 1)
    _add_el(mash_el, "GRAIN_TEMP", f"{recipe.grain_temp_c:.1f}")
    steps_el = ET.SubElement(mash_el, "MASH_STEPS")
    step_type_map = {
        "einmaischen": "Infusion",
        "infusion": "Infusion",
        "temperatur": "Temperature",
        "dekoktion": "Decoction",
    }
    for idx, step in enumerate(recipe.mash_steps):
        s_el = ET.SubElement(steps_el, "MASH_STEP")
        _add_el(s_el, "NAME", step.name)
        _add_el(s_el, "VERSION", 1)
        _add_el(s_el, "TYPE", step_type_map.get(step.step_type, "Temperature"))
        _add_el(s_el, "STEP_TEMP", f"{step.temp_c:.1f}")
        _add_el(s_el, "STEP_TIME", str(step.duration_min))
        if idx == 0 and calc.water_balance.mash_water_l > 0:
            _add_el(s_el, "INFUSE_AMOUNT", f"{calc.water_balance.mash_water_l:.2f}")
        elif step.infusion_water_l_override:
            _add_el(s_el, "INFUSE_AMOUNT", f"{step.infusion_water_l_override:.2f}")
        if step.notes:
            _add_el(s_el, "DESCRIPTION", step.notes)

    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def parse_beerxml_to_recipe_dict(xml_text: str) -> dict[str, Any]:
    """Parse a BeerXML 1.0 document into a BrewKeller recipe import dictionary."""
    if len(xml_text.encode("utf-8")) > MAX_RECIPE_FILE_BYTES:
        raise ValueError("BeerXML file exceeds the 2 MB size limit.")
    if _UNSAFE_XML_RE.search(xml_text):
        raise ValueError("BeerXML file contains forbidden DOCTYPE or ENTITY declarations.")

    try:
        root = ET.fromstring(xml_text.lstrip("\ufeff").strip())  # noqa: S314 - size & DOCTYPE/ENTITY checked above
    except ET.ParseError as exc:
        raise ValueError("Invalid BeerXML syntax.") from exc

    recipe_el: ET.Element | None
    if root.tag.upper() == "RECIPE":
        recipe_el = root
    else:
        recipe_el = _xml_child(root, "RECIPE")
    if recipe_el is None:
        raise ValueError("No <RECIPE> element found in BeerXML document.")

    name = _xml_text(recipe_el, "NAME")
    if not name:
        raise ValueError("BeerXML recipe is missing a <NAME> element.")

    style_el = _xml_child(recipe_el, "STYLE")
    style = _xml_text(style_el, "NAME") if style_el is not None else ""

    batch_size_l = max(1.0, _parse_float(_xml_text(recipe_el, "BATCH_SIZE"), 20.0) or 20.0)
    boil_time_min = max(0, _parse_int(_xml_text(recipe_el, "BOIL_TIME"), 60) or 60)
    efficiency_pct = _parse_float(_xml_text(recipe_el, "EFFICIENCY"), 65.0) or 65.0
    efficiency_pct = min(95.0, max(20.0, efficiency_pct))

    og_sg = _parse_float(_xml_text(recipe_el, "OG"))
    target_og_plato = _sg_to_plato_safe(og_sg, 12.5)
    target_ibu = _parse_float(_xml_text(recipe_el, "IBU"), 28.0) or 28.0

    carb_vol = _parse_float(_xml_text(recipe_el, "CARBONATION"))
    target_co2_g_l = round(carb_vol * 1.96, 2) if carb_vol and carb_vol > 0 else 5.0

    ferm_days = _parse_int(_xml_text(recipe_el, "PRIMARY_AGE"))
    ferm_temp = _parse_float(_xml_text(recipe_el, "PRIMARY_TEMP"))
    mat_days = _parse_int(_xml_text(recipe_el, "SECONDARY_AGE"))
    mat_temp = _parse_float(_xml_text(recipe_el, "SECONDARY_TEMP"))
    notes = _xml_text(recipe_el, "NOTES")

    # Fermentables
    malts: list[dict[str, Any]] = []
    ferm_parent = _xml_child(recipe_el, "FERMENTABLES")
    if ferm_parent is not None:
        raw_malts: list[dict[str, Any]] = []
        for f_el in ferm_parent:
            if f_el.tag.upper() != "FERMENTABLE":
                continue
            f_name = _xml_text(f_el, "NAME") or "Malz"
            f_type = _xml_text(f_el, "TYPE", "Grain").lower()
            amt_kg = max(0.0, _parse_float(_xml_text(f_el, "AMOUNT"), 0.0) or 0.0)
            srm = _parse_float(_xml_text(f_el, "COLOR"), 2.0) or 2.0
            ebc = round(max(0.0, srm * 1.97), 1)
            yield_pct = _parse_float(_xml_text(f_el, "YIELD"), 80.0) or 80.0
            max_share = _parse_float(_xml_text(f_el, "MAX_IN_BATCH"), 100.0) or 100.0
            if f_type == "adjunct":
                category = "Rohfrucht"
            elif ebc >= 250:
                category = "Röstmalz"
            elif ebc >= 25:
                category = "Karamellmalz"
            else:
                category = "Basismalz"
            raw_malts.append(
                {
                    "name": f_name,
                    "category": category,
                    "amount_kg": round(amt_kg, 3),
                    "color_ebc": ebc,
                    "extract_potential_pct": min(100.0, max(10.0, yield_pct)),
                    "max_share_pct": min(100.0, max(1.0, max_share)),
                }
            )
        total_kg = sum(m["amount_kg"] for m in raw_malts)
        for m in raw_malts:
            m["share_pct"] = round((m["amount_kg"] / total_kg) * 100.0, 2) if total_kg > 0 else 100.0
        malts = raw_malts

    # Hops
    hops: list[dict[str, Any]] = []
    hops_parent = _xml_child(recipe_el, "HOPS")
    if hops_parent is not None:
        for h_el in hops_parent:
            if h_el.tag.upper() != "HOP":
                continue
            h_name = _xml_text(h_el, "NAME") or "Hopfen"
            alpha = _parse_float(_xml_text(h_el, "ALPHA"), 6.0) or 6.0
            amt_kg = max(0.0, _parse_float(_xml_text(h_el, "AMOUNT"), 0.02) or 0.02)
            amt_g = round(amt_kg * 1000.0, 1)
            use_raw = _xml_text(h_el, "USE", "Boil").lower()
            raw_time = _parse_float(_xml_text(h_el, "TIME"), 60.0) or 0.0
            dry_hop_days: int | None = None
            whirlpool_temp: float | None = 80.0
            if "first" in use_raw or "mash" in use_raw:
                stage = "vorderwuerze"
                btime = round(raw_time) or boil_time_min
            elif "dry" in use_raw:
                stage = "stopfen"
                btime = 0
                dry_hop_days = max(1, round(raw_time / 1440.0)) if raw_time >= 1440 else max(1, round(raw_time) or 5)
            elif "aroma" in use_raw or "whirlpool" in use_raw:
                stage = "whirlpool"
                btime = max(0, round(raw_time))
            else:
                stage = "kochen"
                btime = max(0, round(raw_time))
            form_raw = _xml_text(h_el, "FORM", "Pellet").lower()
            hop_form = "Dolden" if ("leaf" in form_raw or "whole" in form_raw) else "Pellets"
            hops.append(
                {
                    "name": h_name,
                    "alpha_acid_pct": round(min(35.0, max(0.0, alpha)), 2),
                    "hop_form": hop_form,
                    "amount_g": amt_g,
                    "ibu_share_pct": 0.0,
                    "dosage_g_per_l": round(amt_g / batch_size_l, 2),
                    "use_ratio_dosage": False,
                    "boil_time_min": btime,
                    "whirlpool_temp_c": whirlpool_temp if stage == "whirlpool" else None,
                    "addition_stage": stage,
                    "dry_hop_days": dry_hop_days,
                    "aroma_notes": _xml_text(h_el, "NOTES")[:240],
                }
            )
        boil_hops = [h for h in hops if h["addition_stage"] != "stopfen"]
        if boil_hops:
            share = round(100.0 / len(boil_hops), 1)
            for h in boil_hops:
                h["ibu_share_pct"] = share

    # Yeasts
    yeasts: list[dict[str, Any]] = []
    yeasts_parent = _xml_child(recipe_el, "YEASTS")
    if yeasts_parent is not None:
        for y_el in yeasts_parent:
            if y_el.tag.upper() != "YEAST":
                continue
            y_name = _xml_text(y_el, "NAME") or "Hefe"
            y_type_raw = _xml_text(y_el, "TYPE", "Ale").lower()
            if "lager" in y_type_raw:
                y_type = "Untergärig"
            elif "wheat" in y_type_raw:
                y_type = "Weizen"
            else:
                y_type = "Obergärig"
            y_form_raw = _xml_text(y_el, "FORM", "Dry").lower()
            y_form = "Flüssig" if "liquid" in y_form_raw else "Trocken"
            att = _parse_float(_xml_text(y_el, "ATTENUATION"), 78.0) or 78.0
            yeasts.append(
                {
                    "name": y_name,
                    "yeast_type": y_type,
                    "yeast_form": y_form,
                    "attenuation_pct": round(min(100.0, max(30.0, att)), 1),
                    "units": 1.0,
                    "units_per_20l": 1.0,
                    "use_ratio_dosage": True,
                    "notes": _xml_text(y_el, "NOTES"),
                }
            )

    # Miscs
    miscs: list[dict[str, Any]] = []
    miscs_parent = _xml_child(recipe_el, "MISCS")
    if miscs_parent is not None:
        for m_el in miscs_parent:
            if m_el.tag.upper() != "MISC":
                continue
            m_name = _xml_text(m_el, "NAME") or "Zutat"
            m_type_raw = _xml_text(m_el, "TYPE", "Other").lower()
            cat_map = {
                "spice": "Gewürz",
                "fining": "Klärmittel",
                "flavor": "Frucht",
            }
            m_use_raw = _xml_text(m_el, "USE", "Boil").lower()
            if "mash" in m_use_raw:
                m_stage = "maischen"
            elif "bottl" in m_use_raw:
                m_stage = "abfuellung"
            elif "prim" in m_use_raw or "sec" in m_use_raw:
                m_stage = "gaerung"
            else:
                m_stage = "kochen"
            is_weight = _xml_text(m_el, "AMOUNT_IS_WEIGHT", "TRUE").upper() == "TRUE"
            raw_amt = max(0.0, _parse_float(_xml_text(m_el, "AMOUNT"), 0.0) or 0.0)
            if is_weight:
                unit, amt = ("g", round(raw_amt * 1000.0, 1)) if raw_amt < 1.0 else ("kg", round(raw_amt, 3))
            else:
                unit, amt = ("ml", round(raw_amt * 1000.0, 1)) if raw_amt < 1.0 else ("L", round(raw_amt, 3))
            miscs.append(
                {
                    "name": m_name,
                    "category": cat_map.get(m_type_raw, "Sonstiges"),
                    "unit": unit,
                    "amount": amt,
                    "amount_per_l": round(amt / batch_size_l, 3),
                    "use_ratio_dosage": False,
                    "addition_stage": m_stage,
                    "addition_time_min": max(0, _parse_int(_xml_text(m_el, "TIME"), 10) or 0),
                    "notes": _xml_text(m_el, "NOTES"),
                }
            )

    # Mash steps
    mash_steps: list[dict[str, Any]] = []
    grain_temp_c = 20.0
    mash_in_target = 57.0
    mash_el = _xml_child(recipe_el, "MASH")
    if mash_el is not None:
        grain_temp_c = _parse_float(_xml_text(mash_el, "GRAIN_TEMP"), 20.0) or 20.0
        steps_parent = _xml_child(mash_el, "MASH_STEPS")
        if steps_parent is not None:
            for idx, s_el in enumerate(steps_parent):
                if s_el.tag.upper() != "MASH_STEP":
                    continue
                s_name = _xml_text(s_el, "NAME") or f"Rast {idx + 1}"
                s_type_raw = _xml_text(s_el, "TYPE", "Temperature").lower()
                s_temp = _parse_float(_xml_text(s_el, "STEP_TEMP"), 63.0) or 63.0
                s_time = max(0, _parse_int(_xml_text(s_el, "STEP_TIME"), 30) or 0)
                if idx == 0:
                    step_type = "einmaischen" if s_time == 0 else ("infusion" if "infus" in s_type_raw else "temperatur")
                    mash_in_target = s_temp
                elif "decoc" in s_type_raw:
                    step_type = "dekoktion"
                elif "infus" in s_type_raw:
                    step_type = "infusion"
                else:
                    step_type = "temperatur"
                mash_steps.append(
                    {
                        "name": s_name,
                        "step_type": step_type,
                        "temp_c": round(s_temp, 1),
                        "duration_min": s_time,
                        "infusion_water_l_override": _parse_float(_xml_text(s_el, "INFUSE_AMOUNT")),
                        "notes": _xml_text(s_el, "DESCRIPTION"),
                    }
                )

    has_malt_weights = any(m["amount_kg"] > 0 for m in malts)
    has_hop_weights = any(h["amount_g"] > 0 for h in hops)

    return {
        "name": name,
        "style": style,
        "version": "1.0",
        "description": f"Importiert aus BeerXML ({style})" if style else "Importiert aus BeerXML",
        "notes": notes,
        "target_volume_l": round(batch_size_l, 1),
        "og_mode": "free_grain" if has_malt_weights else "target_og",
        "target_og_plato": target_og_plato,
        "ibu_mode": "grams" if has_hop_weights else "target_ibu",
        "target_ibu": round(target_ibu, 1),
        "boil_time_min": boil_time_min,
        "mash_efficiency_pct": round(efficiency_pct, 1),
        "target_co2_g_l": target_co2_g_l,
        "fermentation_days": ferm_days,
        "fermentation_temp_c": ferm_temp,
        "maturation_days": mat_days,
        "maturation_temp_c": mat_temp,
        "grain_temp_c": round(grain_temp_c, 1),
        "mash_in_target_temp_c": round(mash_in_target, 1),
        "malts": malts,
        "hops": hops,
        "yeasts": yeasts,
        "miscs": miscs,
        "mash_steps": mash_steps,
    }


# ---------------------------------------------------------------------------
# 2. MaischeMalzundMehr (MMuM) JSON Export & Import
# ---------------------------------------------------------------------------


def export_recipe_mmum(recipe: Recipe) -> dict[str, Any]:
    """Export a BrewKeller recipe as a MaischeMalzundMehr (MMuM) JSON document."""
    calc = compute_calculations(recipe)

    eff_pct = (
        calc.efficiency_model.effective_efficiency_pct
        if calc.efficiency_model is not None
        else recipe.mash_efficiency_pct
    )

    doc: dict[str, Any] = {
        "Rezeptquelle": "BrewKeller",
        "Name": recipe.name,
        "Sorte": recipe.style or "",
        "Datum": date.today().strftime("%d.%m.%Y"),
        "Autor": "BrewKeller",
        "Kurzbeschreibung": recipe.description or "",
        "Anmerkung_Autor": recipe.notes or "",
        "Ausschlagswuerze": round(recipe.target_volume_l, 1),
        "Sudhausausbeute": round(eff_pct, 1),
        "Stammwuerze": round(calc.og_plato, 1),
        "Bittere": round(calc.total_ibu, 0),
        "Farbe": round(calc.color_ebc, 1),
        "Alkohol": round(calc.expected_abv_pct, 1),
        "Karbonisierung": round(recipe.target_co2_g_l, 1),
        "Kochzeit_Wuerze": recipe.boil_time_min,
        "Maischform": (
            "dekoktion"
            if any(s.step_type == "dekoktion" for s in recipe.mash_steps)
            else "infusion"
        ),
        "Infusion_Hauptguss": round(calc.water_balance.mash_water_l, 1),
        "Nachguss": round(calc.water_balance.sparge_water_l, 1),
        "Infusion_Einmaischtemperatur": round(recipe.mash_in_target_temp_c, 1),
    }

    # Malts (Malz1, Malz1_Menge, Malz1_Einheit)
    malt_calc_by_id = {item.id: item.amount_kg for item in calc.malts if item.id is not None}
    for idx, m in enumerate(recipe.malts, start=1):
        amt_kg = round(malt_calc_by_id.get(m.id, m.amount_kg), 3)
        doc[f"Malz{idx}"] = m.name
        doc[f"Malz{idx}_Menge"] = amt_kg
        doc[f"Malz{idx}_Einheit"] = "kg"

    # Mash rests (Infusion_Rasttemperatur1, Infusion_Rastzeit1, ..., Abmaischtemperatur)
    rest_idx = 0
    for step in recipe.mash_steps:
        if step.step_type == "einmaischen" and step.duration_min == 0:
            doc["Infusion_Einmaischtemperatur"] = round(step.temp_c, 1)
            continue
        rest_idx += 1
        doc[f"Infusion_Rasttemperatur{rest_idx}"] = round(step.temp_c, 1)
        doc[f"Infusion_Rastzeit{rest_idx}"] = step.duration_min
    if recipe.mash_steps:
        doc["Abmaischtemperatur"] = round(recipe.mash_steps[-1].temp_c, 1)

    # Hops (VWH, Boil/Whirlpool, Dry Hop)
    hop_calc_by_id = {item.id: item.amount_g for item in calc.hops if item.id is not None}
    vwh_idx = 0
    boil_idx = 0
    dry_idx = 0
    for h in recipe.hops:
        amt_g = round(hop_calc_by_id.get(h.id, h.amount_g), 1)
        if h.addition_stage == "vorderwuerze":
            vwh_idx += 1
            doc[f"Hopfen_VWH_{vwh_idx}_Sorte"] = h.name
            doc[f"Hopfen_VWH_{vwh_idx}_Menge"] = amt_g
            doc[f"Hopfen_VWH_{vwh_idx}_alpha"] = round(h.alpha_acid_pct, 1)
        elif h.addition_stage == "stopfen":
            dry_idx += 1
            doc[f"Stopfhopfen_{dry_idx}_Sorte"] = h.name
            doc[f"Stopfhopfen_{dry_idx}_Menge"] = amt_g
        else:
            boil_idx += 1
            doc[f"Hopfen_{boil_idx}_Sorte"] = h.name
            doc[f"Hopfen_{boil_idx}_Menge"] = amt_g
            doc[f"Hopfen_{boil_idx}_alpha"] = round(h.alpha_acid_pct, 1)
            doc[f"Hopfen_{boil_idx}_Kochzeit"] = (
                "Whirlpool" if h.addition_stage == "whirlpool" else h.boil_time_min
            )

    # Yeast & fermentation
    if recipe.yeasts:
        doc["Hefe"] = ", ".join(y.name for y in recipe.yeasts)
    if recipe.fermentation_temp_c is not None:
        doc["Gaertemperatur"] = round(recipe.fermentation_temp_c, 1)

    # Miscs
    misc_calc_by_id = {item.id: item.effective_amount for item in calc.miscs if item.id is not None}
    wuerze_idx = 0
    gaer_idx = 0
    for mi in recipe.miscs:
        amt = round(misc_calc_by_id.get(mi.id, mi.amount), 2)
        if mi.addition_stage in ("gaerung", "abfuellung"):
            gaer_idx += 1
            doc[f"WeitereZutat_Gaerung_{gaer_idx}_Name"] = mi.name
            doc[f"WeitereZutat_Gaerung_{gaer_idx}_Menge"] = amt
            doc[f"WeitereZutat_Gaerung_{gaer_idx}_Einheit"] = mi.unit
        else:
            wuerze_idx += 1
            doc[f"WeitereZutat_Wuerze_{wuerze_idx}_Name"] = mi.name
            doc[f"WeitereZutat_Wuerze_{wuerze_idx}_Menge"] = amt
            doc[f"WeitereZutat_Wuerze_{wuerze_idx}_Einheit"] = mi.unit
            doc[f"WeitereZutat_Wuerze_{wuerze_idx}_Kochzeit"] = mi.addition_time_min

    return doc


def is_mmum_payload(payload: dict[str, Any]) -> bool:
    """Detect whether a parsed JSON dict uses MaischeMalzundMehr (MMuM) keys."""
    if not isinstance(payload, dict):
        return False
    if payload.get("format") == "brewkeller-recipe" or "recipe" in payload:
        return False
    mmum_markers = (
        "Ausschlagswuerze",
        "Stammwuerze",
        "Malz1",
        "Malz_1",
        "Malz",
        "Hopfen_1_Sorte",
        "Hopfen_1",
        "Hopfen_VWH_1_Sorte",
        "Kochzeit_Wuerze",
        "Rezeptquelle",
    )
    return any(k in payload for k in mmum_markers)


def _guess_malt_ebc_and_category(name: str) -> tuple[float, str]:
    low = name.lower()
    if any(k in low for k in ("röst", "roest", "carafa", "chocolate", "schoko", "black")):
        return 900.0, "Röstmalz"
    if any(k in low for k in ("cara", "kristall", "crystal", "melanoidin", "abbey", "biscuit", "special")):
        return 60.0, "Karamellmalz"
    if "weizen" in low or "wheat" in low:
        return 4.0, "Weizenmalz"
    if "münchner" in low or "muenchner" in low or "munich" in low:
        return 20.0, "Basismalz"
    if "wiener" in low or "vienna" in low:
        return 8.0, "Basismalz"
    if "flocken" in low or "rohfrucht" in low or "hafer" in low or "reis" in low or "mais" in low:
        return 3.0, "Rohfrucht"
    return 3.5, "Basismalz"


def parse_mmum_to_recipe_dict(payload: dict[str, Any]) -> dict[str, Any]:
    """Parse a MaischeMalzundMehr JSON export (flat or nested/array variants) into BrewKeller format."""
    name = str(payload.get("Name") or payload.get("name") or "").strip()
    if not name:
        raise ValueError("MMuM JSON is missing a 'Name' field.")

    style = str(payload.get("Sorte") or payload.get("Bierstil") or "").strip()
    desc = str(payload.get("Kurzbeschreibung") or "").strip()
    author = str(payload.get("Autor") or "").strip()
    author_notes = str(payload.get("Anmerkung_Autor") or payload.get("Anmerkung") or "").strip()
    notes_parts = []
    if author:
        notes_parts.append(f"Autor: {author}")
    if author_notes:
        notes_parts.append(author_notes)
    notes = "\n\n".join(notes_parts)

    batch_size_l = max(1.0, _parse_float(payload.get("Ausschlagswuerze"), 20.0) or 20.0)
    efficiency_pct = _parse_float(payload.get("Sudhausausbeute"), 65.0) or 65.0
    efficiency_pct = min(95.0, max(20.0, efficiency_pct))
    target_og_plato = _parse_float(payload.get("Stammwuerze"), 12.5) or 12.5
    target_ibu = _parse_float(payload.get("Bittere"), 28.0) or 28.0
    target_co2 = _parse_float(payload.get("Karbonisierung"), 5.0) or 5.0

    kochen_block = payload.get("Kochen") if isinstance(payload.get("Kochen"), dict) else {}
    boil_time_min = max(
        0,
        _parse_int(payload.get("Kochzeit_Wuerze") or kochen_block.get("Kochzeit_Wuerze"), 60) or 60,
    )

    # Malts: support flat (Malz1..N), nested (Malz_1..N), and array (Malz: [...])
    raw_malts: list[dict[str, Any]] = []
    all_percentage = True

    def add_malt(m_name: str, m_amt: float | None, m_unit: str) -> None:
        nonlocal all_percentage
        clean_name = m_name.strip()
        if not clean_name:
            return
        amt = max(0.0, m_amt or 0.0)
        unit_low = (m_unit or "kg").strip().lower()
        ebc, category = _guess_malt_ebc_and_category(clean_name)
        if unit_low == "%":
            raw_malts.append(
                {
                    "name": clean_name,
                    "category": category,
                    "share_pct": amt,
                    "amount_kg": 0.0,
                    "color_ebc": ebc,
                }
            )
        else:
            all_percentage = False
            kg = amt / 1000.0 if unit_low == "g" else amt
            raw_malts.append(
                {
                    "name": clean_name,
                    "category": category,
                    "share_pct": 0.0,
                    "amount_kg": round(kg, 3),
                    "color_ebc": ebc,
                }
            )

    for idx in range(1, 30):
        flat_name = payload.get(f"Malz{idx}")
        if flat_name:
            add_malt(
                str(flat_name),
                _parse_float(payload.get(f"Malz{idx}_Menge")),
                str(payload.get(f"Malz{idx}_Einheit") or "kg"),
            )
        nested_malt = payload.get(f"Malz_{idx}")
        if isinstance(nested_malt, dict):
            add_malt(
                str(nested_malt.get("Name") or ""),
                _parse_float(nested_malt.get("Menge")),
                str(nested_malt.get("Einheit") or "kg"),
            )
    if isinstance(payload.get("Malz"), list):
        for entry in payload["Malz"]:
            if isinstance(entry, dict):
                add_malt(
                    str(entry.get("Name") or ""),
                    _parse_float(entry.get("Menge")),
                    str(entry.get("Einheit") or "kg"),
                )

    if raw_malts and not all_percentage:
        total_kg = sum(m["amount_kg"] for m in raw_malts)
        for m in raw_malts:
            m["share_pct"] = round((m["amount_kg"] / total_kg) * 100.0, 2) if total_kg > 0 else 100.0

    # Hops: VWH, Boil/Whirlpool, Stopfhopfen + nested/array
    hops: list[dict[str, Any]] = []

    def add_hop(
        h_name: str,
        amt_g: float | None,
        alpha: float | None,
        stage: str,
        btime: int,
        hop_form: str = "Pellets",
    ) -> None:
        clean_name = h_name.strip()
        if not clean_name:
            return
        g = round(max(0.0, amt_g or 0.0), 1)
        a = round(min(35.0, max(0.0, alpha if alpha is not None else 6.0)), 2)
        hops.append(
            {
                "name": clean_name,
                "alpha_acid_pct": a,
                "hop_form": "Dolden" if "dolde" in hop_form.lower() else "Pellets",
                "amount_g": g,
                "ibu_share_pct": 0.0,
                "dosage_g_per_l": round(g / batch_size_l, 2),
                "use_ratio_dosage": False,
                "boil_time_min": btime,
                "whirlpool_temp_c": 80.0 if stage == "whirlpool" else None,
                "addition_stage": stage,
                "dry_hop_days": 5 if stage == "stopfen" else None,
                "aroma_notes": "",
            }
        )

    for idx in range(1, 20):
        vwh_name = payload.get(f"Hopfen_VWH_{idx}_Sorte")
        if vwh_name:
            add_hop(
                str(vwh_name),
                _parse_float(payload.get(f"Hopfen_VWH_{idx}_Menge")),
                _parse_float(payload.get(f"Hopfen_VWH_{idx}_alpha")),
                "vorderwuerze",
                boil_time_min,
            )

    for idx in range(1, 20):
        boil_name = payload.get(f"Hopfen_{idx}_Sorte")
        if boil_name:
            raw_kz = str(payload.get(f"Hopfen_{idx}_Kochzeit") or "").strip()
            if "whirlpool" in raw_kz.lower() or raw_kz == "0":
                stage, btime = "whirlpool", 10
            else:
                stage, btime = "kochen", max(0, _parse_int(raw_kz, 60) or 0)
            add_hop(
                str(boil_name),
                _parse_float(payload.get(f"Hopfen_{idx}_Menge")),
                _parse_float(payload.get(f"Hopfen_{idx}_alpha")),
                stage,
                btime,
            )

        nested_hop = payload.get(f"Hopfen_{idx}")
        if isinstance(nested_hop, dict):
            raw_kz = str(nested_hop.get("Kochzeit") or "").strip()
            if "whirlpool" in raw_kz.lower() or raw_kz == "0":
                stage, btime = "whirlpool", 10
            else:
                stage, btime = "kochen", max(0, _parse_int(raw_kz, 60) or 0)
            add_hop(
                str(nested_hop.get("Sorte") or nested_hop.get("Name") or ""),
                _parse_float(nested_hop.get("Menge")),
                _parse_float(nested_hop.get("Alpha") or nested_hop.get("alpha")),
                stage,
                btime,
                str(nested_hop.get("Typ") or "Pellets"),
            )

    for idx in range(1, 20):
        dry_name = payload.get(f"Stopfhopfen_{idx}_Sorte")
        if dry_name:
            add_hop(
                str(dry_name),
                _parse_float(payload.get(f"Stopfhopfen_{idx}_Menge")),
                _parse_float(payload.get(f"Stopfhopfen_{idx}_alpha"), 6.0),
                "stopfen",
                0,
            )

    if isinstance(payload.get("Hopfen"), list):
        for entry in payload["Hopfen"]:
            if isinstance(entry, dict):
                raw_kz = str(entry.get("Kochzeit") or "").strip()
                stage = "whirlpool" if "whirlpool" in raw_kz.lower() else "kochen"
                btime = 10 if stage == "whirlpool" else max(0, _parse_int(raw_kz, 60) or 0)
                add_hop(
                    str(entry.get("Sorte") or entry.get("Name") or ""),
                    _parse_float(entry.get("Menge")),
                    _parse_float(entry.get("Alpha") or entry.get("alpha")),
                    stage,
                    btime,
                    str(entry.get("Typ") or "Pellets"),
                )

    boil_hops = [h for h in hops if h["addition_stage"] != "stopfen"]
    if boil_hops:
        share = round(100.0 / len(boil_hops), 1)
        for h in boil_hops:
            h["ibu_share_pct"] = share

    # Yeasts
    yeasts: list[dict[str, Any]] = []
    hefe_raw = payload.get("Hefe")
    if isinstance(hefe_raw, str) and hefe_raw.strip():
        for part in [p.strip() for p in hefe_raw.split(",") if p.strip()]:
            low = part.lower()
            y_type = "Untergärig" if any(k in low for k in ("lager", "w34", "w-34", "34/70", "s-23", "unterg")) else "Obergärig"
            yeasts.append(
                {
                    "name": part,
                    "yeast_type": y_type,
                    "yeast_form": "Trocken",
                    "attenuation_pct": 78.0,
                    "units": 1.0,
                    "units_per_20l": 1.0,
                    "use_ratio_dosage": True,
                }
            )

    # Miscs
    miscs: list[dict[str, Any]] = []
    for idx in range(1, 15):
        w_name = payload.get(f"WeitereZutat_Wuerze_{idx}_Name")
        if w_name:
            amt = max(0.0, _parse_float(payload.get(f"WeitereZutat_Wuerze_{idx}_Menge"), 0.0) or 0.0)
            miscs.append(
                {
                    "name": str(w_name).strip(),
                    "category": "Sonstiges",
                    "unit": str(payload.get(f"WeitereZutat_Wuerze_{idx}_Einheit") or "g").strip(),
                    "amount": amt,
                    "amount_per_l": round(amt / batch_size_l, 3),
                    "use_ratio_dosage": False,
                    "addition_stage": "kochen",
                    "addition_time_min": max(
                        0, _parse_int(payload.get(f"WeitereZutat_Wuerze_{idx}_Kochzeit"), 10) or 0
                    ),
                }
            )
        g_name = payload.get(f"WeitereZutat_Gaerung_{idx}_Name")
        if g_name:
            amt = max(0.0, _parse_float(payload.get(f"WeitereZutat_Gaerung_{idx}_Menge"), 0.0) or 0.0)
            miscs.append(
                {
                    "name": str(g_name).strip(),
                    "category": "Sonstiges",
                    "unit": str(payload.get(f"WeitereZutat_Gaerung_{idx}_Einheit") or "g").strip(),
                    "amount": amt,
                    "amount_per_l": round(amt / batch_size_l, 3),
                    "use_ratio_dosage": False,
                    "addition_stage": "gaerung",
                    "addition_time_min": 0,
                }
            )

    # Mash steps
    rasten_block = payload.get("Rasten") if isinstance(payload.get("Rasten"), dict) else {}
    mash_in_temp = _parse_float(
        payload.get("Infusion_Einmaischtemperatur")
        or rasten_block.get("Infusion_Einmaischtemperatur"),
        57.0,
    ) or 57.0

    mash_steps: list[dict[str, Any]] = []
    mash_steps.append(
        {
            "name": "Einmaischen",
            "step_type": "einmaischen",
            "temp_c": round(mash_in_temp, 1),
            "duration_min": 0,
        }
    )

    for idx in range(1, 12):
        r_temp = _parse_float(payload.get(f"Infusion_Rasttemperatur{idx}"))
        r_time = _parse_int(payload.get(f"Infusion_Rastzeit{idx}"))
        if r_temp is not None:
            mash_steps.append(
                {
                    "name": f"Rast {idx}",
                    "step_type": "temperatur",
                    "temp_c": round(r_temp, 1),
                    "duration_min": max(0, r_time or 0),
                }
            )
    if len(mash_steps) == 1 and rasten_block.get("Infusion_Rasttemperatur") is not None:
        r_temp = _parse_float(rasten_block.get("Infusion_Rasttemperatur"))
        r_time = _parse_int(rasten_block.get("Infusion_Rastzeit"), 30)
        if r_temp is not None:
            mash_steps.append(
                {
                    "name": "Rast 1",
                    "step_type": "temperatur",
                    "temp_c": round(r_temp, 1),
                    "duration_min": max(0, r_time or 30),
                }
            )

    abmaisch_temp = _parse_float(payload.get("Abmaischtemperatur"))
    if abmaisch_temp is not None and (
        not mash_steps or abs(mash_steps[-1]["temp_c"] - abmaisch_temp) > 0.5
    ):
        mash_steps.append(
            {
                "name": "Abmaischen",
                "step_type": "temperatur",
                "temp_c": round(abmaisch_temp, 1),
                "duration_min": 5,
            }
        )

    # Mash water ratio from Hauptguss if grain weights exist
    total_grain_kg = sum(m["amount_kg"] for m in raw_malts)
    hauptguss = _parse_float(payload.get("Infusion_Hauptguss"))
    mash_ratio = 3.5
    if hauptguss and total_grain_kg > 0:
        mash_ratio = round(min(6.0, max(2.0, hauptguss / total_grain_kg)), 2)

    ferm_temp = _parse_float(payload.get("Gaertemperatur"))
    has_malt_weights = total_grain_kg > 0
    has_hop_weights = any(h["amount_g"] > 0 for h in hops)

    return {
        "name": name,
        "style": style,
        "version": "1.0",
        "description": desc,
        "notes": notes,
        "target_volume_l": round(batch_size_l, 1),
        "og_mode": "free_grain" if has_malt_weights else "target_og",
        "target_og_plato": round(target_og_plato, 1),
        "ibu_mode": "grams" if has_hop_weights else "target_ibu",
        "target_ibu": round(target_ibu, 1),
        "boil_time_min": boil_time_min,
        "mash_water_ratio_l_per_kg": mash_ratio,
        "mash_efficiency_pct": round(efficiency_pct, 1),
        "target_co2_g_l": round(target_co2, 1),
        "fermentation_temp_c": ferm_temp,
        "mash_in_target_temp_c": round(mash_in_temp, 1),
        "malts": raw_malts,
        "hops": hops,
        "yeasts": yeasts,
        "miscs": miscs,
        "mash_steps": mash_steps,
    }


def detect_and_parse_recipe_content(
    content: str,
    *,
    fmt: RecipeExchangeFormat = "auto",
) -> tuple[str, dict[str, Any]]:
    """Auto-detect or parse raw file content (BrewKeller JSON, MMuM JSON, or BeerXML 1.0)."""
    cleaned = (content or "").lstrip("\ufeff").strip()
    if not cleaned:
        raise ValueError("Recipe file content is empty.")
    if len(cleaned.encode("utf-8")) > MAX_RECIPE_FILE_BYTES:
        raise ValueError("Recipe file exceeds the 2 MB size limit.")

    if fmt == "beerxml" or (fmt == "auto" and cleaned.startswith("<")):
        return "beerxml", parse_beerxml_to_recipe_dict(cleaned)

    try:
        parsed = json.loads(cleaned, parse_constant=_reject_non_finite_json)
    except json.JSONDecodeError as exc:
        raise ValueError("File is neither valid JSON nor valid BeerXML.") from exc

    if not isinstance(parsed, dict):
        raise TypeError("Recipe JSON root must be an object.")

    if fmt == "mmum" or (fmt == "auto" and is_mmum_payload(parsed)):
        return "mmum", parse_mmum_to_recipe_dict(parsed)

    return "brewkeller", parsed


def build_export_filename(recipe_name: str, fmt: Literal["brewkeller", "mmum", "beerxml"]) -> str:
    slug = _slugify(recipe_name)
    if fmt == "beerxml":
        return f"{slug}.xml"
    if fmt == "mmum":
        return f"{slug}.mmum.json"
    return f"{slug}.brewkeller.json"
