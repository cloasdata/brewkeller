"""Automated brewing technical review for recipes and brews.

Checks brewing plausibility, equipment limits, water chemistry, enzymatic activity,
mashing schedule, hopping, yeast pitching rate, and carbonation safety.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Severity = Literal["ok", "hinweis", "warnung"]


@dataclass(frozen=True)
class ReviewFinding:
    category: str
    severity: Severity
    title: str
    message: str
    category_en: str = ""
    title_en: str = ""
    message_en: str = ""


@dataclass(frozen=True)
class BrewingReviewSummary:
    score: int  # 0..100
    status: Severity
    ok_count: int
    hint_count: int
    warning_count: int
    findings: list[ReviewFinding]


def run_brewing_review(
    *,
    og_mode: str,
    ibu_mode: str,
    og_plato: float,
    total_ibu: float,
    bu_gu_ratio: float,
    color_ebc: float,
    boil_time_min: int,
    target_volume_l: float,
    target_co2_g_l: float,
    malts: list[dict[str, object]],
    hops: list[dict[str, object]],
    yeasts: list[dict[str, object]],
    mash_steps: list[dict[str, object]],
    mash_volume_l: float,
    pre_boil_volume_l: float,
    underlet_water_l: float,
    sparge_water_l: float,
    computed_mash_steps: list[object] | None = None,
    mash_tun_volume_l: float | None = None,
    boil_kettle_volume_l: float | None = None,
    mash_water_ratio_l_per_kg: float | None = None,
    recommended_mash_water_ratio_l_per_kg: float | None = None,
    mash_thickness_status: str | None = None,
    evaporation_rate_l_per_h: float | None = None,
    water_ra_dh: float | None = None,
    estimated_mash_ph: float | None = None,
    calcium_mg_l: float | None = None,
    actual_efficiency_pct: float | None = None,
    target_efficiency_pct: float | None = None,
) -> BrewingReviewSummary:
    findings: list[ReviewFinding] = []

    # 1. Grain bill & enzymatic power
    if not malts:
        findings.append(
            ReviewFinding(
                category="Schüttung",
                category_en="Grain Bill",
                severity="warnung",
                title="Keine Malze definiert",
                title_en="No malts defined",
                message="Füge mindestens ein Basismalz zur Schüttung hinzu.",
                message_en="Add at least one base malt to the grain bill.",
            )
        )
    else:
        share_sum = sum(float(m.get("share_pct", 0.0)) for m in malts)  # type: ignore[arg-type]
        if og_mode == "target_og" and abs(share_sum - 100.0) > 0.5:
            findings.append(
                ReviewFinding(
                    category="Schüttung",
                    category_en="Grain Bill",
                    severity="warnung",
                    title=f"Schüttungsanteile ergeben {share_sum:.1f} %",
                    title_en=f"Malt shares sum to {share_sum:.1f}%",
                    message="Im Modus Ziel-Stammwürze müssen die Malzanteile genau 100 % ergeben.",
                    message_en="In Target OG mode, malt shares must total 100%.",
                )
            )
        else:
            findings.append(
                ReviewFinding(
                    category="Schüttung",
                    category_en="Grain Bill",
                    severity="ok",
                    title="Schüttungsanteile plausibel",
                    title_en="Grain bill shares valid",
                    message=f"Alle {len(malts)} Malze sind korrekt gewichtet.",
                    message_en=f"All {len(malts)} malts are weighted correctly.",
                )
            )

        base_share = sum(
            float(m.get("share_pct", 0.0))  # type: ignore[arg-type]
            for m in malts
            if str(m.get("category", "Basismalz")).lower() == "basismalz"
        )
        if share_sum > 0 and (base_share / share_sum) < 0.55:
            base_pct = (base_share / share_sum) * 100
            findings.append(
                ReviewFinding(
                    category="Schüttung",
                    category_en="Grain Bill",
                    severity="warnung",
                    title="Geringer Basismalz-Anteil (Enzymkraft)",
                    title_en="Low base malt share (diastatic power)",
                    message=(
                        f"Nur {base_pct:.0f} % Basismalz. "
                        "Für sichere Verzuckerung sind mindestens 55–60 % Basismalz nötig."
                    ),
                    message_en=(
                        f"Only {base_pct:.0f}% base malt. "
                        "Use at least 55–60% base malt for reliable starch conversion."
                    ),
                )
            )

        for m in malts:
            s = float(m.get("share_pct", 0.0))  # type: ignore[arg-type]
            mx = float(m.get("max_share_pct", 100.0))  # type: ignore[arg-type]
            if mx < 100.0 and s > mx + 0.1:
                findings.append(
                    ReviewFinding(
                        category="Schüttung",
                        category_en="Grain Bill",
                        severity="hinweis",
                        title=f"Höchstanteil bei {m.get('name')} überschritten",
                        title_en=f"Maximum share exceeded for {m.get('name')}",
                        message=f"Geplant sind {s:.1f} %, empfohlen sind höchstens {mx:.0f} %.",
                        message_en=f"Planned share is {s:.1f}%. Recommended maximum is {mx:.0f}%.",
                    )
                )

    # 2. Hops & bitterness
    if not hops:
        findings.append(
            ReviewFinding(
                category="Hopfung",
                category_en="Hops",
                severity="warnung",
                title="Keine Hopfengaben vorhanden",
                title_en="No hop additions defined",
                message="Füge mindestens eine Bitter- oder Aromahopfengabe hinzu.",
                message_en="Add at least one bittering or aroma hop addition.",
            )
        )
    else:
        if ibu_mode == "target_ibu":
            bittering_hops = [
                h
                for h in hops
                if str(h.get("addition_stage", "kochen")) != "stopfen"
                and not bool(h.get("use_ratio_dosage", False))
            ]
            ibu_sum = sum(float(h.get("ibu_share_pct", 0.0)) for h in bittering_hops)  # type: ignore[arg-type]
            if bittering_hops and abs(ibu_sum - 100.0) > 0.5:
                findings.append(
                    ReviewFinding(
                        category="Hopfung",
                        category_en="Hops",
                        severity="hinweis",
                        title=f"IBU-Anteile summieren sich auf {ibu_sum:.0f} %",
                        title_en=f"IBU shares sum to {ibu_sum:.0f}%",
                        message="Die Bittere-Anteile werden automatisch normiert. Stelle die Summe auf 100 %.",
                        message_en="Bitterness shares are normalized automatically. Set the total to 100%.",
                    )
                )

        over_boil = [
            h
            for h in hops
            if str(h.get("addition_stage")) == "kochen"
            and int(h.get("boil_time_min", 0)) > boil_time_min  # type: ignore[arg-type]
        ]
        if over_boil:
            findings.append(
                ReviewFinding(
                    category="Hopfung",
                    category_en="Hops",
                    severity="warnung",
                    title="Hopfenkochzeit länger als Gesamtkochen",
                    title_en="Hop boil time exceeds total boil time",
                    message=f"Mindestens eine Hopfengabe kocht länger als {boil_time_min} min.",
                    message_en=f"At least one hop addition boils longer than {boil_time_min} min.",
                )
            )
        elif bu_gu_ratio < 0.25 and total_ibu > 0:
            findings.append(
                ReviewFinding(
                    category="Hopfung",
                    category_en="Hops",
                    severity="hinweis",
                    title=f"Sehr malzbetonte Balance (BU/GU {bu_gu_ratio:.2f})",
                    title_en=f"Very malt-forward balance (BU/GU {bu_gu_ratio:.2f})",
                    message="Für Weißbier oder Bock passend. Für Pils oder Pale Ale die Bittere erhöhen.",
                    message_en="Typical for wheat beer or bock. Increase bitterness for Pilsner or Pale Ale.",
                )
            )
        elif bu_gu_ratio > 1.15:
            findings.append(
                ReviewFinding(
                    category="Hopfung",
                    category_en="Hops",
                    severity="hinweis",
                    title=f"Sehr hohe Bittere (BU/GU {bu_gu_ratio:.2f})",
                    title_en=f"Very high bitterness (BU/GU {bu_gu_ratio:.2f})",
                    message="Ausgeprägt herb. Prüfe, ob die Bittere zum gewünschten Bierstil passt.",
                    message_en="Strongly bitter. Check that this level matches your target beer style.",
                )
            )
        else:
            findings.append(
                ReviewFinding(
                    category="Hopfung",
                    category_en="Hops",
                    severity="ok",
                    title=f"Ausgewogene Hopfung ({total_ibu:.0f} IBU · BU/GU {bu_gu_ratio:.2f})",
                    title_en=f"Balanced hopping ({total_ibu:.0f} IBU · BU/GU {bu_gu_ratio:.2f})",
                    message="Kochzeiten und Bittere-Stammwürze-Verhältnis sind stimmig.",
                    message_en="Boil times and bitterness-to-gravity ratio are balanced.",
                )
            )

    # 3. Mash schedule
    if not mash_steps:
        findings.append(
            ReviewFinding(
                category="Maischplan",
                category_en="Mash Schedule",
                severity="warnung",
                title="Kein Maischplan hinterlegt",
                title_en="No mash schedule defined",
                message="Lege mindestens eine Verzuckerungs- oder Kombirast an.",
                message_en="Add at least one saccharification or single-infusion rest.",
            )
        )
    else:
        has_sacc = any(
            62.0 <= float(s.get("temp_c", 0.0)) <= 73.5 and int(s.get("duration_min", 0)) >= 15  # type: ignore[arg-type]
            for s in mash_steps
        )
        max_temp = max(float(s.get("temp_c", 0.0)) for s in mash_steps)  # type: ignore[arg-type]
        total_rest = sum(int(s.get("duration_min", 0)) for s in mash_steps)  # type: ignore[arg-type]

        if not has_sacc:
            findings.append(
                ReviewFinding(
                    category="Maischplan",
                    category_en="Mash Schedule",
                    severity="warnung",
                    title="Keine ausreichende Verzuckerungsrast",
                    title_en="Insufficient saccharification rest",
                    message="Raste mindestens 15–45 min zwischen 62 °C und 73 °C.",
                    message_en="Rest for at least 15–45 min between 62 °C and 73 °C.",
                )
            )
        elif max_temp > 79.0:
            findings.append(
                ReviewFinding(
                    category="Maischplan",
                    category_en="Mash Schedule",
                    severity="warnung",
                    title=f"Temperatur über 78 °C ({max_temp:.1f} °C)",
                    title_en=f"Temperature above 78 °C ({max_temp:.1f} °C)",
                    message="Über 78–79 °C lösen sich vermehrt Gerbstoffe (Tannine) aus den Spelzen.",
                    message_en="Temperatures above 78–79 °C extract astringent tannins from grain husks.",
                )
            )
        elif total_rest < 45:
            findings.append(
                ReviewFinding(
                    category="Maischplan",
                    category_en="Mash Schedule",
                    severity="hinweis",
                    title=f"Kurze Gesamtrastzeit ({total_rest} min)",
                    title_en=f"Short total rest time ({total_rest} min)",
                    message="Führe vor dem Abmaischen eine Jodprobe durch.",
                    message_en="Run an iodine test before mash-out.",
                )
            )
        else:
            findings.append(
                ReviewFinding(
                    category="Maischplan",
                    category_en="Mash Schedule",
                    severity="ok",
                    title=f"Maischplan stimmig ({len(mash_steps)} Rasten · {total_rest} min)",
                    title_en=f"Mash schedule valid ({len(mash_steps)} rests · {total_rest} min)",
                    message="Verzuckerungsbereich und Abmaischtemperatur liegen im Zielbereich.",
                    message_en="Saccharification range and mash-out temperature are in range.",
                )
            )

        # Decoction-specific checks (form ordering, high pull share, manual share temperature mismatch)
        dec_steps = [s for s in mash_steps if str(s.get("step_type", "")) == "dekoktion"]
        if len(dec_steps) >= 2:
            seen_thin = False
            for ds in dec_steps:
                form = str(ds.get("decoction_form", "dickmaische") or "dickmaische").lower()
                if form in ("duennmaische", "laeutermaische"):
                    seen_thin = True
                elif form == "dickmaische" and seen_thin:
                    findings.append(
                        ReviewFinding(
                            category="Maischplan",
                            category_en="Mash Schedule",
                            severity="hinweis",
                            title="Dünnmaische vor Dickmaische geplant",
                            title_en="Thin mash scheduled before thick mash",
                            message=(
                                "Koche zuerst Dickmaische, damit Enzyme in der Hauptmaische bleiben. "
                                "Nutze Dünn- oder Läutermaische erst zum Schluss."
                            ),
                            message_en=(
                                "Boil thick mash first so enzymes remain in the liquid main mash. "
                                "Use thin or lauter mash for the final pull."
                            ),
                        )
                    )
                    break

        if computed_mash_steps:
            for cs in computed_mash_steps:
                if getattr(cs, "step_type", "") != "dekoktion":
                    continue
                cs_name = str(getattr(cs, "name", "Dekoktion"))
                share_pct = getattr(cs, "decoction_share_pct", None)
                est_ret = getattr(cs, "estimated_return_temp_c", None)
                target_t = float(getattr(cs, "temp_c", 0.0))
                if share_pct is not None and share_pct > 55.0:
                    findings.append(
                        ReviewFinding(
                            category="Maischplan",
                            category_en="Mash Schedule",
                            severity="hinweis",
                            title=f"Hoher Teilmaische-Anteil bei „{cs_name}“ ({share_pct:.0f} %)",
                            title_en=f'High decoction share for "{cs_name}" ({share_pct:.0f}%)',
                            message=(
                                "Über 55 % Teilmaische kocht viele Enzyme ab "
                                "und erfordert einen großen Dekoktionstopf."
                            ),
                            message_en=(
                                "Boiling more than 55% of the mash denatures most enzymes "
                                "and requires a large decoction kettle."
                            ),
                        )
                    )
                if est_ret is not None and abs(est_ret - target_t) >= 2.0:
                    findings.append(
                        ReviewFinding(
                            category="Maischplan",
                            category_en="Mash Schedule",
                            severity="hinweis",
                            title=f"Dekoktions-Mischtemperatur weicht ab („{cs_name}“)",
                            title_en=f'Decoction return temperature off target ("{cs_name}")',
                            message=(
                                f"Mit {share_pct:.0f} % Teilmaische erreicht die Hauptmaische etwa "
                                f"{est_ret:.1f} °C statt {target_t:.1f} °C. "
                                "Passe den Anteil an oder stelle auf Automatik."
                            ),
                            message_en=(
                                f"With a {share_pct:.0f}% pull, the main mash reaches about "
                                f"{est_ret:.1f} °C instead of {target_t:.1f} °C. "
                                "Adjust the share or switch to automatic."
                            ),
                        )
                    )

    # 4. Equipment, volumes & underlet water
    if mash_tun_volume_l and mash_volume_l > mash_tun_volume_l * 0.95:
        findings.append(
            ReviewFinding(
                category="Anlage",
                category_en="Equipment",
                severity="warnung",
                title="Maischebottich zu klein",
                title_en="Mash tun too small",
                message=(
                    f"Maischevolumen ({mash_volume_l:.1f} L) überschreitet 95 % des "
                    f"Maischebottichs ({mash_tun_volume_l:.0f} L). Reduziere Einmaischverhältnis oder Menge."
                ),
                message_en=(
                    f"Mash volume ({mash_volume_l:.1f} L) exceeds 95% of mash tun capacity "
                    f"({mash_tun_volume_l:.0f} L). Reduce mash ratio or batch volume."
                ),
            )
        )
    if boil_kettle_volume_l and pre_boil_volume_l > boil_kettle_volume_l * 0.90:
        findings.append(
            ReviewFinding(
                category="Anlage",
                category_en="Equipment",
                severity="warnung",
                title="Überkochgefahr in der Sudpfanne",
                title_en="Boil-over risk in boil kettle",
                message=(
                    f"Pfannevoll ({pre_boil_volume_l:.1f} L) liegt über 90 % der Sudpfanne "
                    f"({boil_kettle_volume_l:.0f} L). Es bleiben weniger als 10 % Freibord."
                ),
                message_en=(
                    f"Pre-boil volume ({pre_boil_volume_l:.1f} L) exceeds 90% of boil kettle capacity "
                    f"({boil_kettle_volume_l:.0f} L), leaving under 10% headspace."
                ),
            )
        )
    if underlet_water_l > 0 and sparge_water_l <= 0.5:
        findings.append(
            ReviewFinding(
                category="Anlage",
                category_en="Equipment",
                severity="hinweis",
                title="Kein Nachguss mehr durch hohes Vorlagewasser",
                title_en="No sparge water left due to high underlet volume",
                message=(
                    f"Durch {underlet_water_l:.1f} L Vorlagewasser sinkt der Nachguss auf {sparge_water_l:.1f} L. "
                    "Prüfe das Hauptguss-Verhältnis für eine gute Ausbeute."
                ),
                message_en=(
                    f"With {underlet_water_l:.1f} L underlet water, sparge water drops to {sparge_water_l:.1f} L. "
                    "Check your mash water ratio to protect efficiency."
                ),
            )
        )
    if (
        mash_thickness_status == "thick"
        and mash_water_ratio_l_per_kg is not None
        and recommended_mash_water_ratio_l_per_kg is not None
    ):
        evap_hint_de = (
            f" und {evaporation_rate_l_per_h:.1f} L/h Verdampfung"
            if evaporation_rate_l_per_h is not None and evaporation_rate_l_per_h >= 4.0
            else ""
        )
        evap_hint_en = (
            f" and {evaporation_rate_l_per_h:.1f} L/h evaporation"
            if evaporation_rate_l_per_h is not None and evaporation_rate_l_per_h >= 4.0
            else ""
        )
        findings.append(
            ReviewFinding(
                category="Anlage",
                category_en="Equipment",
                severity="hinweis",
                title=f"Maische recht dick (1 : {mash_water_ratio_l_per_kg:.1f} L/kg)",
                title_en=f"Mash is quite thick (1 : {mash_water_ratio_l_per_kg:.1f} L/kg)",
                message=(
                    f"Bei dieser Schüttung{evap_hint_de} empfiehlt sich ein dünneres Einmaischen "
                    f"(Richtwert 1 : {recommended_mash_water_ratio_l_per_kg:.1f} L/kg) gegen Anbrennen "
                    "und für leichteres Rühren und Läutern."
                ),
                message_en=(
                    f"For this grain bill{evap_hint_en}, use a thinner mash "
                    f"(around 1 : {recommended_mash_water_ratio_l_per_kg:.1f} L/kg) to prevent scorching "
                    "and improve stirring and lautering."
                ),
            )
        )

    # 5. Water chemistry & mash pH
    if estimated_mash_ph is not None and water_ra_dh is not None:
        if 5.20 <= estimated_mash_ph <= 5.60:
            findings.append(
                ReviewFinding(
                    category="Wasser",
                    category_en="Water",
                    severity="ok",
                    title=f"Maische-pH optimal ({estimated_mash_ph:.2f})",
                    title_en=f"Mash pH in range ({estimated_mash_ph:.2f})",
                    message=f"Restalkalität liegt bei {water_ra_dh:.1f} °dH. Gut für Enzymarbeit und Geschmack.",
                    message_en=f"Residual alkalinity is {water_ra_dh:.1f} °dH. Suitable for enzymes and flavor.",
                )
            )
        elif estimated_mash_ph > 5.65:
            findings.append(
                ReviewFinding(
                    category="Wasser",
                    category_en="Water",
                    severity="warnung",
                    title=f"Maische-pH zu hoch ({estimated_mash_ph:.2f})",
                    title_en=f"Mash pH too high ({estimated_mash_ph:.2f})",
                    message=(
                        f"Restalkalität ({water_ra_dh:.1f} °dH) ist für {color_ebc:.0f} EBC zu hoch. "
                        "Senke den pH-Wert mit Säure oder Sauermalz auf 5,3–5,5."
                    ),
                    message_en=(
                        f"Residual alkalinity ({water_ra_dh:.1f} °dH) is too high for {color_ebc:.0f} EBC. "
                        "Lower mash pH to 5.3–5.5 with food-grade acid or acidulated malt."
                    ),
                )
            )
        else:
            findings.append(
                ReviewFinding(
                    category="Wasser",
                    category_en="Water",
                    severity="hinweis",
                    title=f"Maische-pH recht niedrig ({estimated_mash_ph:.2f})",
                    title_en=f"Mash pH quite low ({estimated_mash_ph:.2f})",
                    message="Prüfe die Säurezugabe. Unter pH 5,2 arbeitet die Beta-Amylase langsamer.",
                    message_en="Check your acid addition. Below pH 5.2, beta-amylase activity slows down.",
                )
            )
        if calcium_mg_l is not None and calcium_mg_l < 40.0:
            findings.append(
                ReviewFinding(
                    category="Wasser",
                    category_en="Water",
                    severity="hinweis",
                    title=f"Wenig Calcium ({calcium_mg_l:.0f} mg/L)",
                    title_en=f"Low calcium ({calcium_mg_l:.0f} mg/L)",
                    message="Für Enzymstabilität und Hefeklärung sind 40–100 mg/L Calcium vorteilhaft.",
                    message_en="Target 40–100 mg/L calcium for enzyme stability and yeast flocculation.",
                )
            )

    # 6. Yeast & pitching rate
    if not yeasts:
        findings.append(
            ReviewFinding(
                category="Hefe",
                category_en="Yeast",
                severity="warnung",
                title="Keine Hefe zugeordnet",
                title_en="No yeast assigned",
                message="Wähle eine Hefe, um Vergärungsgrad, Alkoholgehalt und Anstellmenge zu berechnen.",
                message_en="Select a yeast to calculate attenuation, ABV, and pitching rate.",
            )
        )
    else:
        total_units = sum(float(y.get("effective_units", 0.0)) for y in yeasts)  # type: ignore[arg-type]
        is_lager = any("unterg" in str(y.get("yeast_type", "")).lower() for y in yeasts)
        # Rule of thumb for dry yeast: ale ~0.5 pack/10L (at >14°P ~0.75), lager ~1.0 pack/10L
        factor = (1.0 if is_lager else 0.5) * (1.3 if og_plato >= 14.5 else 1.0)
        recommended_units = max(0.5, round((target_volume_l / 10.0) * factor, 1))
        if total_units + 0.15 < recommended_units:
            type_de = "untergärig" if is_lager else "obergärig"
            type_en = "lager" if is_lager else "ale"
            findings.append(
                ReviewFinding(
                    category="Hefe",
                    category_en="Yeast",
                    severity="hinweis",
                    title="Mögliches Underpitching",
                    title_en="Possible underpitching",
                    message=(
                        f"Geplant: {total_units:.1f} Einheiten für {target_volume_l:.0f} L bei {og_plato:.1f} °P. "
                        f"Empfohlen ({type_de}): etwa {recommended_units:.1f} Einheiten."
                    ),
                    message_en=(
                        f"Planned: {total_units:.1f} units for {target_volume_l:.0f} L at {og_plato:.1f} °P. "
                        f"Recommended ({type_en}): about {recommended_units:.1f} units."
                    ),
                )
            )
        else:
            findings.append(
                ReviewFinding(
                    category="Hefe",
                    category_en="Yeast",
                    severity="ok",
                    title="Hefemenge passend",
                    title_en="Yeast pitching rate sufficient",
                    message=f"{total_units:.1f} Einheiten reichen für {target_volume_l:.0f} L aus.",
                    message_en=f"{total_units:.1f} units are sufficient for {target_volume_l:.0f} L.",
                )
            )

    # 7. Carbonation safety
    if target_co2_g_l > 7.5:
        findings.append(
            ReviewFinding(
                category="Abfüllung",
                category_en="Packaging",
                severity="warnung",
                title=f"Sehr hohe Karbonisierung ({target_co2_g_l:.1f} g/L CO₂)",
                title_en=f"Very high carbonation ({target_co2_g_l:.1f} g/L CO₂)",
                message="Über 7,5 g/L besteht bei Standard-Bierflaschen erhöhte Berstgefahr. Nutze nur druckfeste Flaschen oder Kegs.",
                message_en="Above 7.5 g/L, standard beer bottles can burst. Use pressure-rated bottles or kegs only.",
            )
        )

    # 8. Actual efficiency (only for brews with brew-day measurements)
    if actual_efficiency_pct is not None and target_efficiency_pct is not None:
        diff = actual_efficiency_pct - target_efficiency_pct
        if abs(diff) > 6.0:
            findings.append(
                ReviewFinding(
                    category="Brautag",
                    category_en="Brew Day",
                    severity="hinweis",
                    title=f"Ausbeute-Abweichung ({actual_efficiency_pct:.1f} % vs. {target_efficiency_pct:.1f} %)",
                    title_en=f"Efficiency deviation ({actual_efficiency_pct:.1f}% vs. {target_efficiency_pct:.1f}%)",
                    message=(
                        "Prüfe Schrotbild und Läutergeschwindigkeit, oder passe die Standard-Ausbeute "
                        "deiner Brauanlage für künftige Sude an."
                    ),
                    message_en=(
                        "Check your grain crush and lautering speed, or adjust the default efficiency "
                        "of your equipment for future brews."
                    ),
                )
            )

    ok_count = sum(1 for f in findings if f.severity == "ok")
    hint_count = sum(1 for f in findings if f.severity == "hinweis")
    warning_count = sum(1 for f in findings if f.severity == "warnung")

    score = max(0, min(100, 100 - warning_count * 18 - hint_count * 7))
    status: Severity = "warnung" if warning_count > 0 else ("hinweis" if hint_count > 0 else "ok")

    return BrewingReviewSummary(
        score=score,
        status=status,
        ok_count=ok_count,
        hint_count=hint_count,
        warning_count=warning_count,
        findings=findings,
    )
