import json
import logging
from typing import Any, ClassVar, Literal

from litestar import Controller, Response, delete, get, patch, post
from litestar.exceptions import ClientException, NotFoundException
from litestar.status_codes import HTTP_201_CREATED, HTTP_423_LOCKED
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.models import Recipe
from brewkeller.schemas import (
    BrewDetailRead,
    CreateBrewFromRecipeRequest,
    RecipeCreate,
    RecipeDetailRead,
    RecipeImportFileRequest,
    RecipeSummaryRead,
    RecipeUpdate,
)
from brewkeller.services import brew_service, recipe_service
from brewkeller.services.recipe_exchange import (
    build_export_filename,
    detect_and_parse_recipe_content,
    export_recipe_beerxml,
    export_recipe_mmum,
    is_mmum_payload,
    parse_mmum_to_recipe_dict,
)

logger = logging.getLogger(__name__)


class RecipesController(Controller):
    path = "/api/recipes"
    tags: ClassVar[list[str]] = ["Recipes"]

    @get("/")
    async def list_recipes(
        self,
        session: AsyncSession,
        search: str | None = None,
    ) -> list[RecipeSummaryRead]:
        res = await session.execute(select(Recipe).order_by(Recipe.updated_at.desc(), Recipe.id.desc()))
        recipes = list(res.scalars().all())
        if search:
            q = search.strip().lower()
            recipes = [
                r
                for r in recipes
                if q in r.name.lower() or q in r.style.lower() or q in r.description.lower()
            ]
        return [recipe_service.to_recipe_summary(r) for r in recipes]

    @post("/", status_code=HTTP_201_CREATED)
    async def create_recipe(self, session: AsyncSession, data: RecipeCreate) -> RecipeDetailRead:
        recipe = await recipe_service.create_recipe(session, data)
        return recipe_service.to_recipe_detail(recipe)

    @get("/{recipe_id:int}")
    async def get_recipe(self, session: AsyncSession, recipe_id: int) -> RecipeDetailRead:
        recipe = await session.get(Recipe, recipe_id)
        if recipe is None:
            raise NotFoundException(detail="Recipe not found.")
        return recipe_service.to_recipe_detail(recipe)

    @patch("/{recipe_id:int}")
    async def update_recipe(
        self, session: AsyncSession, recipe_id: int, data: RecipeUpdate
    ) -> RecipeDetailRead:
        recipe = await session.get(Recipe, recipe_id)
        if recipe is None:
            raise NotFoundException(detail="Recipe not found.")
        fields = data.model_dump(exclude_unset=True)
        # Locked recipes may only be unlocked (`is_locked: false`)
        if recipe.is_locked and not (set(fields.keys()) == {"is_locked"} and fields["is_locked"] is False):
            raise ClientException(
                detail="Recipe is locked. Unlock it before saving changes.",
                status_code=HTTP_423_LOCKED,
            )
        updated = await recipe_service.update_recipe(session, recipe, data)
        return recipe_service.to_recipe_detail(updated)

    @delete("/{recipe_id:int}")
    async def delete_recipe(self, session: AsyncSession, recipe_id: int) -> None:
        recipe = await session.get(Recipe, recipe_id)
        if recipe is None:
            raise NotFoundException(detail="Recipe not found.")
        if recipe.is_locked:
            raise ClientException(
                detail="Recipe is locked. Unlock it before deleting.",
                status_code=HTTP_423_LOCKED,
            )
        await session.delete(recipe)
        await session.flush()

    @post("/{recipe_id:int}/clone", status_code=HTTP_201_CREATED)
    async def clone_recipe(self, session: AsyncSession, recipe_id: int) -> RecipeDetailRead:
        recipe = await session.get(Recipe, recipe_id)
        if recipe is None:
            raise NotFoundException(detail="Recipe not found.")
        cloned = await recipe_service.clone_recipe(session, recipe)
        return recipe_service.to_recipe_detail(cloned)

    @post("/{recipe_id:int}/create-brew", status_code=HTTP_201_CREATED)
    async def create_brew_from_recipe(
        self,
        session: AsyncSession,
        recipe_id: int,
        data: CreateBrewFromRecipeRequest,
    ) -> BrewDetailRead:
        recipe = await session.get(Recipe, recipe_id)
        if recipe is None:
            raise NotFoundException(detail="Recipe not found.")
        brew = await recipe_service.create_brew_from_recipe(session, recipe, data)
        return brew_service.to_brew_detail(brew)

    @get("/{recipe_id:int}/export")
    async def export_recipe(
        self,
        session: AsyncSession,
        recipe_id: int,
        format: Literal["brewkeller", "mmum", "beerxml"] = "brewkeller",
    ) -> dict[str, Any] | Response[bytes]:
        recipe = await session.get(Recipe, recipe_id)
        if recipe is None:
            raise NotFoundException(detail="Recipe not found.")
        if format == "beerxml":
            xml_str = export_recipe_beerxml(recipe)
            filename = build_export_filename(recipe.name, "beerxml")
            return Response(
                content=xml_str.encode("utf-8"),
                media_type="application/xml; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        if format == "mmum":
            mmum_dict = export_recipe_mmum(recipe)
            filename = build_export_filename(recipe.name, "mmum")
            return Response(
                content=json.dumps(mmum_dict, indent=2, ensure_ascii=False).encode("utf-8"),
                media_type="application/json; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        return recipe_service.export_recipe_dict(recipe)

    @post("/import", status_code=HTTP_201_CREATED)
    async def import_recipe(self, session: AsyncSession, data: dict[str, Any]) -> RecipeDetailRead:
        try:
            normalized = parse_mmum_to_recipe_dict(data) if is_mmum_payload(data) else data
            recipe = await recipe_service.import_recipe_dict(session, normalized)
        except (ValueError, TypeError, KeyError, OverflowError, AttributeError) as exc:
            logger.warning("Recipe import failed: %s", exc)
            raise ClientException(
                detail="Recipe import failed. Provide a valid BrewKeller JSON or MMuM JSON object."
            ) from exc
        return recipe_service.to_recipe_detail(recipe)

    @post("/import-file", status_code=HTTP_201_CREATED)
    async def import_recipe_file(
        self, session: AsyncSession, data: RecipeImportFileRequest
    ) -> RecipeDetailRead:
        try:
            _detected, normalized = detect_and_parse_recipe_content(data.content, fmt=data.format)
            recipe = await recipe_service.import_recipe_dict(session, normalized)
        except (ValueError, TypeError, KeyError, OverflowError, AttributeError) as exc:
            logger.warning("Recipe file import failed: %s", exc)
            raise ClientException(
                detail="Recipe import failed. Supported formats: BrewKeller JSON, MMuM JSON, and BeerXML 1.0."
            ) from exc
        return recipe_service.to_recipe_detail(recipe)
