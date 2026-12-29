"""SSRF-safe, user-initiated product URL lookup with pluggable shop adapters.

Parses structured JSON-LD (schema.org/Product) and shop-specific brewing attributes
for a single user-provided product page URL (starting with Braupartner + generic fallback).
Uses only Python standard library primitives so it works in Docker, Linux, and Windows Portable.
"""

from __future__ import annotations

import asyncio
import html as html_lib
import ipaddress
import json
import logging
import math
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.config import settings
from brewkeller.models import Supplier
from brewkeller.schemas.procurement import IngredientType, ProductLookupRead

logger = logging.getLogger(__name__)

FETCH_TIMEOUT_SEC = 6
MAX_HTML_BYTES = 1_500_000
MAX_SPEC_TEXT_CHARS = 20_000
MAX_REDIRECTS = 3

_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata",
        "metadata.google.internal",
        "metadata.goog",
        "169.254.169.254",
        "169.254.170.2",
        "fd00:ec2::254",
    }
)
_BLOCKED_SUFFIXES = (".local", ".localhost", ".internal", ".home.arpa")
_JSONLD_SCRIPT_RE = re.compile(
    r'<script[^>]{1,300}type=["\']application/ld\+json["\'][^>]{0,300}>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_TAG_RE = re.compile(r"<[^>]{1,500}>")
_WS_RE = re.compile(r"\s+")


class ProductLookupError(RuntimeError):
    """Raised when a product URL is rejected or cannot be retrieved/parsed."""


def _is_global_ip(raw_ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(raw_ip)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return (
        addr.is_global
        and not addr.is_private
        and not addr.is_loopback
        and not addr.is_link_local
        and not addr.is_multicast
        and not addr.is_reserved
        and not addr.is_unspecified
    )


def validate_public_product_url(raw_url: str, *, resolve_dns: bool = True) -> str:
    """Validate that a product URL points to a public HTTP(S) host (blocks SSRF targets)."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise ProductLookupError("Product URL cannot be empty.")
    if len(cleaned) > 500:
        raise ProductLookupError("Product URL must be 500 characters or fewer.")

    parsed = urllib.parse.urlsplit(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ProductLookupError("Product URL must use http:// or https://.")
    if parsed.username or parsed.password:
        raise ProductLookupError("Product URL must not contain credentials.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise ProductLookupError("Product URL must include a valid hostname.")
    if hostname in _BLOCKED_HOSTNAMES or hostname.endswith(_BLOCKED_SUFFIXES):
        raise ProductLookupError("Local or internal hostnames are not allowed.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise ProductLookupError("Product URL contains an invalid port.") from exc
    if port is not None and port not in (80, 443):
        raise ProductLookupError("Only standard HTTP(S) ports (80, 443) are allowed.")

    # Direct IP literal check
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        is_ip = False
    else:
        is_ip = True

    if is_ip:
        if not _is_global_ip(hostname):
            raise ProductLookupError("Private, loopback, or non-public IP addresses are blocked.")
        return cleaned

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(hostname, port or (443 if scheme == "https" else 80), type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise ProductLookupError("Could not resolve product host name.") from exc
        if not infos:
            raise ProductLookupError("Could not resolve product host name.")
        for info in infos:
            ip_str = str(info[4][0])
            if not _is_global_ip(ip_str):
                raise ProductLookupError("Target host resolves to a non-public IP address.")

    return cleaned


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-validates every HTTP redirect destination against SSRF rules."""

    def __init__(self) -> None:
        super().__init__()
        self.redirect_count = 0

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        self.redirect_count += 1
        if self.redirect_count > MAX_REDIRECTS:
            raise ProductLookupError("Too many redirects while loading product page.")
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        validate_public_product_url(resolved, resolve_dns=True)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _fetch_product_html_sync(url: str) -> tuple[str, str]:
    validated = validate_public_product_url(url, resolve_dns=True)
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    req = urllib.request.Request(  # noqa: S310 - scheme & SSRF validated above
        validated,
        headers={
            "User-Agent": f"BrewKeller/{settings.app_version} (+https://github.com/brewkeller)",
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
        },
    )
    try:
        with opener.open(req, timeout=FETCH_TIMEOUT_SEC) as resp:
            final_url = resp.geturl() or validated
            validate_public_product_url(final_url, resolve_dns=False)
            raw = resp.read(MAX_HTML_BYTES + 1)
            if len(raw) > MAX_HTML_BYTES:
                raw = raw[:MAX_HTML_BYTES]
            charset = resp.headers.get_content_charset() or "utf-8"
            try:
                text_body = raw.decode(charset, errors="replace")
            except LookupError:
                text_body = raw.decode("utf-8", errors="replace")
            return final_url, text_body
    except ProductLookupError:
        raise
    except urllib.error.HTTPError as exc:
        raise ProductLookupError(f"Shop returned HTTP {exc.code} for this product URL.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("Product URL lookup failed for %s: %s", validated, exc)
        raise ProductLookupError(
            "Could not reach the product page. Check the URL and internet connectivity."
        ) from exc


def _parse_de_float(raw: str | float | None) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val if math.isfinite(val) else None
    cleaned = str(raw).strip().replace("€", "").replace("%", "").strip()
    if len(cleaned) > 32:
        return None
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    else:
        cleaned = cleaned.replace(",", ".")
    try:
        val = float(cleaned)
    except (ValueError, OverflowError):
        return None
    return val if math.isfinite(val) else None


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    unescaped = html_lib.unescape(raw)
    stripped = _TAG_RE.sub(" ", unescaped)
    return _WS_RE.sub(" ", stripped).strip()


def _iter_jsonld_nodes(obj: Any) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    if isinstance(obj, list):
        for entry in obj:
            nodes.extend(_iter_jsonld_nodes(entry))
    elif isinstance(obj, dict):
        nodes.append(obj)
        if "@graph" in obj:
            nodes.extend(_iter_jsonld_nodes(obj["@graph"]))
    return nodes


def _extract_jsonld_product(html_text: str) -> dict[str, Any] | None:
    for match in _JSONLD_SCRIPT_RE.finditer(html_text):
        snippet = match.group(1).strip()
        if not snippet:
            continue
        try:
            parsed = json.loads(snippet)
        except json.JSONDecodeError:
            continue
        for node in _iter_jsonld_nodes(parsed):
            node_type = node.get("@type")
            if node_type == "Product" or (
                isinstance(node_type, list) and "Product" in node_type
            ):
                return node
    return None


def _extract_offer_price(product: dict[str, Any]) -> tuple[float | None, str]:
    offers = product.get("offers")
    if isinstance(offers, list):
        offers = offers[0] if offers else None
    if not isinstance(offers, dict):
        return None, "EUR"
    currency = str(offers.get("priceCurrency") or "EUR")
    for key in ("price", "lowPrice", "highPrice"):
        val = _parse_de_float(offers.get(key))
        if val is not None and val >= 0:
            return round(val, 4), currency
    nested = offers.get("offers")
    if isinstance(nested, list) and nested and isinstance(nested[0], dict):
        val = _parse_de_float(nested[0].get("price"))
        if val is not None:
            return round(val, 4), str(nested[0].get("priceCurrency") or currency)
    return None, currency


def _extract_brand(product: dict[str, Any]) -> str:
    brand = product.get("brand")
    if isinstance(brand, dict):
        return _clean_text(str(brand.get("name") or ""))
    if isinstance(brand, str):
        return _clean_text(brand)
    return ""


def _infer_ingredient_type(url: str, name: str, text: str) -> IngredientType | None:
    haystack = f"{url} {name}".lower()
    if any(k in haystack for k in ("hopfen", "pellet", "dolde", "lupulin", "cryo")):
        return "hop"
    if any(k in haystack for k in ("hefe", "yeast", "safale", "saflager", "safbrew", "lallemand", "wyeast", "whitelabs")):
        return "yeast"
    if any(k in haystack for k in ("malz", "malt", "cara", "pilsner", "münchner", "muenchner", "weizen", "röstgerste", "haferflocken")):
        return "malt"
    full = text.lower()
    if "alphasäure" in full or "alpha acid" in full:
        return "hop"
    if "vergärungsgrad" in full or "saccharomyces" in full:
        return "yeast"
    if "ebc" in full and "schüttung" in full:
        return "malt"
    return "misc"


def _extract_brewing_attributes(
    url: str, name: str, text: str, itype: IngredientType | None
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    bounded_text = (text or "")[:MAX_SPEC_TEXT_CHARS]
    combined = f"{(name or '')[:300]}\n{bounded_text}"
    lower_name = f"{url[:300]} {(name or '')[:300]}".lower()
    lower_all = combined.lower()

    # Malt attributes (bounded quantifiers + (?<!\d) prevent quadratic backtracking on long digit runs)
    ebc_range = re.search(
        r"(?:farbstärke|würzefarbe|farbe|ebc)[^0-9]{0,25}(?<!\d)(\d{1,5}(?:[.,]\d{1,3})?)\s{0,6}(?:-|–|bis)\s{0,6}(\d{1,5}(?:[.,]\d{1,3})?)\s{0,6}ebc",
        lower_all,
    )
    if ebc_range:
        cmin = _parse_de_float(ebc_range.group(1))
        cmax = _parse_de_float(ebc_range.group(2))
        if cmin is not None and cmax is not None:
            out["color_ebc_min"] = round(min(cmin, cmax), 1)
            out["color_ebc_max"] = round(max(cmin, cmax), 1)
            out["color_ebc"] = round((cmin + cmax) / 2.0, 1)
    else:
        ebc_single = re.search(r"(?<!\d)(\d{1,5}(?:[.,]\d{1,3})?)\s{0,6}ebc", lower_all)
        if ebc_single:
            cval = _parse_de_float(ebc_single.group(1))
            if cval is not None:
                out["color_ebc"] = round(cval, 1)

    share_m = re.search(r"(?:bis\s{1,4}zu|max\.?)\s{0,6}(?<!\d)(\d{1,3}(?:[.,]\d{1,2})?)\s{0,4}%", lower_all)
    if share_m and itype == "malt":
        sval = _parse_de_float(share_m.group(1))
        if sval is not None and 0 < sval <= 100:
            out["max_share_pct"] = round(sval, 1)

    if itype == "malt":
        if "ungeschrotet" in lower_name or "ungeschrotet" in lower_all:
            out["malt_form"] = "ungeschrotet"
        elif "geschrotet" in lower_name or "geschrotet" in lower_all:
            out["malt_form"] = "geschrotet"

    # Hop attributes
    alpha_range = re.search(
        r"alphasäure[^0-9]{0,20}(?:ca\.?\s{0,4})?(?<!\d)(\d{1,3}(?:[.,]\d{1,2})?)\s{0,6}(?:-|–|bis)\s{0,6}(\d{1,3}(?:[.,]\d{1,2})?)\s{0,4}%",
        lower_all,
    )
    if alpha_range:
        amin = _parse_de_float(alpha_range.group(1))
        amax = _parse_de_float(alpha_range.group(2))
        if amin is not None and amax is not None:
            out["alpha_acid_pct"] = round((amin + amax) / 2.0, 2)
    else:
        alpha_single = re.search(
            r"alphasäure[^0-9]{0,20}(?:ca\.?\s{0,4})?(?<!\d)(\d{1,3}(?:[.,]\d{1,2})?)\s{0,4}%",
            lower_all,
        )
        if alpha_single:
            aval = _parse_de_float(alpha_single.group(1))
            if aval is not None and 0 <= aval <= 35:
                out["alpha_acid_pct"] = round(aval, 2)

    harvest_m = re.search(r"erntejahr[^0-9]{0,12}(20\d{2})", lower_all)
    if harvest_m:
        out["harvest_year"] = int(harvest_m.group(1))

    if itype == "hop":
        if "dolde" in lower_all:
            out["hop_form"] = "Dolden"
        elif "pellet" in lower_all:
            out["hop_form"] = "Pellets"
        if "aromahopfen" in lower_all:
            out["hop_type"] = "Aroma"
        elif "bitterhopfen" in lower_all:
            out["hop_type"] = "Bitter"
        elif "universal" in lower_all or "dual" in lower_all:
            out["hop_type"] = "Universal"

    # Yeast attributes
    if itype == "yeast":
        if "untergärig" in lower_all or "untergaerig" in lower_all or "lager" in lower_name:
            out["yeast_type"] = "Untergärig"
        elif "weizen" in lower_all or "weißbier" in lower_all:
            out["yeast_type"] = "Weizen"
        elif "kveik" in lower_all:
            out["yeast_type"] = "Kveik"
        elif "obergärig" in lower_all or "obergaerig" in lower_all or "ale" in lower_name:
            out["yeast_type"] = "Obergärig"

        if "flüssighefe" in lower_all or "flüssig" in lower_name or "liquid" in lower_name:
            out["yeast_form"] = "Flüssig"
        elif "trockenhefe" in lower_all or "trocken" in lower_name or "dry" in lower_name:
            out["yeast_form"] = "Trocken"

        temp_m = re.search(
            r"temperatur(?:bereich)?[^0-9]{0,20}(?<!\d)(\d{1,3}(?:[.,]\d{1,2})?)\s{0,6}(?:-|–|bis)\s{0,6}(\d{1,3}(?:[.,]\d{1,2})?)\s{0,4}°?\s{0,4}c",
            lower_all,
        )
        if temp_m:
            tmin = _parse_de_float(temp_m.group(1))
            tmax = _parse_de_float(temp_m.group(2))
            if tmin is not None and tmax is not None:
                out["temp_min_c"] = round(min(tmin, tmax), 1)
                out["temp_max_c"] = round(max(tmin, tmax), 1)

        att_m = re.search(
            r"(?:end)?vergärungsgrad[^0-9]{0,20}(?<!\d)(\d{1,3}(?:[.,]\d{1,2})?)\s{0,6}(?:-|–|bis)\s{0,6}(\d{1,3}(?:[.,]\d{1,2})?)\s{0,4}%",
            lower_all,
        )
        if att_m:
            atmin = _parse_de_float(att_m.group(1))
            atmax = _parse_de_float(att_m.group(2))
            if atmin is not None and atmax is not None:
                out["attenuation_min_pct"] = round(min(atmin, atmax), 1)
                out["attenuation_max_pct"] = round(max(atmin, atmax), 1)
                out["attenuation_pct"] = round((atmin + atmax) / 2.0, 1)

        floc_m = re.search(r"(?:bruchbildung|absetzverhalten|flockung)[^a-zäöü]{0,12}(hoch|mittel|niedrig)", lower_all)
        if floc_m:
            out["flocculation"] = floc_m.group(1).capitalize()

    return out


@dataclass(slots=True)
class ParsedProductData:
    adapter_id: str
    product_url: str
    name: str = ""
    brand: str = ""
    supplier_sku: str = ""
    price_eur: float | None = None
    currency: str = "EUR"
    suggested_ingredient_type: IngredientType | None = None
    matched_supplier_hint: str = ""
    attributes: dict[str, Any] = field(default_factory=dict)
    notes_excerpt: str = ""
    warnings: list[str] = field(default_factory=list)


def parse_product_html(url: str, html_text: str) -> ParsedProductData:
    """Parse a single product HTML page using domain-specific or generic JSON-LD adapter."""
    parsed_url = urllib.parse.urlsplit(url)
    host = (parsed_url.hostname or "").lower()
    is_braupartner = host == "braupartner.de" or host.endswith(".braupartner.de")
    adapter_id = "braupartner_jsonld" if is_braupartner else "generic_jsonld"

    product = _extract_jsonld_product(html_text)
    warnings: list[str] = []

    if product is not None:
        name = _clean_text(str(product.get("name") or "")[:500])
        sku = _clean_text(str(product.get("sku") or product.get("mpn") or "")[:200])
        brand = _extract_brand(product)
        description = _clean_text(str(product.get("description") or "")[:MAX_SPEC_TEXT_CHARS])
        price_eur, currency = _extract_offer_price(product)
    else:
        title_m = re.search(r"<title[^>]{0,200}>(.*?)</title>", html_text[:50_000], re.IGNORECASE | re.DOTALL)
        name = _clean_text(title_m.group(1)[:500]) if title_m else ""
        sku = ""
        brand = ""
        description = ""
        price_eur, currency = None, "EUR"
        warnings.append("No schema.org/Product JSON-LD block found on this page.")

    # Use bounded description + bounded strip of page text for brewing specs
    page_text = _clean_text(html_text[:80_000])[:MAX_SPEC_TEXT_CHARS]
    spec_source = (f"{description}\n{page_text}" if description else page_text)[:MAX_SPEC_TEXT_CHARS]

    itype = _infer_ingredient_type(url, name, spec_source)
    attrs = _extract_brewing_attributes(url, name, spec_source, itype)

    excerpt = description[:240].strip() if description else ""
    return ParsedProductData(
        adapter_id=adapter_id,
        product_url=url,
        name=name[:140],
        brand=brand[:80],
        supplier_sku=sku[:80],
        price_eur=price_eur,
        currency=currency,
        suggested_ingredient_type=itype,
        matched_supplier_hint="Braupartner" if is_braupartner else host,
        attributes=attrs,
        notes_excerpt=excerpt,
        warnings=warnings,
    )


async def lookup_product_url(session: AsyncSession, url: str) -> ProductLookupRead:
    """Fetch and parse a single user-supplied product URL and match it against known suppliers."""
    final_url, html_text = await asyncio.to_thread(_fetch_product_html_sync, url)
    parsed = parse_product_html(final_url, html_text)

    # Try matching an existing supplier in the database by domain or name hint
    suppliers = (await session.execute(select(Supplier))).scalars().all()
    final_host = (urllib.parse.urlsplit(final_url).hostname or "").lower().removeprefix("www.")
    matched_supplier: Supplier | None = None
    for sup in suppliers:
        sup_host = (urllib.parse.urlsplit(sup.website_url or "").hostname or "").lower().removeprefix("www.")
        if sup_host and (final_host == sup_host or final_host.endswith(f".{sup_host}")):
            matched_supplier = sup
            break
        if parsed.matched_supplier_hint and sup.name.lower() == parsed.matched_supplier_hint.lower():
            matched_supplier = sup
            break

    attrs = parsed.attributes
    return ProductLookupRead(
        adapter_id=parsed.adapter_id,
        product_url=parsed.product_url,
        name=parsed.name,
        brand=parsed.brand,
        supplier_sku=parsed.supplier_sku,
        price_eur=parsed.price_eur,
        currency=parsed.currency,
        suggested_ingredient_type=parsed.suggested_ingredient_type,
        matched_supplier_id=matched_supplier.id if matched_supplier else None,
        matched_supplier_name=matched_supplier.name if matched_supplier else parsed.matched_supplier_hint,
        color_ebc=attrs.get("color_ebc"),
        color_ebc_min=attrs.get("color_ebc_min"),
        color_ebc_max=attrs.get("color_ebc_max"),
        max_share_pct=attrs.get("max_share_pct"),
        malt_form=attrs.get("malt_form", ""),
        alpha_acid_pct=attrs.get("alpha_acid_pct"),
        harvest_year=attrs.get("harvest_year"),
        hop_form=attrs.get("hop_form", ""),
        hop_type=attrs.get("hop_type", ""),
        yeast_type=attrs.get("yeast_type", ""),
        yeast_form=attrs.get("yeast_form", ""),
        temp_min_c=attrs.get("temp_min_c"),
        temp_max_c=attrs.get("temp_max_c"),
        attenuation_pct=attrs.get("attenuation_pct"),
        attenuation_min_pct=attrs.get("attenuation_min_pct"),
        attenuation_max_pct=attrs.get("attenuation_max_pct"),
        flocculation=attrs.get("flocculation", ""),
        notes_excerpt=parsed.notes_excerpt,
        warnings=parsed.warnings,
    )
