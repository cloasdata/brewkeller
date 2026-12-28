from __future__ import annotations

from typing import ClassVar

from litestar import Controller, Response, delete, get, post
from litestar.exceptions import ClientException, NotFoundException
from litestar.status_codes import HTTP_200_OK, HTTP_201_CREATED
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.models import GoodsReceipt
from brewkeller.schemas import (
    GoodsReceiptCreate,
    GoodsReceiptRead,
    IngredientLabelDocumentRead,
    IngredientLabelRequest,
    LabelExportRequest,
    LabelPluginMetadataRead,
    ProductLookupRead,
    ProductLookupRequest,
    ShoppingListRequest,
    ShoppingListResponse,
)
from brewkeller.services.label_plugins import export_labels_with_plugin, list_label_plugins
from brewkeller.services.label_service import build_ingredient_labels
from brewkeller.services.procurement_service import build_shopping_list, create_goods_receipt
from brewkeller.services.product_lookup import ProductLookupError, lookup_product_url


class ProcurementController(Controller):
    path = "/api/procurement"
    tags: ClassVar[list[str]] = ["Procurement"]

    @post("/shopping-list", status_code=HTTP_200_OK)
    async def shopping_list(
        self, session: AsyncSession, data: ShoppingListRequest
    ) -> ShoppingListResponse:
        return await build_shopping_list(session, data)

    @post("/product-lookup", status_code=HTTP_200_OK)
    async def product_lookup(
        self, session: AsyncSession, data: ProductLookupRequest
    ) -> ProductLookupRead:
        try:
            return await lookup_product_url(session, data.url)
        except ProductLookupError as exc:
            raise ClientException(detail=str(exc)) from exc

    @get("/receipts")
    async def list_receipts(self, session: AsyncSession) -> list[GoodsReceiptRead]:
        res = await session.execute(
            select(GoodsReceipt).order_by(GoodsReceipt.received_date.desc(), GoodsReceipt.id.desc())
        )
        return [GoodsReceiptRead.model_validate(r) for r in res.scalars().all()]

    @get("/receipts/{receipt_id:int}")
    async def get_receipt(
        self, session: AsyncSession, receipt_id: int
    ) -> GoodsReceiptRead:
        receipt = await session.get(GoodsReceipt, receipt_id)
        if receipt is None:
            raise NotFoundException(detail="Goods receipt not found.")
        return GoodsReceiptRead.model_validate(receipt)

    @post("/receipts", status_code=HTTP_201_CREATED)
    async def create_receipt(
        self, session: AsyncSession, data: GoodsReceiptCreate
    ) -> GoodsReceiptRead:
        receipt = await create_goods_receipt(session, data)
        return GoodsReceiptRead.model_validate(receipt)

    @delete("/receipts/{receipt_id:int}")
    async def delete_receipt(self, session: AsyncSession, receipt_id: int) -> None:
        receipt = await session.get(GoodsReceipt, receipt_id)
        if receipt is None:
            raise NotFoundException(detail="Goods receipt not found.")
        await session.delete(receipt)
        await session.flush()

    @post("/labels", status_code=HTTP_200_OK)
    async def generate_labels(
        self, session: AsyncSession, data: IngredientLabelRequest
    ) -> IngredientLabelDocumentRead:
        if data.receipt_id is not None:
            existing = await session.get(GoodsReceipt, data.receipt_id)
            if existing is None:
                raise NotFoundException(detail="Goods receipt not found.")
        return await build_ingredient_labels(session, data)

    @get("/label-plugins")
    async def get_label_plugins(self) -> list[LabelPluginMetadataRead]:
        return list_label_plugins()

    @post("/labels/export", status_code=HTTP_200_OK)
    async def export_labels(
        self, session: AsyncSession, data: LabelExportRequest
    ) -> Response[bytes]:
        if data.receipt_id is not None:
            existing = await session.get(GoodsReceipt, data.receipt_id)
            if existing is None:
                raise NotFoundException(detail="Goods receipt not found.")
        doc = await build_ingredient_labels(session, data)
        try:
            rendered = export_labels_with_plugin(
                data.plugin_id,
                doc,
                lang=data.lang,
                options=data.options,
            )
        except KeyError as exc:
            raise NotFoundException(detail=str(exc)) from exc
        return Response(
            content=rendered.content,
            media_type=rendered.mime_type,
            headers={
                "Content-Disposition": f'attachment; filename="{rendered.filename}"',
                "Cache-Control": "no-store",
            },
        )
