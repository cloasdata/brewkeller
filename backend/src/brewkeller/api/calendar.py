from datetime import date, timedelta
from typing import Any, ClassVar

from litestar import Controller, Request, delete, get, patch, post
from litestar.exceptions import ClientException, NotFoundException
from litestar.status_codes import HTTP_201_CREATED
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.models import Brew, BrewCalendarEvent, Order, Recipe
from brewkeller.schemas import (
    CalendarEventCreate,
    CalendarEventRead,
    CalendarEventUpdate,
    CalendarOverviewRead,
    CalendarTemplateApplyRequest,
    CalendarTemplateApplyResponse,
    CalendarTemplateEntryRead,
    CalendarTemplateRead,
    CalendarTimelineItem,
    CalendarTrackItem,
    CalendarTrackMilestone,
    CalendarTrackSegment,
)
from brewkeller.services.brewing_math import calculate_brew_window
from brewkeller.services.calculation_service import compute_calculations
from brewkeller.services.calendar_templates import (
    CALENDAR_TEMPLATES,
    format_template_event_notes,
    get_calendar_template,
    match_recipe_for_entry,
    resolve_template_date,
)

_EVENT_TYPE_LABELS: dict[str, tuple[str, str]] = {
    "fest": ("Fest", "Celebration"),
    "verkostung": ("Verkostung", "Tasting"),
    "wettbewerb": ("Wettbewerb", "Competition"),
    "lieferung": ("Lieferung", "Delivery"),
    "sonstiges": ("Termin", "Event"),
}

_REMINDER_PRIORITY: dict[str, int] = {
    "overdue": 0,
    "in_window": 1,
    "upcoming": 2,
}


def _plural_weeks_de(weeks: int) -> str:
    return "Woche" if weeks == 1 else "Wochen"


def _plural_weeks_en(weeks: int) -> str:
    return "week" if weeks == 1 else "weeks"


def _plural_days_de(days: int) -> str:
    return "Tag" if days == 1 else "Tage"


def _plural_days_en(days: int) -> str:
    return "day" if days == 1 else "days"


def _to_event_read(ev: BrewCalendarEvent, today: date) -> CalendarEventRead:
    brew_started = ev.brew is not None and ev.brew.status in (
        "brautag",
        "gaerung",
        "reifung",
        "abgefuellt",
        "verbraucht",
    )
    linked_brew_date = ev.brew.brewed_at.date() if (ev.brew is not None and ev.brew.brewed_at) else None
    win = calculate_brew_window(
        target_date=ev.event_date,
        lead_time_weeks=ev.lead_time_weeks,
        shelf_life_weeks=ev.shelf_life_weeks,
        today=today,
        linked_brew_date=linked_brew_date,
        linked_brew_started=brew_started,
    )
    return CalendarEventRead(
        id=ev.id,
        title=ev.title,
        event_type=ev.event_type,  # type: ignore[arg-type]
        event_date=ev.event_date,
        lead_time_weeks=ev.lead_time_weeks,
        shelf_life_weeks=ev.shelf_life_weeks,
        planned_volume_l=ev.planned_volume_l,
        is_recurring_yearly=ev.is_recurring_yearly,
        recipe_id=ev.recipe_id,
        brew_id=ev.brew_id,
        consumed_volume_l=ev.consumed_volume_l,
        guests_count=ev.guests_count,
        feedback_rating=ev.feedback_rating,
        feedback_notes=ev.feedback_notes,
        notes=ev.notes,
        brew_reminder_date=win.latest_brew_date,
        earliest_brew_date=win.earliest_brew_date,
        latest_brew_date=win.latest_brew_date,
        window_status=win.window_status,  # type: ignore[arg-type]
        reminder_active=win.reminder_active,
        days_until_event=win.days_until_target,
        days_until_window_open=win.days_until_window_open,
        days_until_latest_brew=win.days_until_latest_brew,
        brew_fit_status=win.brew_fit_status,  # type: ignore[arg-type]
        brew_fit_delta_days=win.brew_fit_delta_days,
        brew_date=linked_brew_date,
        recipe_name=ev.recipe.name if ev.recipe else None,
        brew_name=ev.brew.name if ev.brew else None,
        brew_number=ev.brew.brew_number if ev.brew else None,
        brew_status=ev.brew.status if ev.brew else None,
        created_at=ev.created_at,
        updated_at=ev.updated_at,
    )


class CalendarController(Controller):
    path = "/api/calendar"
    tags: ClassVar[list[str]] = ["Brew Calendar"]

    @get("/")
    async def overview(
        self,
        request: Request[Any, Any, Any],
        session: AsyncSession,
    ) -> CalendarOverviewRead:
        today = date.today()
        is_master = getattr(request.state, "auth_role", "braumeister") == "braumeister"
        events = list(
            (await session.execute(select(BrewCalendarEvent).order_by(BrewCalendarEvent.event_date.asc())))
            .scalars()
            .all()
        )
        brews = list((await session.execute(select(Brew).order_by(Brew.brew_number.desc()))).scalars().all())
        orders = (
            list((await session.execute(select(Order).order_by(Order.due_date.asc()))).scalars().all())
            if is_master
            else []
        )

        event_reads = [_to_event_read(ev, today) for ev in events]
        timeline: list[CalendarTimelineItem] = []
        reminders: list[CalendarTimelineItem] = []
        tracks: list[CalendarTrackItem] = []

        # 1. Events, tastings, brew windows & Gantt tracks
        for ev in event_reads:
            ev_type_de, ev_type_en = _EVENT_TYPE_LABELS.get(ev.event_type, ("Termin", "Event"))
            sub_de = (
                f"Sud #{ev.brew_number} {ev.brew_name}"
                if ev.brew_name
                else (f"Rezept: {ev.recipe_name}" if ev.recipe_name else ev_type_de)
            )
            sub_en = (
                f"Brew #{ev.brew_number} {ev.brew_name}"
                if ev.brew_name
                else (f"Recipe: {ev.recipe_name}" if ev.recipe_name else ev_type_en)
            )
            link_path = (
                f"/sude/{ev.brew_id}"
                if ev.brew_id
                else (f"/rezepte/{ev.recipe_id}" if ev.recipe_id else None)
            )

            timeline.append(
                CalendarTimelineItem(
                    id=f"event-{ev.id}",
                    kind="event",
                    date=ev.event_date,
                    title=ev.title,
                    title_en=ev.title,
                    subtitle=sub_de,
                    subtitle_en=sub_en,
                    status=ev.event_type,
                    window_status=ev.window_status,
                    link_path=link_path,
                    volume_l=ev.planned_volume_l,
                    event_id=ev.id,
                    brew_id=ev.brew_id,
                )
            )

            brew_done = ev.brew_status in ("brautag", "gaerung", "reifung", "abgefuellt", "verbraucht")
            has_window = ev.shelf_life_weeks > 0 and ev.earliest_brew_date < ev.latest_brew_date

            if has_window:
                shelf_de = _plural_weeks_de(ev.shelf_life_weeks)
                shelf_en = _plural_weeks_en(ev.shelf_life_weeks)
                timeline.append(
                    CalendarTimelineItem(
                        id=f"event-win-{ev.id}",
                        kind="brew_window_open",
                        date=ev.earliest_brew_date,
                        end_date=ev.latest_brew_date,
                        earliest_brew_date=ev.earliest_brew_date,
                        latest_brew_date=ev.latest_brew_date,
                        window_status=ev.window_status,
                        title=f"Braufenster öffnet: „{ev.title}“",
                        title_en=f'Brew window opens: "{ev.title}"',
                        subtitle=(
                            f"Spätestens bis {ev.latest_brew_date.strftime('%d.%m.%Y')} "
                            f"({ev.shelf_life_weeks} {shelf_de} Frischefenster)"
                        ),
                        subtitle_en=(
                            f"Brew by {ev.latest_brew_date.isoformat()} "
                            f"({ev.shelf_life_weeks} {shelf_en} freshness window)"
                        ),
                        status="erledigt" if brew_done else ev.window_status,
                        link_path=f"/rezepte/{ev.recipe_id}" if ev.recipe_id else "/rezepte",
                        volume_l=ev.planned_volume_l,
                        event_id=ev.id,
                    )
                )

            if ev.lead_time_weeks > 0 or has_window:
                wk_de = _plural_weeks_de(ev.lead_time_weeks)
                wk_en = _plural_weeks_en(ev.lead_time_weeks)
                if has_window:
                    rem_title_de = f"Spätester Brautag: „{ev.title}“"
                    rem_title_en = f'Latest brew day: "{ev.title}"'
                    rem_sub_de = (
                        f"Braufenster {ev.earliest_brew_date.strftime('%d.%m.%Y')} bis "
                        f"{ev.latest_brew_date.strftime('%d.%m.%Y')} · Termin am {ev.event_date.strftime('%d.%m.%Y')}"
                    )
                    rem_sub_en = (
                        f"Brew window {ev.earliest_brew_date.isoformat()} to "
                        f"{ev.latest_brew_date.isoformat()} · Event on {ev.event_date.isoformat()}"
                    )
                else:
                    rem_title_de = f"Braustart für „{ev.title}“"
                    rem_title_en = f'Start brewing for "{ev.title}"'
                    rem_sub_de = f"{ev.lead_time_weeks} {wk_de} Vorlauf bis {ev.event_date.strftime('%d.%m.%Y')}"
                    rem_sub_en = f"{ev.lead_time_weeks} {wk_en} lead time before {ev.event_date.isoformat()}"

                rem = CalendarTimelineItem(
                    id=f"event-rem-{ev.id}",
                    kind="brew_reminder",
                    date=ev.latest_brew_date,
                    end_date=ev.latest_brew_date,
                    earliest_brew_date=ev.earliest_brew_date,
                    latest_brew_date=ev.latest_brew_date,
                    window_status=ev.window_status,
                    title=rem_title_de,
                    title_en=rem_title_en,
                    subtitle=rem_sub_de,
                    subtitle_en=rem_sub_en,
                    status="erledigt" if brew_done else "erinnerung",
                    link_path=f"/rezepte/{ev.recipe_id}" if ev.recipe_id else "/rezepte",
                    volume_l=ev.planned_volume_l,
                    event_id=ev.id,
                )
                timeline.append(rem)
                if ev.reminder_active:
                    reminders.append(rem)

            # Build Gantt track for this event
            ev_segments: list[CalendarTrackSegment] = []
            if has_window:
                shelf_de = _plural_weeks_de(ev.shelf_life_weeks)
                shelf_en = _plural_weeks_en(ev.shelf_life_weeks)
                ev_segments.append(
                    CalendarTrackSegment(
                        kind="brew_window",
                        start_date=ev.earliest_brew_date,
                        end_date=ev.latest_brew_date,
                        label=f"Braufenster ({ev.shelf_life_weeks} {shelf_de})",
                        label_en=f"Brew window ({ev.shelf_life_weeks} {shelf_en})",
                    )
                )
            if ev.lead_time_weeks > 0 and ev.latest_brew_date < ev.event_date:
                lead_de = _plural_weeks_de(ev.lead_time_weeks)
                lead_en = _plural_weeks_en(ev.lead_time_weeks)
                ev_segments.append(
                    CalendarTrackSegment(
                        kind="lead_time",
                        start_date=ev.latest_brew_date,
                        end_date=ev.event_date,
                        label=f"Gärung und Reifung ({ev.lead_time_weeks} {lead_de})",
                        label_en=f"Fermentation and maturation ({ev.lead_time_weeks} {lead_en})",
                    )
                )

            ev_milestones: list[CalendarTrackMilestone] = [
                CalendarTrackMilestone(
                    kind="event",
                    date=ev.event_date,
                    label=f"{ev_type_de}: {ev.title}",
                    label_en=f"{ev_type_en}: {ev.title}",
                )
            ]
            if ev.brew_date is not None:
                ev_milestones.append(
                    CalendarTrackMilestone(
                        kind="linked_brew",
                        date=ev.brew_date,
                        label=f"Sud #{ev.brew_number} {ev.brew_name or ''}".strip(),
                        label_en=f"Brew #{ev.brew_number} {ev.brew_name or ''}".strip(),
                    )
                )

            ev_dates = [ev.earliest_brew_date, ev.latest_brew_date, ev.event_date]
            if ev.brew_date is not None:
                ev_dates.append(ev.brew_date)
            tracks.append(
                CalendarTrackItem(
                    id=f"track-event-{ev.id}",
                    track_type="event",
                    title=ev.title,
                    title_en=ev.title,
                    subtitle=sub_de,
                    subtitle_en=sub_en,
                    status=ev.event_type,
                    window_status=ev.window_status,
                    brew_fit_status=ev.brew_fit_status,
                    brew_fit_delta_days=ev.brew_fit_delta_days,
                    volume_l=ev.planned_volume_l,
                    link_path=link_path,
                    event_id=ev.id,
                    brew_id=ev.brew_id,
                    start_date=min(ev_dates),
                    end_date=max(ev_dates),
                    segments=ev_segments,
                    milestones=ev_milestones,
                )
            )

        # 2. Brews (planned/actual brew day, packaging, maturation & freshness window)
        for b in brews:
            if not b.brewed_at and not b.bottled_at:
                continue
            calc = compute_calculations(b)
            fp = calc.fermentation_plan
            ferm_temp_str = f"{fp.effective_fermentation_temp_c:g} °C"
            mat_temp_str = f"{fp.effective_maturation_temp_c:g} °C"
            ferm_days_de = _plural_days_de(fp.effective_fermentation_days)
            ferm_days_en = _plural_days_en(fp.effective_fermentation_days)
            mat_days_de = _plural_days_de(fp.effective_maturation_days)
            mat_days_en = _plural_days_en(fp.effective_maturation_days)

            brew_segments: list[CalendarTrackSegment] = []
            brew_milestones: list[CalendarTrackMilestone] = []
            brew_dates: list[date] = []

            brew_day_date: date | None = None
            if b.brewed_at:
                brew_day_date = b.brewed_at.date()
                brew_dates.append(brew_day_date)
                prefix_de = "Geplanter Brautag" if b.status == "geplant" else "Brautag"
                prefix_en = "Planned Brew Day" if b.status == "geplant" else "Brew Day"
                timeline.append(
                    CalendarTimelineItem(
                        id=f"brew-day-{b.id}",
                        kind="brew_day",
                        date=brew_day_date,
                        title=f"{prefix_de}: #{b.brew_number} {b.name}",
                        title_en=f"{prefix_en}: #{b.brew_number} {b.name}",
                        subtitle=(
                            f"{b.style or 'Sud'} · {b.target_volume_l:.0f} L · "
                            f"Gärung {fp.effective_fermentation_days} {ferm_days_de} bei {ferm_temp_str}"
                        ),
                        subtitle_en=(
                            f"{b.style or 'Brew'} · {b.target_volume_l:.0f} L · "
                            f"Fermentation {fp.effective_fermentation_days} {ferm_days_en} at {ferm_temp_str}"
                        ),
                        status=b.status,
                        link_path=f"/sude/{b.id}",
                        volume_l=b.target_volume_l,
                        brew_id=b.id,
                    )
                )
                brew_milestones.append(
                    CalendarTrackMilestone(
                        kind="brew_day",
                        date=brew_day_date,
                        label=prefix_de,
                        label_en=prefix_en,
                    )
                )

            bottling_date: date | None = None
            if b.bottled_at:
                bottling_date = b.bottled_at.date()
                brew_dates.append(bottling_date)
                timeline.append(
                    CalendarTimelineItem(
                        id=f"brew-bottling-{b.id}",
                        kind="brew_bottling",
                        date=bottling_date,
                        title=f"Abgefüllt: #{b.brew_number} {b.name}",
                        title_en=f"Packaged: #{b.brew_number} {b.name}",
                        subtitle=(
                            f"{(b.bottled_volume_l or b.target_volume_l):.1f} L · "
                            f"Reifung {fp.effective_maturation_days} {mat_days_de} bei {mat_temp_str}"
                        ),
                        subtitle_en=(
                            f"{(b.bottled_volume_l or b.target_volume_l):.1f} L · "
                            f"Maturation {fp.effective_maturation_days} {mat_days_en} at {mat_temp_str}"
                        ),
                        status=b.status,
                        link_path=f"/sude/{b.id}",
                        volume_l=b.bottled_volume_l or b.target_volume_l,
                        brew_id=b.id,
                    )
                )
                brew_milestones.append(
                    CalendarTrackMilestone(
                        kind="bottling",
                        date=bottling_date,
                        label="Abgefüllt",
                        label_en="Packaged",
                    )
                )
            elif brew_day_date is not None:
                bottling_date = brew_day_date + timedelta(days=fp.effective_fermentation_days)
                brew_dates.append(bottling_date)
                timeline.append(
                    CalendarTimelineItem(
                        id=f"brew-bottling-{b.id}",
                        kind="brew_bottling",
                        date=bottling_date,
                        title=f"Geplante Abfüllung: #{b.brew_number} {b.name}",
                        title_en=f"Planned Packaging: #{b.brew_number} {b.name}",
                        subtitle=(
                            f"Nach {fp.effective_fermentation_days} Tagen Hauptgärung bei {ferm_temp_str}"
                        ),
                        subtitle_en=(
                            f"After {fp.effective_fermentation_days} {ferm_days_en} primary fermentation at {ferm_temp_str}"
                        ),
                        status=b.status,
                        link_path=f"/sude/{b.id}",
                        volume_l=b.target_volume_l,
                        brew_id=b.id,
                    )
                )
                brew_milestones.append(
                    CalendarTrackMilestone(
                        kind="bottling",
                        date=bottling_date,
                        label="Geplante Abfüllung",
                        label_en="Planned packaging",
                    )
                )

            if brew_day_date is not None and bottling_date is not None and bottling_date > brew_day_date:
                brew_segments.append(
                    CalendarTrackSegment(
                        kind="fermentation",
                        start_date=brew_day_date,
                        end_date=bottling_date,
                        label=f"Hauptgärung ({fp.effective_fermentation_days} {ferm_days_de} bei {ferm_temp_str})",
                        label_en=f"Primary fermentation ({fp.effective_fermentation_days} {ferm_days_en} at {ferm_temp_str})",
                    )
                )

            ready_date: date | None = None
            if bottling_date is not None and fp.effective_maturation_days > 0:
                ready_date = bottling_date + timedelta(days=fp.effective_maturation_days)
                brew_dates.append(ready_date)
                ready_prefix_de = "Trinkreif" if b.bottled_at else "Voraussichtlich trinkreif"
                ready_prefix_en = "Ready to Drink" if b.bottled_at else "Expected Ready"
                timeline.append(
                    CalendarTimelineItem(
                        id=f"brew-ready-{b.id}",
                        kind="brew_ready",
                        date=ready_date,
                        title=f"{ready_prefix_de}: #{b.brew_number} {b.name}",
                        title_en=f"{ready_prefix_en}: #{b.brew_number} {b.name}",
                        subtitle=(
                            f"+{fp.effective_maturation_days} {mat_days_de} Reifung bei {mat_temp_str} "
                            f"(ab Abfüllung {bottling_date.strftime('%d.%m.%Y')})"
                        ),
                        subtitle_en=(
                            f"+{fp.effective_maturation_days} {mat_days_en} maturation at {mat_temp_str} "
                            f"(from packaging {bottling_date.isoformat()})"
                        ),
                        status=b.status,
                        link_path=f"/sude/{b.id}",
                        volume_l=b.bottled_volume_l or b.target_volume_l,
                        brew_id=b.id,
                    )
                )
                brew_segments.append(
                    CalendarTrackSegment(
                        kind="maturation",
                        start_date=bottling_date,
                        end_date=ready_date,
                        label=f"Reifung ({fp.effective_maturation_days} {mat_days_de} bei {mat_temp_str})",
                        label_en=f"Maturation ({fp.effective_maturation_days} {mat_days_en} at {mat_temp_str})",
                    )
                )
                brew_milestones.append(
                    CalendarTrackMilestone(
                        kind="ready",
                        date=ready_date,
                        label=ready_prefix_de,
                        label_en=ready_prefix_en,
                    )
                )
            elif bottling_date is not None:
                ready_date = bottling_date

            if ready_date is not None and fp.effective_shelf_life_weeks > 0:
                best_before_est = ready_date + timedelta(weeks=fp.effective_shelf_life_weeks)
                brew_dates.append(best_before_est)
                shelf_de = _plural_weeks_de(fp.effective_shelf_life_weeks)
                shelf_en = _plural_weeks_en(fp.effective_shelf_life_weeks)
                timeline.append(
                    CalendarTimelineItem(
                        id=f"brew-fresh-{b.id}",
                        kind="brew_best_before",
                        date=best_before_est,
                        title=f"Frischefenster endet: #{b.brew_number} {b.name}",
                        title_en=f"Freshness window ends: #{b.brew_number} {b.name}",
                        subtitle=(
                            f"+{fp.effective_shelf_life_weeks} {shelf_de} ab Trinkreife "
                            f"({ready_date.strftime('%d.%m.%Y')})"
                        ),
                        subtitle_en=(
                            f"+{fp.effective_shelf_life_weeks} {shelf_en} from ready date "
                            f"({ready_date.isoformat()})"
                        ),
                        status=b.status,
                        link_path=f"/sude/{b.id}",
                        volume_l=b.bottled_volume_l or b.target_volume_l,
                        brew_id=b.id,
                    )
                )
                brew_segments.append(
                    CalendarTrackSegment(
                        kind="freshness",
                        start_date=ready_date,
                        end_date=best_before_est,
                        label=f"Frischefenster ({fp.effective_shelf_life_weeks} {shelf_de})",
                        label_en=f"Freshness window ({fp.effective_shelf_life_weeks} {shelf_en})",
                    )
                )
                brew_milestones.append(
                    CalendarTrackMilestone(
                        kind="best_before",
                        date=best_before_est,
                        label="Optimal bis",
                        label_en="Optimal until",
                    )
                )

            if brew_dates:
                tracks.append(
                    CalendarTrackItem(
                        id=f"track-brew-{b.id}",
                        track_type="brew",
                        title=f"#{b.brew_number} {b.name}",
                        title_en=f"#{b.brew_number} {b.name}",
                        subtitle=b.style or "Sud",
                        subtitle_en=b.style or "Brew",
                        status=b.status,
                        volume_l=b.bottled_volume_l or b.target_volume_l,
                        link_path=f"/sude/{b.id}",
                        brew_id=b.id,
                        start_date=min(brew_dates),
                        end_date=max(brew_dates),
                        segments=brew_segments,
                        milestones=brew_milestones,
                    )
                )

        # 3. Orders & associated brew windows
        for o in orders:
            if o.status == "storniert":
                continue
            cust_name = o.customer.name if o.customer else (o.customer_name_fallback or "Kunde")
            cust_name_en = o.customer.name if o.customer else (o.customer_name_fallback or "Customer")
            order_brew_started = o.status in ("gebraut", "geliefert", "abgeschlossen") or (
                o.brew is not None
                and o.brew.status in ("brautag", "gaerung", "reifung", "abgefuellt", "verbraucht")
            )
            order_brew_date = o.brew.brewed_at.date() if (o.brew is not None and o.brew.brewed_at) else None
            owin = calculate_brew_window(
                target_date=o.due_date,
                lead_time_weeks=o.lead_time_weeks,
                shelf_life_weeks=o.shelf_life_weeks,
                today=today,
                linked_brew_date=order_brew_date,
                linked_brew_started=order_brew_started,
            )

            timeline.append(
                CalendarTimelineItem(
                    id=f"order-{o.id}",
                    kind="order_due",
                    date=o.due_date,
                    window_status=owin.window_status,  # type: ignore[arg-type]
                    title=f"Bestellung: {o.title}",
                    title_en=f"Order: {o.title}",
                    subtitle=f"{cust_name} · {o.quantity_l:.0f} {o.unit_label}",
                    subtitle_en=f"{cust_name_en} · {o.quantity_l:.0f} {o.unit_label}",
                    status=o.status,
                    link_path="/crm",
                    volume_l=o.quantity_l,
                    order_id=o.id,
                )
            )

            o_has_window = o.shelf_life_weeks > 0 and owin.earliest_brew_date < owin.latest_brew_date
            if o.status in ("offen", "in_planung"):
                if o_has_window:
                    o_shelf_de = _plural_weeks_de(o.shelf_life_weeks)
                    o_shelf_en = _plural_weeks_en(o.shelf_life_weeks)
                    timeline.append(
                        CalendarTimelineItem(
                            id=f"order-win-{o.id}",
                            kind="order_window_open",
                            date=owin.earliest_brew_date,
                            end_date=owin.latest_brew_date,
                            earliest_brew_date=owin.earliest_brew_date,
                            latest_brew_date=owin.latest_brew_date,
                            window_status=owin.window_status,  # type: ignore[arg-type]
                            title=f"Braufenster öffnet: {o.title} ({cust_name})",
                            title_en=f"Brew window opens: {o.title} ({cust_name_en})",
                            subtitle=(
                                f"Spätestens bis {owin.latest_brew_date.strftime('%d.%m.%Y')} "
                                f"({o.shelf_life_weeks} {o_shelf_de} Frischefenster)"
                            ),
                            subtitle_en=(
                                f"Brew by {owin.latest_brew_date.isoformat()} "
                                f"({o.shelf_life_weeks} {o_shelf_en} freshness window)"
                            ),
                            status=o.status,
                            link_path=f"/rezepte/{o.recipe_id}" if o.recipe_id else "/crm",
                            volume_l=o.quantity_l,
                            order_id=o.id,
                        )
                    )

                if o.lead_time_weeks > 0 or o_has_window:
                    wk_de = _plural_weeks_de(o.lead_time_weeks)
                    wk_en = _plural_weeks_en(o.lead_time_weeks)
                    if o_has_window:
                        o_rem_sub_de = (
                            f"Braufenster {owin.earliest_brew_date.strftime('%d.%m.%Y')} bis "
                            f"{owin.latest_brew_date.strftime('%d.%m.%Y')} · Liefertermin {o.due_date.strftime('%d.%m.%Y')}"
                        )
                        o_rem_sub_en = (
                            f"Brew window {owin.earliest_brew_date.isoformat()} to "
                            f"{owin.latest_brew_date.isoformat()} · Due on {o.due_date.isoformat()}"
                        )
                    else:
                        o_rem_sub_de = f"{o.lead_time_weeks} {wk_de} Vorlauf bis {o.due_date.strftime('%d.%m.%Y')}"
                        o_rem_sub_en = f"{o.lead_time_weeks} {wk_en} lead time before {o.due_date.isoformat()}"

                    o_rem = CalendarTimelineItem(
                        id=f"order-rem-{o.id}",
                        kind="order_reminder",
                        date=owin.latest_brew_date,
                        end_date=owin.latest_brew_date,
                        earliest_brew_date=owin.earliest_brew_date,
                        latest_brew_date=owin.latest_brew_date,
                        window_status=owin.window_status,  # type: ignore[arg-type]
                        title=f"Brauen für Bestellung „{o.title}“ ({cust_name})",
                        title_en=f'Brew for order "{o.title}" ({cust_name_en})',
                        subtitle=o_rem_sub_de,
                        subtitle_en=o_rem_sub_en,
                        status=o.status,
                        link_path=f"/rezepte/{o.recipe_id}" if o.recipe_id else "/crm",
                        volume_l=o.quantity_l,
                        order_id=o.id,
                    )
                    timeline.append(o_rem)
                    if owin.reminder_active:
                        reminders.append(o_rem)

            # Build Gantt track for this order
            o_segments: list[CalendarTrackSegment] = []
            if o_has_window:
                o_shelf_de = _plural_weeks_de(o.shelf_life_weeks)
                o_shelf_en = _plural_weeks_en(o.shelf_life_weeks)
                o_segments.append(
                    CalendarTrackSegment(
                        kind="brew_window",
                        start_date=owin.earliest_brew_date,
                        end_date=owin.latest_brew_date,
                        label=f"Braufenster ({o.shelf_life_weeks} {o_shelf_de})",
                        label_en=f"Brew window ({o.shelf_life_weeks} {o_shelf_en})",
                    )
                )
            if o.lead_time_weeks > 0 and owin.latest_brew_date < o.due_date:
                o_lead_de = _plural_weeks_de(o.lead_time_weeks)
                o_lead_en = _plural_weeks_en(o.lead_time_weeks)
                o_segments.append(
                    CalendarTrackSegment(
                        kind="lead_time",
                        start_date=owin.latest_brew_date,
                        end_date=o.due_date,
                        label=f"Vorlauf ({o.lead_time_weeks} {o_lead_de})",
                        label_en=f"Lead time ({o.lead_time_weeks} {o_lead_en})",
                    )
                )
            o_milestones: list[CalendarTrackMilestone] = [
                CalendarTrackMilestone(
                    kind="order_due",
                    date=o.due_date,
                    label=f"Liefertermin: {o.title}",
                    label_en=f"Due date: {o.title}",
                )
            ]
            if order_brew_date is not None and o.brew is not None:
                o_milestones.append(
                    CalendarTrackMilestone(
                        kind="linked_brew",
                        date=order_brew_date,
                        label=f"Sud #{o.brew.brew_number} {o.brew.name}",
                        label_en=f"Brew #{o.brew.brew_number} {o.brew.name}",
                    )
                )
            o_dates = [owin.earliest_brew_date, owin.latest_brew_date, o.due_date]
            if order_brew_date is not None:
                o_dates.append(order_brew_date)
            tracks.append(
                CalendarTrackItem(
                    id=f"track-order-{o.id}",
                    track_type="order",
                    title=o.title,
                    title_en=o.title,
                    subtitle=f"{cust_name} · {o.quantity_l:.0f} {o.unit_label}",
                    subtitle_en=f"{cust_name_en} · {o.quantity_l:.0f} {o.unit_label}",
                    status=o.status,
                    window_status=owin.window_status,  # type: ignore[arg-type]
                    brew_fit_status=owin.brew_fit_status,  # type: ignore[arg-type]
                    brew_fit_delta_days=owin.brew_fit_delta_days,
                    volume_l=o.quantity_l,
                    link_path=f"/sude/{o.brew_id}" if o.brew_id else "/crm",
                    brew_id=o.brew_id,
                    order_id=o.id,
                    start_date=min(o_dates),
                    end_date=max(o_dates),
                    segments=o_segments,
                    milestones=o_milestones,
                )
            )

        timeline.sort(key=lambda item: item.date)
        reminders.sort(
            key=lambda item: (
                _REMINDER_PRIORITY.get(item.window_status or "", 9),
                item.date,
            )
        )
        tracks.sort(key=lambda t: (t.start_date, t.end_date, t.title.lower()))

        return CalendarOverviewRead(
            events=event_reads,
            timeline=timeline,
            active_reminders=reminders,
            tracks=tracks,
        )

    @post("/events", status_code=HTTP_201_CREATED)
    async def create_event(
        self, session: AsyncSession, data: CalendarEventCreate
    ) -> CalendarEventRead:
        ev = BrewCalendarEvent(**data.model_dump())
        session.add(ev)
        await session.flush()
        stmt = (
            select(BrewCalendarEvent)
            .where(BrewCalendarEvent.id == ev.id)
            .execution_options(populate_existing=True)
        )
        reloaded = (await session.execute(stmt)).scalar_one()
        return _to_event_read(reloaded, date.today())

    @patch("/events/{event_id:int}")
    async def update_event(
        self, session: AsyncSession, event_id: int, data: CalendarEventUpdate
    ) -> CalendarEventRead:
        ev = await session.get(BrewCalendarEvent, event_id)
        if ev is None:
            raise NotFoundException(detail="Calendar event not found.")
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(ev, k, v)
        await session.flush()
        stmt = (
            select(BrewCalendarEvent)
            .where(BrewCalendarEvent.id == ev.id)
            .execution_options(populate_existing=True)
        )
        reloaded = (await session.execute(stmt)).scalar_one()
        return _to_event_read(reloaded, date.today())

    @delete("/events/{event_id:int}")
    async def delete_event(self, session: AsyncSession, event_id: int) -> None:
        ev = await session.get(BrewCalendarEvent, event_id)
        if ev is None:
            raise NotFoundException(detail="Calendar event not found.")
        await session.delete(ev)
        await session.flush()

    @get("/templates")
    async def list_templates(
        self,
        session: AsyncSession,
        year: int | None = None,
    ) -> list[CalendarTemplateRead]:
        today = date.today()
        target_year = today.year if year is None else year
        if target_year < 2000 or target_year > 2100:
            raise ClientException(detail="Year must be between 2000 and 2100.")

        existing_rows = (
            await session.execute(
                select(BrewCalendarEvent.event_date, BrewCalendarEvent.title).where(
                    BrewCalendarEvent.event_date >= date(target_year, 1, 1),
                    BrewCalendarEvent.event_date <= date(target_year, 12, 31),
                )
            )
        ).all()
        existing_pairs = {
            (row[0], (row[1] or "").strip().lower()) for row in existing_rows
        }

        recipe_rows = [
            (row[0], row[1] or "", row[2] or "")
            for row in (
                await session.execute(
                    select(Recipe.id, Recipe.name, Recipe.style).order_by(Recipe.name.asc())
                )
            ).all()
        ]

        result: list[CalendarTemplateRead] = []
        for tpl in CALENDAR_TEMPLATES:
            resolved_entries: list[CalendarTemplateEntryRead] = []
            for entry in tpl.entries:
                ev_date = resolve_template_date(entry.date_rule, target_year)
                win = calculate_brew_window(
                    target_date=ev_date,
                    lead_time_weeks=entry.lead_time_weeks,
                    shelf_life_weeks=entry.shelf_life_weeks,
                    today=today,
                )
                already_exists = (
                    (ev_date, entry.title_de.strip().lower()) in existing_pairs
                    or (ev_date, entry.title_en.strip().lower()) in existing_pairs
                )
                matched = match_recipe_for_entry(entry, recipe_rows)
                resolved_entries.append(
                    CalendarTemplateEntryRead(
                        key=entry.key,
                        season=entry.season,
                        event_type=entry.event_type,
                        title_de=entry.title_de,
                        title_en=entry.title_en,
                        occasion_de=entry.occasion_de,
                        occasion_en=entry.occasion_en,
                        style_de=entry.style_de,
                        style_en=entry.style_en,
                        notes_de=entry.notes_de,
                        notes_en=entry.notes_en,
                        event_date=ev_date,
                        lead_time_weeks=entry.lead_time_weeks,
                        shelf_life_weeks=entry.shelf_life_weeks,
                        earliest_brew_date=win.earliest_brew_date,
                        latest_brew_date=win.latest_brew_date,
                        window_status=win.window_status,  # type: ignore[arg-type]
                        is_recurring_yearly=entry.is_recurring_yearly,
                        already_exists=already_exists,
                        suggested_recipe_id=matched[0] if matched else None,
                        suggested_recipe_name=matched[1] if matched else None,
                    )
                )
            result.append(
                CalendarTemplateRead(
                    id=tpl.id,
                    name_de=tpl.name_de,
                    name_en=tpl.name_en,
                    description_de=tpl.description_de,
                    description_en=tpl.description_en,
                    region_de=tpl.region_de,
                    region_en=tpl.region_en,
                    year=target_year,
                    entries=resolved_entries,
                )
            )
        return result

    @post("/templates/{template_id:str}/apply", status_code=HTTP_201_CREATED)
    async def apply_template(
        self,
        session: AsyncSession,
        template_id: str,
        data: CalendarTemplateApplyRequest,
    ) -> CalendarTemplateApplyResponse:
        tpl = get_calendar_template(template_id)
        if tpl is None:
            raise NotFoundException(detail="Calendar template not found.")

        valid_keys = {entry.key for entry in tpl.entries}
        if data.entry_keys is not None:
            unknown = [k for k in data.entry_keys if k not in valid_keys]
            if unknown:
                raise ClientException(
                    detail=f"Unknown template entry keys: {', '.join(unknown)}"
                )
            selected_set = set(data.entry_keys)
            selected_entries = [e for e in tpl.entries if e.key in selected_set]
        else:
            selected_entries = list(tpl.entries)

        valid_recipe_ids: set[int] = set()
        if data.recipe_map:
            requested_ids = {rid for rid in data.recipe_map.values() if rid is not None}
            if requested_ids:
                valid_recipe_ids = set(
                    (
                        await session.execute(
                            select(Recipe.id).where(Recipe.id.in_(requested_ids))
                        )
                    )
                    .scalars()
                    .all()
                )
                missing_ids = sorted(requested_ids - valid_recipe_ids)
                if missing_ids:
                    raise ClientException(
                        detail=f"Referenced recipe IDs not found: {', '.join(str(i) for i in missing_ids)}"
                    )

        existing_rows = (
            await session.execute(
                select(BrewCalendarEvent.event_date, BrewCalendarEvent.title).where(
                    BrewCalendarEvent.event_date >= date(data.year, 1, 1),
                    BrewCalendarEvent.event_date <= date(data.year, 12, 31),
                )
            )
        ).all()
        existing_pairs = {
            (row[0], (row[1] or "").strip().lower()) for row in existing_rows
        }

        created_models: list[BrewCalendarEvent] = []
        skipped_count = 0
        for entry in selected_entries:
            ev_date = resolve_template_date(entry.date_rule, data.year)
            is_duplicate = (
                (ev_date, entry.title_de.strip().lower()) in existing_pairs
                or (ev_date, entry.title_en.strip().lower()) in existing_pairs
            )
            if data.skip_existing and is_duplicate:
                skipped_count += 1
                continue

            title = entry.title_en if data.lang == "en" else entry.title_de
            notes = format_template_event_notes(entry, data.lang)
            recipe_id = data.recipe_map.get(entry.key)
            ev = BrewCalendarEvent(
                title=title,
                event_type=entry.event_type,
                event_date=ev_date,
                lead_time_weeks=entry.lead_time_weeks,
                shelf_life_weeks=entry.shelf_life_weeks,
                planned_volume_l=data.planned_volume_l,
                is_recurring_yearly=data.is_recurring_yearly,
                recipe_id=recipe_id if recipe_id in valid_recipe_ids else None,
                notes=notes,
            )
            session.add(ev)
            created_models.append(ev)
            existing_pairs.add((ev_date, title.strip().lower()))

        await session.flush()

        today = date.today()
        created_reads: list[CalendarEventRead] = []
        if created_models:
            created_ids = [ev.id for ev in created_models]
            reloaded = list(
                (
                    await session.execute(
                        select(BrewCalendarEvent)
                        .where(BrewCalendarEvent.id.in_(created_ids))
                        .order_by(BrewCalendarEvent.event_date.asc(), BrewCalendarEvent.id.asc())
                        .execution_options(populate_existing=True)
                    )
                )
                .scalars()
                .all()
            )
            created_reads = [_to_event_read(ev, today) for ev in reloaded]

        return CalendarTemplateApplyResponse(
            template_id=tpl.id,
            year=data.year,
            created_count=len(created_reads),
            skipped_count=skipped_count,
            created_events=created_reads,
        )
