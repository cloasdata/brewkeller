"""Model Context Protocol (MCP) Streamable HTTP JSON-RPC 2.0 endpoint directly in Litestar."""

import json
import logging
from typing import Any, ClassVar

from litestar import Controller, post
from litestar.exceptions import PermissionDeniedException
from litestar.status_codes import HTTP_200_OK
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.config import settings
from brewkeller.models import AppSettings, Brew, Hop, Malt, MiscIngredient, Recipe, Yeast
from brewkeller.schemas import RecipeCreate
from brewkeller.services import brew_service, recipe_service
from brewkeller.services import brewing_math as bm

logger = logging.getLogger(__name__)

MCP_PROTOCOL_VERSION = "2025-03-26"

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_recipes",
        "description": "List all brewing recipes in BrewKeller. Optionally filter by search text.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "search": {"type": "string", "description": "Optional search query matching name or style"},
            },
        },
    },
    {
        "name": "get_recipe",
        "description": "Get one recipe with ingredients, mash steps, calculations, and technical review.",
        "inputSchema": {
            "type": "object",
            "properties": {"recipe_id": {"type": "integer", "description": "Recipe ID"}},
            "required": ["recipe_id"],
        },
    },
    {
        "name": "create_recipe",
        "description": "Create a new brewing recipe in BrewKeller.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Recipe name"},
                "style": {"type": "string", "description": "Beer style (for example West Coast IPA or Helles)"},
                "target_volume_l": {"type": "number", "description": "Target batch volume in liters (default 20)"},
                "target_og_plato": {"type": "number", "description": "Target original gravity in Plato (default 12.5)"},
                "target_ibu": {"type": "number", "description": "Target bitterness in IBU (default 28)"},
                "notes": {"type": "string", "description": "Recipe notes"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "list_brews",
        "description": "List all brews. Optionally filter by status: geplant, brautag, gaerung, reifung, abgefuellt, or verbraucht.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "Optional brew status filter"},
            },
        },
    },
    {
        "name": "get_brew",
        "description": "Get brew details, measurements, fermentation log, energy estimate, and calculations.",
        "inputSchema": {
            "type": "object",
            "properties": {"brew_id": {"type": "integer", "description": "Brew ID"}},
            "required": ["brew_id"],
        },
    },
    {
        "name": "list_inventory",
        "description": "List ingredients in stock (malts, hops, yeasts, and other ingredients). Optionally filter to low stock.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "low_stock_only": {
                    "type": "boolean",
                    "description": "When true, return only empty or low-stock ingredients",
                },
            },
        },
    },
    {
        "name": "brew_calculators",
        "description": "Run a brewing calculator: refractometer, carbonation, or energy.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "calculator": {
                    "type": "string",
                    "enum": ["refractometer", "carbonation", "energy"],
                },
                "params": {"type": "object", "description": "Input parameters for the selected calculator"},
            },
            "required": ["calculator"],
        },
    },
]


def _jsonrpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _tool_text(data: Any) -> dict[str, Any]:
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(data, ensure_ascii=False, indent=2, default=str),
            }
        ]
    }


async def _dispatch_tool(
    session: AsyncSession,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    if name == "list_recipes":
        search = str(arguments.get("search", "")).strip().lower()
        recipes = list(
            (await session.execute(select(Recipe).order_by(Recipe.updated_at.desc()))).scalars().all()
        )
        if search:
            recipes = [
                r
                for r in recipes
                if search in r.name.lower() or search in r.style.lower() or search in r.description.lower()
            ]
        return _tool_text([recipe_service.to_recipe_summary(r).model_dump(mode="json") for r in recipes])

    if name == "get_recipe":
        recipe = await session.get(Recipe, int(arguments["recipe_id"]))
        if recipe is None:
            return {"isError": True, "content": [{"type": "text", "text": "Recipe not found."}]}
        return _tool_text(recipe_service.to_recipe_detail(recipe).model_dump(mode="json"))

    if name == "create_recipe":
        payload = RecipeCreate(
            name=str(arguments["name"]),
            style=str(arguments.get("style", "")),
            target_volume_l=float(arguments.get("target_volume_l", 20.0)),
            target_og_plato=float(arguments.get("target_og_plato", 12.5)),
            target_ibu=float(arguments.get("target_ibu", 28.0)),
            notes=str(arguments.get("notes", "")),
        )
        recipe = await recipe_service.create_recipe(session, payload)
        return _tool_text(recipe_service.to_recipe_detail(recipe).model_dump(mode="json"))

    if name == "list_brews":
        status_filter = arguments.get("status")
        stmt = select(Brew).order_by(Brew.brew_number.desc())
        if status_filter:
            stmt = stmt.where(Brew.status == str(status_filter))
        brews = list((await session.execute(stmt)).scalars().all())
        return _tool_text([brew_service.to_brew_summary(b).model_dump(mode="json") for b in brews])

    if name == "get_brew":
        brew = await session.get(Brew, int(arguments["brew_id"]))
        if brew is None:
            return {"isError": True, "content": [{"type": "text", "text": "Brew not found."}]}
        return _tool_text(brew_service.to_brew_detail(brew).model_dump(mode="json"))

    if name == "list_inventory":
        low_only = bool(arguments.get("low_stock_only", False))
        malts = (await session.execute(select(Malt).order_by(Malt.name.asc()))).scalars().all()
        hops = (await session.execute(select(Hop).order_by(Hop.name.asc()))).scalars().all()
        yeasts = (await session.execute(select(Yeast).order_by(Yeast.name.asc()))).scalars().all()
        miscs = (
            await session.execute(select(MiscIngredient).order_by(MiscIngredient.name.asc()))
        ).scalars().all()

        data = {
            "malts": [
                {"id": m.id, "name": m.name, "stock_kg": m.stock_kg, "color_ebc": m.color_ebc}
                for m in malts
                if not low_only or m.stock_kg < 2.0
            ],
            "hops": [
                {"id": h.id, "name": h.name, "stock_g": h.stock_g, "alpha_acid_pct": h.alpha_acid_pct}
                for h in hops
                if not low_only or h.stock_g < 50.0
            ],
            "yeasts": [
                {"id": y.id, "name": y.name, "stock_units": y.stock_units, "yeast_type": y.yeast_type}
                for y in yeasts
                if not low_only or y.stock_units < 1.0
            ],
            "misc": [
                {"id": m.id, "name": m.name, "stock_amount": m.stock_amount, "unit": m.unit}
                for m in miscs
                if not low_only or m.stock_amount <= 0.0
            ],
        }
        return _tool_text(data)

    if name == "brew_calculators":
        calc_type = str(arguments.get("calculator", ""))
        params = dict(arguments.get("params") or {})
        if calc_type == "refractometer":
            og = float(params.get("og_plato", 12.5))
            brix = float(params.get("current_brix", 6.5))
            wcf = float(params.get("wort_correction_factor", 1.03))
            fg = bm.refractometer_fermenting_to_plato(og, brix, wcf)
            evg, real_fg, abv, kcal = bm.calculate_attenuation_and_abv(og, fg)
            return _tool_text(
                {
                    "apparent_fg_plato": round(fg, 2),
                    "real_fg_plato": real_fg,
                    "apparent_attenuation_pct": evg,
                    "abv_pct": abv,
                    "kcal_per_100ml": kcal,
                }
            )
        if calc_type == "carbonation":
            res = bm.calculate_carbonation(
                volume_l=float(params.get("volume_l", 20.0)),
                target_co2_g_l=float(params.get("target_co2_g_l", 5.0)),
                temp_c=float(params.get("temp_c", 20.0)),
                og_plato=float(params.get("og_plato", 12.5)),
                fg_plato=float(params.get("fg_plato", 2.8)),
            )
            return _tool_text(res.__dict__)
        if calc_type == "energy":
            res = bm.calculate_brew_energy(
                total_water_l=float(params.get("total_water_l", 29.0)),
                pre_boil_volume_l=float(params.get("pre_boil_volume_l", 24.5)),
                evaporation_loss_l=float(params.get("evaporation_loss_l", 3.0)),
                total_mash_time_min=int(params.get("total_mash_time_min", 75)),
                boil_time_min=int(params.get("boil_time_min", 60)),
                mash_tun_volume_l=float(params.get("mash_tun_volume_l", 30.0)),
                boil_kettle_volume_l=float(params.get("boil_kettle_volume_l", 35.0)),
                energy_source=str(params.get("energy_source", "strom")),
                energy_price_per_unit=float(params.get("energy_price_per_unit", 0.35)),
                thermal_efficiency_pct=float(params.get("thermal_efficiency_pct", 85.0)),
            )
            return _tool_text(res.__dict__)
        return {"isError": True, "content": [{"type": "text", "text": f"Unknown calculator: {calc_type}."}]}

    return {"isError": True, "content": [{"type": "text", "text": f"Unknown tool: {name}."}]}


class McpController(Controller):
    path = "/mcp"
    tags: ClassVar[list[str]] = ["MCP"]

    @post("/", status_code=HTTP_200_OK)
    async def handle_rpc(
        self,
        session: AsyncSession,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        app_settings = (await session.execute(select(AppSettings).limit(1))).scalar_one_or_none()
        if app_settings is None or not app_settings.mcp_enabled:
            raise PermissionDeniedException(
                detail="MCP endpoint is disabled. Enable MCP in Settings before calling /mcp."
            )

        req_id = data.get("id")
        method = str(data.get("method", ""))
        params = data.get("params") or {}

        if method == "initialize":
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "brewkeller-mcp", "version": settings.app_version},
                },
            )

        if method in ("notifications/initialized", "ping"):
            return _jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": MCP_TOOLS})

        if method == "tools/call":
            tool_name = str(params.get("name", ""))
            tool_args = dict(params.get("arguments") or {})
            try:
                result = await _dispatch_tool(session, tool_name, tool_args)
                return _jsonrpc_result(req_id, result)
            except (ValueError, KeyError, TypeError) as exc:
                logger.warning("MCP tool '%s' failed: %s", tool_name, exc)
                return _jsonrpc_result(
                    req_id,
                    {
                        "isError": True,
                        "content": [
                            {
                                "type": "text",
                                "text": "Invalid tool parameters. Check required fields and value types in tools/list.",
                            }
                        ],
                    },
                )

        return _jsonrpc_error(req_id, -32601, f"Unsupported JSON-RPC method: {method}.")
