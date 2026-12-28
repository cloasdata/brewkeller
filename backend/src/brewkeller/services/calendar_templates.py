from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

CalendarTemplateSeason = Literal["winter", "spring", "summer", "autumn"]
EventType = Literal["fest", "verkostung", "wettbewerb", "lieferung", "sonstiges"]


@dataclass(frozen=True)
class CalendarTemplateEntrySpec:
    """Static definition of one seasonal entry inside a brewing calendar template."""

    key: str
    season: CalendarTemplateSeason
    event_type: EventType
    title_de: str
    title_en: str
    occasion_de: str
    occasion_en: str
    style_de: str
    style_en: str
    notes_de: str
    notes_en: str
    lead_time_weeks: int
    shelf_life_weeks: int
    date_rule: str
    style_keywords: tuple[str, ...] = ()
    is_recurring_yearly: bool = True


@dataclass(frozen=True)
class CalendarTemplateSpec:
    """Static definition of a reusable yearly brewing calendar template."""

    id: str
    name_de: str
    name_en: str
    description_de: str
    description_en: str
    region_de: str
    region_en: str
    entries: tuple[CalendarTemplateEntrySpec, ...]


def easter_sunday(year: int) -> date:
    """Return Gregorian Easter Sunday for the given year (Meeus/Jones/Butcher algorithm)."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l_val = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_val) // 451
    month = (h + l_val - 7 * m + 114) // 31
    day = ((h + l_val - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> date:
    """Return the n-th occurrence (1-indexed) of weekday (0=Mon..6=Sun) in a month."""
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (n - 1) * 7)


def oktoberfest_opening_date(year: int) -> date:
    """Return the traditional Munich Oktoberfest opening Saturday (15 days before 1st Sunday in October)."""
    first_sunday_oct = nth_weekday_of_month(year, 10, 6, 1)
    return first_sunday_oct - timedelta(days=15)


def kirchweih_date(year: int) -> date:
    """Return Bavarian Allerweltskirchweih (3rd Sunday in October)."""
    return nth_weekday_of_month(year, 10, 6, 3)


def resolve_template_date(rule: str, year: int) -> date:
    """Resolve a template date rule into a concrete calendar date for the target year."""
    if rule.startswith("fixed:"):
        _, month_str, day_str = rule.split(":")
        return date(year, int(month_str), int(day_str))
    if rule == "easter":
        return easter_sunday(year)
    if rule.startswith("easter:"):
        offset_days = int(rule.split(":")[1])
        return easter_sunday(year) + timedelta(days=offset_days)
    if rule == "oktoberfest_opening":
        return oktoberfest_opening_date(year)
    if rule == "kirchweih":
        return kirchweih_date(year)
    raise ValueError(f"Unsupported calendar template date rule: {rule}")


BAVARIAN_BEER_CALENDAR = CalendarTemplateSpec(
    id="bavarian_beer_calendar",
    name_de="Bayerischer Bierkalender",
    name_en="Bavarian Beer Calendar",
    description_de=(
        "Traditionelle bayerische Biersorten und Feste über das ganze Braujahr. "
        "Bewegliche Termine wie Fasching, Ostern, Pfingsten, Oktoberfest und Kirchweih werden automatisch berechnet."
    ),
    description_en=(
        "Traditional Bavarian beer styles and festivals across the brewing year. "
        "Movable dates such as Carnival, Easter, Pentecost, Oktoberfest, and Kirchweih are calculated automatically."
    ),
    region_de="Bayern",
    region_en="Bavaria",
    entries=(
        CalendarTemplateEntrySpec(
            key="dreikoenig_winterbock",
            season="winter",
            event_type="fest",
            title_de="Dreikönigs- & Winterbock",
            title_en="Epiphany & Winter Bock",
            occasion_de="Heilig Dreikönig (6. Januar)",
            occasion_en="Epiphany (January 6)",
            style_de="Dunkler Bock / Doppelbock",
            style_en="Dark Bock / Doppelbock",
            notes_de="Kräftiger, malzbetonter Winterbock mit langer Kaltreifung für kalte Januartage.",
            notes_en="Rich, malt-forward winter bock with extended cold lagering for cold January days.",
            lead_time_weeks=14,
            shelf_life_weeks=24,
            date_rule="fixed:01:06",
            style_keywords=("winterbock", "doppelbock", "dunkler bock", "bock"),
        ),
        CalendarTemplateEntrySpec(
            key="faschingsbier",
            season="winter",
            event_type="fest",
            title_de="Faschingsbier",
            title_en="Carnival Beer",
            occasion_de="Rosenmontag",
            occasion_en="Shrove Monday (Rosenmontag)",
            style_de="Bayerisches Märzen",
            style_en="Bavarian Märzen",
            notes_de="Bernsteinfarbenes, süffiges Märzen für die Faschingszeit.",
            notes_en="Amber, drinkable Märzen brewed for Bavarian Carnival celebrations.",
            lead_time_weeks=10,
            shelf_life_weeks=14,
            date_rule="easter:-48",
            style_keywords=("märzen", "maerzen", "fasching", "festbier"),
        ),
        CalendarTemplateEntrySpec(
            key="starkbierzeit",
            season="spring",
            event_type="fest",
            title_de="Starkbierzeit (Fastenbock)",
            title_en="Strong Beer Season (Lenten Bock)",
            occasion_de="Josefitag (19. März)",
            occasion_en="St. Joseph's Day (March 19)",
            style_de="Doppelbock / Fastenbock",
            style_en="Doppelbock / Lenten Bock",
            notes_de="Traditioneller bayerischer Doppelbock zur Fastenzeit mit kräftiger Stammwürze.",
            notes_en="Traditional Bavarian Doppelbock for Lent with rich original gravity.",
            lead_time_weeks=16,
            shelf_life_weeks=26,
            date_rule="fixed:03:19",
            style_keywords=("doppelbock", "starkbier", "fastenbock", "salvator", "bock"),
        ),
        CalendarTemplateEntrySpec(
            key="osterfestbier",
            season="spring",
            event_type="fest",
            title_de="Osterfestbier",
            title_en="Easter Festbier",
            occasion_de="Ostersonntag",
            occasion_en="Easter Sunday",
            style_de="Helles Festbier / Export",
            style_en="Pale Festbier / Export",
            notes_de="Vollmundiges, goldenes Festbier für die Osterfeiertage.",
            notes_en="Full-bodied golden Festbier brewed for Easter holidays.",
            lead_time_weeks=10,
            shelf_life_weeks=14,
            date_rule="easter",
            style_keywords=("oster", "festbier", "export", "helles"),
        ),
        CalendarTemplateEntrySpec(
            key="maibock",
            season="spring",
            event_type="fest",
            title_de="Maibock",
            title_en="Maibock",
            occasion_de="Maifeiertag (1. Mai)",
            occasion_en="May Day (May 1)",
            style_de="Heller Bock (Maibock)",
            style_en="Pale Bock (Maibock)",
            notes_de="Heller, fein gehopfter Frühlingsbock zum Start in den Mai.",
            notes_en="Pale, delicately hopped spring bock welcoming May.",
            lead_time_weeks=12,
            shelf_life_weeks=18,
            date_rule="fixed:05:01",
            style_keywords=("maibock", "heller bock", "bock"),
        ),
        CalendarTemplateEntrySpec(
            key="pfingst_weissbier",
            season="spring",
            event_type="fest",
            title_de="Pfingst-Weißbier",
            title_en="Pentecost Wheat Beer",
            occasion_de="Pfingstsonntag",
            occasion_en="Pentecost Sunday",
            style_de="Bayerisches Hefeweißbier",
            style_en="Bavarian Hefeweizen",
            notes_de="Fruchtig-spritziges Hefeweißbier zum Start der Biergartensaison.",
            notes_en="Fruity, lively Hefeweizen for the start of beer garden season.",
            lead_time_weeks=4,
            shelf_life_weeks=8,
            date_rule="easter:49",
            style_keywords=("weißbier", "weissbier", "weizen", "hefeweizen"),
        ),
        CalendarTemplateEntrySpec(
            key="sommerbier",
            season="summer",
            event_type="fest",
            title_de="Sonnwend- & Sommerbier",
            title_en="Solstice & Summer Beer",
            occasion_de="Sommersonnenwende (21. Juni)",
            occasion_en="Summer Solstice (June 21)",
            style_de="Münchner Helles / Kellerbier",
            style_en="Munich Helles / Kellerbier",
            notes_de="Schlankes, erfrischendes Helles oder Zwickl für warme Sommerabende.",
            notes_en="Crisp, refreshing Munich Helles or Kellerbier for warm summer evenings.",
            lead_time_weeks=8,
            shelf_life_weeks=12,
            date_rule="fixed:06:21",
            style_keywords=("helles", "kellerbier", "zwickl", "sommer", "landbier"),
        ),
        CalendarTemplateEntrySpec(
            key="erntebier",
            season="summer",
            event_type="fest",
            title_de="Hochsommer- & Erntebier",
            title_en="Midsummer & Harvest Beer",
            occasion_de="Mariä Himmelfahrt (15. August)",
            occasion_en="Assumption Day (August 15)",
            style_de="Leichtes Weißbier / Bayerisches Pils",
            style_en="Light Wheat Beer / Bavarian Pilsner",
            notes_de="Leichtes, durstlöschendes Sommerbier mit feiner Hopfenblume zur Erntezeit.",
            notes_en="Light, thirst-quenching summer beer with crisp hop aroma for harvest season.",
            lead_time_weeks=6,
            shelf_life_weeks=10,
            date_rule="fixed:08:15",
            style_keywords=("pils", "leichtes weizen", "kristall", "sommer", "weißbier", "weizen"),
        ),
        CalendarTemplateEntrySpec(
            key="oktoberfest",
            season="autumn",
            event_type="fest",
            title_de="Oktoberfest / Wiesnbier",
            title_en="Oktoberfest / Wiesn Beer",
            occasion_de="Oktoberfest-Anstich",
            occasion_en="Oktoberfest Opening",
            style_de="Oktoberfestbier / Wiesn-Märzen",
            style_en="Oktoberfestbier / Wiesn Märzen",
            notes_de="Goldenes, süffiges Wiesnbier mit feiner Malzsüße und sauberer Kaltreifung.",
            notes_en="Golden, smooth Wiesnbier with clean malt sweetness and cold lagering.",
            lead_time_weeks=12,
            shelf_life_weeks=16,
            date_rule="oktoberfest_opening",
            style_keywords=("oktoberfest", "wiesn", "festbier", "märzen", "maerzen"),
        ),
        CalendarTemplateEntrySpec(
            key="kirchweihbier",
            season="autumn",
            event_type="fest",
            title_de="Kirchweih- & Kirtabier",
            title_en="Kirchweih Autumn Lager",
            occasion_de="Allerweltskirchweih (3. Sonntag im Oktober)",
            occasion_en="Allerweltskirchweih (3rd Sunday in October)",
            style_de="Kirchweihbier / Münchner Dunkel",
            style_en="Kirchweihbier / Munich Dunkel",
            notes_de="Kräftiges, malzaromatisches Herbstbier zum traditionellen Kirta-Essen.",
            notes_en="Malt-forward autumn lager brewed for traditional Bavarian Kirchweih feasts.",
            lead_time_weeks=10,
            shelf_life_weeks=14,
            date_rule="kirchweih",
            style_keywords=("kirchweih", "kirta", "dunkel", "landbier", "märzen"),
        ),
        CalendarTemplateEntrySpec(
            key="martini_bock",
            season="autumn",
            event_type="fest",
            title_de="Martini- & Adventsbock",
            title_en="St. Martin's & Advent Bock",
            occasion_de="Martinitag (11. November)",
            occasion_en="St. Martin's Day (November 11)",
            style_de="Dunkler Weizenbock / Winterbock",
            style_en="Dark Weizenbock / Winter Bock",
            notes_de="Wärmender, vollmundiger Weizenbock oder dunkler Bock für späte Herbstabende.",
            notes_en="Warming, full-bodied Weizenbock or dark bock for late autumn evenings.",
            lead_time_weeks=12,
            shelf_life_weeks=20,
            date_rule="fixed:11:11",
            style_keywords=("weizenbock", "adventsbock", "martini", "dunkler bock", "bock"),
        ),
        CalendarTemplateEntrySpec(
            key="weihnachtsfestbier",
            season="winter",
            event_type="fest",
            title_de="Weihnachtsfestbier",
            title_en="Christmas Festbier",
            occasion_de="Heiligabend (24. Dezember)",
            occasion_en="Christmas Eve (December 24)",
            style_de="Weihnachtsfestbier / Wintermärzen",
            style_en="Christmas Festbier / Winter Märzen",
            notes_de="Würziges, malzbetontes Festbier mit feiner Karamellnote für die Weihnachtsfeiertage.",
            notes_en="Malt-forward festive lager with subtle caramel notes for Christmas celebrations.",
            lead_time_weeks=12,
            shelf_life_weeks=16,
            date_rule="fixed:12:24",
            style_keywords=("weihnacht", "christmas", "wintermärzen", "festbier", "märzen"),
        ),
    ),
)

CALENDAR_TEMPLATES: tuple[CalendarTemplateSpec, ...] = (BAVARIAN_BEER_CALENDAR,)
CALENDAR_TEMPLATES_BY_ID: dict[str, CalendarTemplateSpec] = {
    tpl.id: tpl for tpl in CALENDAR_TEMPLATES
}


def get_calendar_template(template_id: str) -> CalendarTemplateSpec | None:
    """Look up a registered calendar template by its ID."""
    return CALENDAR_TEMPLATES_BY_ID.get(template_id)


def match_recipe_for_entry(
    entry: CalendarTemplateEntrySpec,
    recipes: list[tuple[int, str, str]],
) -> tuple[int, str] | None:
    """Find the best matching recipe (id, name) for a calendar template entry based on style/name keywords."""
    if not entry.style_keywords or not recipes:
        return None
    for kw in entry.style_keywords:
        kw_lower = kw.lower()
        for rec_id, rec_name, rec_style in recipes:
            haystack = f"{rec_style} {rec_name}".lower()
            if kw_lower in haystack:
                return (rec_id, rec_name)
    return None


def format_template_event_notes(entry: CalendarTemplateEntrySpec, lang: Literal["de", "en"]) -> str:
    """Build concise, human-readable notes for a calendar event created from a template."""
    if lang == "en":
        return f"Style: {entry.style_en} · {entry.occasion_en}. {entry.notes_en}"
    return f"Bierstil: {entry.style_de} · {entry.occasion_de}. {entry.notes_de}"
