from datetime import date
from typing import ClassVar

from litestar import Controller, delete, get, patch, post
from litestar.exceptions import NotFoundException
from litestar.status_codes import HTTP_201_CREATED
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.models import Customer, Order
from brewkeller.schemas import (
    CustomerCreate,
    CustomerRead,
    CustomerUpdate,
    OrderCreate,
    OrderRead,
    OrderUpdate,
)
from brewkeller.services.brewing_math import calculate_brew_window


def _to_order_read(o: Order, today: date | None = None) -> OrderRead:
    ref_today = today or date.today()
    brew_started = o.status in ("gebraut", "geliefert", "abgeschlossen", "storniert") or (
        o.brew is not None
        and o.brew.status in ("brautag", "gaerung", "reifung", "abgefuellt", "verbraucht")
    )
    linked_brew_date = o.brew.brewed_at.date() if (o.brew is not None and o.brew.brewed_at) else None
    win = calculate_brew_window(
        target_date=o.due_date,
        lead_time_weeks=o.lead_time_weeks,
        shelf_life_weeks=o.shelf_life_weeks,
        today=ref_today,
        linked_brew_date=linked_brew_date,
        linked_brew_started=brew_started,
    )
    return OrderRead(
        id=o.id,
        customer_id=o.customer_id,
        customer_name_fallback=o.customer_name_fallback,
        customer_name=o.customer.name if o.customer else (o.customer_name_fallback or "Unknown"),
        title=o.title,
        recipe_id=o.recipe_id,
        brew_id=o.brew_id,
        recipe_name=o.recipe.name if o.recipe else None,
        brew_name=o.brew.name if o.brew else None,
        brew_number=o.brew.brew_number if o.brew else None,
        quantity_l=o.quantity_l,
        unit_label=o.unit_label,
        due_date=o.due_date,
        lead_time_weeks=o.lead_time_weeks,
        shelf_life_weeks=o.shelf_life_weeks,
        brew_reminder_date=win.latest_brew_date,
        earliest_brew_date=win.earliest_brew_date,
        latest_brew_date=win.latest_brew_date,
        window_status=win.window_status,  # type: ignore[arg-type]
        brew_fit_status=win.brew_fit_status,  # type: ignore[arg-type]
        brew_fit_delta_days=win.brew_fit_delta_days,
        status=o.status,  # type: ignore[arg-type]
        price_eur=o.price_eur,
        notes=o.notes,
        created_at=o.created_at,
        updated_at=o.updated_at,
    )


class CrmController(Controller):
    path = "/api/crm"
    tags: ClassVar[list[str]] = ["CRM & Orders"]

    @get("/customers")
    async def list_customers(self, session: AsyncSession) -> list[CustomerRead]:
        res = await session.execute(select(Customer).order_by(Customer.name.asc()))
        return [CustomerRead.model_validate(c) for c in res.scalars().all()]

    @post("/customers", status_code=HTTP_201_CREATED)
    async def create_customer(self, session: AsyncSession, data: CustomerCreate) -> CustomerRead:
        cust = Customer(**data.model_dump())
        session.add(cust)
        await session.flush()
        await session.refresh(cust)
        return CustomerRead.model_validate(cust)

    @patch("/customers/{customer_id:int}")
    async def update_customer(
        self, session: AsyncSession, customer_id: int, data: CustomerUpdate
    ) -> CustomerRead:
        cust = await session.get(Customer, customer_id)
        if cust is None:
            raise NotFoundException(detail="Customer not found.")
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(cust, k, v)
        await session.flush()
        await session.refresh(cust)
        return CustomerRead.model_validate(cust)

    @delete("/customers/{customer_id:int}")
    async def delete_customer(self, session: AsyncSession, customer_id: int) -> None:
        cust = await session.get(Customer, customer_id)
        if cust is None:
            raise NotFoundException(detail="Customer not found.")
        await session.delete(cust)
        await session.flush()

    @get("/orders")
    async def list_orders(self, session: AsyncSession) -> list[OrderRead]:
        res = await session.execute(select(Order).order_by(Order.due_date.asc(), Order.id.desc()))
        return [_to_order_read(o) for o in res.scalars().all()]

    @post("/orders", status_code=HTTP_201_CREATED)
    async def create_order(self, session: AsyncSession, data: OrderCreate) -> OrderRead:
        order = Order(**data.model_dump())
        session.add(order)
        await session.flush()
        stmt = select(Order).where(Order.id == order.id).execution_options(populate_existing=True)
        reloaded = (await session.execute(stmt)).scalar_one()
        return _to_order_read(reloaded)

    @patch("/orders/{order_id:int}")
    async def update_order(
        self, session: AsyncSession, order_id: int, data: OrderUpdate
    ) -> OrderRead:
        order = await session.get(Order, order_id)
        if order is None:
            raise NotFoundException(detail="Order not found.")
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(order, k, v)
        await session.flush()
        stmt = select(Order).where(Order.id == order.id).execution_options(populate_existing=True)
        reloaded = (await session.execute(stmt)).scalar_one()
        return _to_order_read(reloaded)

    @delete("/orders/{order_id:int}")
    async def delete_order(self, session: AsyncSession, order_id: int) -> None:
        order = await session.get(Order, order_id)
        if order is None:
            raise NotFoundException(detail="Order not found.")
        await session.delete(order)
        await session.flush()
