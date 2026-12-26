from datetime import date, timedelta
from typing import Any, ClassVar

from litestar import Controller, Request, delete, get, patch, post
from litestar.exceptions import NotFoundException
from litestar.status_codes import HTTP_201_CREATED
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.models import Brew, BrewCalendarEvent, Order
from brewkeller.schemas import (
    CalendarEventCreate,
    CalendarEventRead,
    CalendarEventUpdate,
    CalendarOverviewRead,
    CalendarTimelineItem,
)
from brewkeller.services.calculation_service import compute_calculations


def _to_event_read(ev: BrewCalendarEvent, today: date) -> CalendarEventRead:
    reminder_date = ev.event_date - timedelta(weeks=max(0, ev.lead_time_weeks))
    days_until = (ev.event_date - today).days
    brew_done = ev.brew is not None and ev.brew.status in (
        "brautag",
        "gaerung",
        "reifung",
        "abgefuellt",
        "verbraucht",
    )
    reminder_active = (not brew_done) and (reminder_date <= today + timedelta(days=30)) and (days_until >= 0)
    return CalendarEventRead(
        id=ev.id,
        title=ev.title,
        event_type=ev.event_type,  # type: ignore[arg-type]
        event_date=ev.event_date,
        lead_time_weeks=ev.lead_time_weeks,
        planned_volume_l=ev.planned_volume_l,
        is_recurring_yearly=ev.is_recurring_yearly,
        recipe_id=ev.recipe_id,
        brew_id=ev.brew_id,
        consumed_volume_l=ev.consumed_volume_l,
        guests_count=ev.guests_count,
        feedback_rating=ev.feedback_rating,
        feedback_notes=ev.feedback_notes,
        notes=ev.notes,
        brew_reminder_date=reminder_date,
        reminder_active=reminder_active,
        days_until_event=days_until,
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

        # 1. Events, tastings & brew lead-time reminders
        for ev in event_reads:
            timeline.append(
                CalendarTimelineItem(
                    id=f"event-{ev.id}",
                    kind="event",
                    date=ev.event_date,
                    title=ev.title,
                    title_en=ev.title,
                    subtitle=(
                        f"Sud #{ev.brew_number} {ev.brew_name}"
                        if ev.brew_name
                        else (f"Rezept: {ev.recipe_name}" if ev.recipe_name else ev.event_type)
                    ),
                    subtitle_en=(
                        f"Brew #{ev.brew_number} {ev.brew_name}"
                        if ev.brew_name
                        else (f"Recipe: {ev.recipe_name}" if ev.recipe_name else ev.event_type)
                    ),
                    status=ev.event_type,
                    link_path=f"/sude/{ev.brew_id}" if ev.brew_id else (f"/rezepte/{ev.recipe_id}" if ev.recipe_id else None),
                    volume_l=ev.planned_volume_l,
                    event_id=ev.id,
                    brew_id=ev.brew_id,
                )
            )
            if ev.lead_time_weeks > 0:
                wk_de = "Woche" if ev.lead_time_weeks == 1 else "Wochen"
                wk_en = "week" if ev.lead_time_weeks == 1 else "weeks"
                rem = CalendarTimelineItem(
                    id=f"event-rem-{ev.id}",
                    kind="brew_reminder",
                    date=ev.brew_reminder_date,
                    title=f"Braustart für „{ev.title}“",
                    title_en=f'Start brewing for "{ev.title}"',
                    subtitle=f"{ev.lead_time_weeks} {wk_de} Vorlauf bis {ev.event_date.strftime('%d.%m.%Y')}",
                    subtitle_en=f"{ev.lead_time_weeks} {wk_en} lead time before {ev.event_date.isoformat()}",
                    status="erledigt"
                    if (ev.brew_status in ("brautag", "gaerung", "reifung", "abgefuellt", "verbraucht"))
                    else "erinnerung",
                    link_path=f"/rezepte/{ev.recipe_id}" if ev.recipe_id else "/rezepte",
                    volume_l=ev.planned_volume_l,
                    event_id=ev.id,
                )
                timeline.append(rem)
                if ev.reminder_active:
                    reminders.append(rem)

        # 2. Brews (visualize planned/actual brew day, bottling & maturation readiness in the calendar)
        for b in brews:
            if not b.brewed_at and not b.bottled_at:
                continue
            calc = compute_calculations(b)
            fp = calc.fermentation_plan
            ferm_temp_str = f"{fp.effective_fermentation_temp_c:g} °C"
            mat_temp_str = f"{fp.effective_maturation_temp_c:g} °C"
            ferm_days_de = "Tag" if fp.effective_fermentation_days == 1 else "Tage"
            ferm_days_en = "day" if fp.effective_fermentation_days == 1 else "days"
            mat_days_de = "Tag" if fp.effective_maturation_days == 1 else "Tage"
            mat_days_en = "day" if fp.effective_maturation_days == 1 else "days"

            if b.brewed_at:
                prefix_de = "Geplanter Brautag" if b.status == "geplant" else "Brautag"
                prefix_en = "Planned Brew Day" if b.status == "geplant" else "Brew Day"
                timeline.append(
                    CalendarTimelineItem(
                        id=f"brew-day-{b.id}",
                        kind="brew_day",
                        date=b.brewed_at.date(),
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

            bottling_date: date | None = None
            if b.bottled_at:
                bottling_date = b.bottled_at.date()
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
            elif b.brewed_at:
                bottling_date = b.brewed_at.date() + timedelta(days=fp.effective_fermentation_days)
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

            if bottling_date is not None and fp.effective_maturation_days > 0:
                ready_date = bottling_date + timedelta(days=fp.effective_maturation_days)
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

        # 3. Orders & associated brew reminders
        for o in orders:
            if o.status == "storniert":
                continue
            cust_name = o.customer.name if o.customer else (o.customer_name_fallback or "Kunde")
            cust_name_en = o.customer.name if o.customer else (o.customer_name_fallback or "Customer")
            timeline.append(
                CalendarTimelineItem(
                    id=f"order-{o.id}",
                    kind="order_due",
                    date=o.due_date,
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
            if o.lead_time_weeks > 0 and o.status in ("offen", "in_planung"):
                wk_de = "Woche" if o.lead_time_weeks == 1 else "Wochen"
                wk_en = "week" if o.lead_time_weeks == 1 else "weeks"
                o_rem_date = o.due_date - timedelta(weeks=o.lead_time_weeks)
                o_rem = CalendarTimelineItem(
                    id=f"order-rem-{o.id}",
                    kind="order_reminder",
                    date=o_rem_date,
                    title=f"Brauen für Bestellung „{o.title}“ ({cust_name})",
                    title_en=f'Brew for order "{o.title}" ({cust_name_en})',
                    subtitle=f"{o.lead_time_weeks} {wk_de} Vorlauf bis {o.due_date.strftime('%d.%m.%Y')}",
                    subtitle_en=f"{o.lead_time_weeks} {wk_en} lead time before {o.due_date.isoformat()}",
                    status=o.status,
                    link_path=f"/rezepte/{o.recipe_id}" if o.recipe_id else "/crm",
                    volume_l=o.quantity_l,
                    order_id=o.id,
                )
                timeline.append(o_rem)
                if o_rem_date <= today + timedelta(days=30) and o.due_date >= today:
                    reminders.append(o_rem)

        timeline.sort(key=lambda item: item.date)
        reminders.sort(key=lambda item: item.date)

        return CalendarOverviewRead(
            events=event_reads,
            timeline=timeline,
            active_reminders=reminders,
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
