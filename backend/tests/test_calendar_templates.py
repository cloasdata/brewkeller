from __future__ import annotations

from datetime import date

import pytest
from litestar.testing import AsyncTestClient

from brewkeller.services.calendar_templates import (
    BAVARIAN_BEER_CALENDAR,
    easter_sunday,
    kirchweih_date,
    oktoberfest_opening_date,
    resolve_template_date,
)


def test_bavarian_movable_dates_and_chronological_order() -> None:
    # Known reference Easter Sundays
    assert easter_sunday(2024) == date(2024, 3, 31)
    assert easter_sunday(2025) == date(2025, 4, 20)
    assert easter_sunday(2026) == date(2026, 4, 5)
    assert easter_sunday(2027) == date(2027, 3, 28)
    assert easter_sunday(2028) == date(2028, 4, 16)

    # Known Munich Oktoberfest opening Saturdays (15 days before 1st Sunday in October)
    assert oktoberfest_opening_date(2025) == date(2025, 9, 20)
    assert oktoberfest_opening_date(2026) == date(2026, 9, 19)
    assert oktoberfest_opening_date(2027) == date(2027, 9, 18)
    assert oktoberfest_opening_date(2028) == date(2028, 9, 16)

    # Known Bavarian Allerweltskirchweih dates (3rd Sunday in October)
    assert kirchweih_date(2026) == date(2026, 10, 18)
    assert kirchweih_date(2027) == date(2027, 10, 17)

    # Across a wide range of years (including early & late Easter), entries stay strictly ordered
    for year in range(2020, 2045):
        dates = [resolve_template_date(e.date_rule, year) for e in BAVARIAN_BEER_CALENDAR.entries]
        assert len(dates) == 12
        assert dates == sorted(dates)
        assert len(set(dates)) == len(dates)
        assert all(d.year == year for d in dates)


@pytest.mark.asyncio
async def test_calendar_templates_list_and_apply_bavarian_year(
    client: AsyncTestClient,
) -> None:
    # 1. Fetch Bavarian template for 2027
    resp = await client.get("/api/calendar/templates?year=2027")
    assert resp.status_code == 200
    templates = resp.json()
    assert len(templates) >= 1
    bav = next(t for t in templates if t["id"] == "bavarian_beer_calendar")
    assert bav["year"] == 2027
    assert bav["name_de"] == "Bayerischer Bierkalender"
    assert len(bav["entries"]) == 12

    by_key = {e["key"]: e for e in bav["entries"]}
    assert by_key["weihnachtsfestbier"]["event_date"] == "2027-12-24"
    assert by_key["weihnachtsfestbier"]["title_de"] == "Weihnachtsfestbier"
    assert by_key["maibock"]["event_date"] == "2027-05-01"
    assert by_key["osterfestbier"]["event_date"] == "2027-03-28"
    assert by_key["oktoberfest"]["event_date"] == "2027-09-18"
    assert by_key["kirchweihbier"]["event_date"] == "2027-10-17"
    assert by_key["weihnachtsfestbier"]["earliest_brew_date"] < by_key["weihnachtsfestbier"]["latest_brew_date"]

    # Seeded "Münchner Helles Klassik" recipe should be suggested for summer beer
    assert by_key["sommerbier"]["suggested_recipe_id"] is not None
    assert "Helles" in (by_key["sommerbier"]["suggested_recipe_name"] or "")

    # 2. Apply a subset of entries (Maibock, Oktoberfest, Weihnachtsfestbier) with recipe link
    helles_id = by_key["sommerbier"]["suggested_recipe_id"]
    apply_resp = await client.post(
        "/api/calendar/templates/bavarian_beer_calendar/apply",
        json={
            "year": 2027,
            "lang": "de",
            "planned_volume_l": 25.0,
            "is_recurring_yearly": True,
            "skip_existing": True,
            "entry_keys": ["maibock", "sommerbier", "oktoberfest", "weihnachtsfestbier"],
            "recipe_map": {"sommerbier": helles_id},
        },
    )
    assert apply_resp.status_code == 201
    applied = apply_resp.json()
    assert applied["created_count"] == 4
    assert applied["skipped_count"] == 0
    assert len(applied["created_events"]) == 4

    created_by_title = {ev["title"]: ev for ev in applied["created_events"]}
    assert "Weihnachtsfestbier" in created_by_title
    assert created_by_title["Weihnachtsfestbier"]["planned_volume_l"] == 25.0
    assert created_by_title["Weihnachtsfestbier"]["is_recurring_yearly"] is True
    assert "Weihnachtsfestbier" in created_by_title["Weihnachtsfestbier"]["notes"]
    assert created_by_title["Sonnwend- & Sommerbier"]["recipe_id"] == helles_id

    # 3. Template listing now marks those 4 entries as already_exists
    refetch = (await client.get("/api/calendar/templates?year=2027")).json()
    refetch_bav = next(t for t in refetch if t["id"] == "bavarian_beer_calendar")
    existing_keys = {e["key"] for e in refetch_bav["entries"] if e["already_exists"]}
    assert existing_keys == {"maibock", "sommerbier", "oktoberfest", "weihnachtsfestbier"}

    # 4. Applying the full template with skip_existing=True adds only the remaining 8 entries
    apply_rest = await client.post(
        "/api/calendar/templates/bavarian_beer_calendar/apply",
        json={
            "year": 2027,
            "lang": "de",
            "planned_volume_l": 20.0,
            "is_recurring_yearly": True,
            "skip_existing": True,
        },
    )
    assert apply_rest.status_code == 201
    rest_body = apply_rest.json()
    assert rest_body["created_count"] == 8
    assert rest_body["skipped_count"] == 4

    # 5. Overview includes all 12 created events and Gantt tracks
    overview = (await client.get("/api/calendar")).json()
    titles_2027 = {
        ev["title"] for ev in overview["events"] if ev["event_date"].startswith("2027-")
    }
    expected_bavarian_titles = {e.title_de for e in BAVARIAN_BEER_CALENDAR.entries}
    assert expected_bavarian_titles.issubset(titles_2027)
    assert "Weihnachtsfestbier" in titles_2027
    assert "Oktoberfest / Wiesnbier" in titles_2027

    # 6. Validation errors: unknown template, unknown key, unknown recipe, out-of-range year
    bad_tpl = await client.post(
        "/api/calendar/templates/nonexistent/apply",
        json={"year": 2027},
    )
    assert bad_tpl.status_code == 404

    bad_key = await client.post(
        "/api/calendar/templates/bavarian_beer_calendar/apply",
        json={"year": 2027, "entry_keys": ["does_not_exist"]},
    )
    assert bad_key.status_code == 400

    bad_recipe = await client.post(
        "/api/calendar/templates/bavarian_beer_calendar/apply",
        json={"year": 2028, "entry_keys": ["maibock"], "recipe_map": {"maibock": 999999}},
    )
    assert bad_recipe.status_code == 400

    bad_year = await client.get("/api/calendar/templates?year=1800")
    assert bad_year.status_code == 400


@pytest.mark.asyncio
async def test_calendar_template_apply_english_locale(client: AsyncTestClient) -> None:
    apply_en = await client.post(
        "/api/calendar/templates/bavarian_beer_calendar/apply",
        json={
            "year": 2028,
            "lang": "en",
            "planned_volume_l": 30.0,
            "entry_keys": ["weihnachtsfestbier", "pfingst_weissbier"],
        },
    )
    assert apply_en.status_code == 201
    body = apply_en.json()
    assert body["created_count"] == 2
    titles = {ev["title"] for ev in body["created_events"]}
    assert titles == {"Christmas Festbier", "Pentecost Wheat Beer"}
    for ev in body["created_events"]:
        assert ev["notes"].startswith("Style: ")
