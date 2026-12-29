"""Extensible printer and exporter plugin architecture for abstract ingredient labels (v1.0).

Built-in plugins consume `IngredientLabelDocumentRead` and produce ready-to-use output
for Zebra ZPL II thermal printers, 62 mm thermal roll printers (Brother QL / Dymo),
A4 label sheets, Brother P-touch / mail-merge CSV, and canonical Label JSON v1.0.

Third-party plugins can register automatically via Python entry points under the group
`brewkeller.label_plugins` or programmatically via `register_label_plugin(...)`.
"""

from __future__ import annotations

import csv
import html
import importlib.metadata
import io
import json
import logging
from dataclasses import dataclass
from typing import Any, Protocol

from brewkeller.schemas.procurement import (
    IngredientLabelDocumentRead,
    IngredientLabelItemRead,
    LabelPluginMetadataRead,
    LabelPluginOptionChoiceRead,
    LabelPluginOptionRead,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class LabelExportResult:
    filename: str
    mime_type: str
    content: bytes


class LabelExporterPlugin(Protocol):
    """Contract implemented by all built-in and third-party label printer plugins."""

    metadata: LabelPluginMetadataRead

    def render(
        self,
        document: IngredientLabelDocumentRead,
        *,
        lang: str = "de",
        options: dict[str, Any] | None = None,
    ) -> LabelExportResult: ...


def _slug(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in (value or "").lower())
    cleaned = cleaned.strip("-")
    return cleaned or "labels"


def _fmt_date(d: Any, lang: str) -> str:
    if d is None:
        return "-"
    if lang == "en":
        return str(d)
    return d.strftime("%d.%m.%Y")


def _fmt_qty(item: IngredientLabelItemRead) -> str:
    if item.quantity is None:
        return "-"
    text = f"{item.quantity:.2f}".rstrip("0").rstrip(".")
    return f"{text} {item.unit}".strip()


def _type_label(itype: str, lang: str) -> str:
    labels = {
        "malt": ("Malz", "Malt"),
        "hop": ("Hopfen", "Hop"),
        "yeast": ("Hefe", "Yeast"),
        "misc": ("Zutat", "Misc"),
    }
    de_l, en_l = labels.get(itype, (itype, itype))
    return en_l if lang == "en" else de_l


# ---------------------------------------------------------------------------
# Built-in Plugin 1: Canonical Abstract Label JSON (v1.0)
# ---------------------------------------------------------------------------


class JsonV1LabelPlugin:
    metadata = LabelPluginMetadataRead(
        plugin_id="json-v1",
        name_de="Abstraktes Label-JSON (v1.0)",
        name_en="Abstract Label JSON (v1.0)",
        description_de="Strukturiertes Standardformat zur Weiterverarbeitung in eigenen Skripten oder Druckdiensten.",
        description_en="Structured standard payload for custom scripts or external print services.",
        category="data",
        mime_type="application/json; charset=utf-8",
        file_extension="json",
        previewable_html=False,
        options=[],
    )

    def render(
        self,
        document: IngredientLabelDocumentRead,
        *,
        lang: str = "de",
        options: dict[str, Any] | None = None,
    ) -> LabelExportResult:
        _ = (lang, options)
        payload = json.dumps(document.model_dump(mode="json"), indent=2, ensure_ascii=False)
        filename = f"brewkeller-labels-v{document.schema_version}-{_slug(document.source_reference)}.json"
        return LabelExportResult(
            filename=filename,
            mime_type=self.metadata.mime_type,
            content=payload.encode("utf-8"),
        )


# ---------------------------------------------------------------------------
# Built-in Plugin 2: Zebra ZPL II Thermal Printer
# ---------------------------------------------------------------------------


def _zpl_escape(text: str) -> str:
    return (text or "").replace("^", " ").replace("~", " ").replace("\r", " ").replace("\n", " ").strip()


class ZplThermalLabelPlugin:
    metadata = LabelPluginMetadataRead(
        plugin_id="zpl-thermal",
        name_de="Zebra ZPL II Thermo-Etiketten",
        name_en="Zebra ZPL II Thermal Labels",
        description_de="Erzeugt druckfertige ZPL-II-Befehle inkl. nativem QR-Code für Zebra und kompatible Thermodrucker.",
        description_en="Generates ready-to-print ZPL II commands with native QR codes for Zebra and compatible thermal printers.",
        category="thermal",
        mime_type="text/plain; charset=utf-8",
        file_extension="zpl",
        previewable_html=False,
        options=[
            LabelPluginOptionRead(
                key="dpi",
                label_de="Druckauflösung",
                label_en="Printer DPI",
                default="203",
                choices=[
                    LabelPluginOptionChoiceRead(value="203", label_de="203 DPI (8 dots/mm)", label_en="203 DPI (8 dots/mm)"),
                    LabelPluginOptionChoiceRead(value="300", label_de="300 DPI (12 dots/mm)", label_en="300 DPI (12 dots/mm)"),
                ],
            ),
            LabelPluginOptionRead(
                key="size",
                label_de="Etikettengröße",
                label_en="Label Size",
                default="62x40",
                choices=[
                    LabelPluginOptionChoiceRead(value="50x30", label_de="50 × 30 mm", label_en="50 × 30 mm"),
                    LabelPluginOptionChoiceRead(value="62x40", label_de="62 × 40 mm", label_en="62 × 40 mm"),
                    LabelPluginOptionChoiceRead(value="100x50", label_de="100 × 50 mm", label_en="100 × 50 mm"),
                ],
            ),
        ],
    )

    def render(
        self,
        document: IngredientLabelDocumentRead,
        *,
        lang: str = "de",
        options: dict[str, Any] | None = None,
    ) -> LabelExportResult:
        opts = options or {}
        dpi = 300 if str(opts.get("dpi", "203")) == "300" else 203
        dpmm = 12 if dpi == 300 else 8
        size_key = str(opts.get("size", "62x40"))
        size_map = {"50x30": (50, 30), "62x40": (62, 40), "100x50": (100, 50)}
        w_mm, h_mm = size_map.get(size_key, (62, 40))
        pw = w_mm * dpmm
        ll = h_mm * dpmm
        pad = 2 * dpmm
        qr_mag = 4 if dpi == 300 else 3
        qr_size = 18 * dpmm
        text_width = max(120, pw - qr_size - pad * 3)

        blocks: list[str] = []
        for item in document.items:
            attrs_text = " | ".join(
                f"{a.label_en if lang == 'en' else a.label_de}: {a.value}"
                for a in item.attributes[:3]
            )
            lot_lbl = "Lot" if lang == "en" else "Charge"
            mhd_lbl = "Best Before" if lang == "en" else "MHD"
            loc_lbl = "Loc" if lang == "en" else "Ort"
            sup_line = " / ".join(p for p in (item.supplier_name, item.supplier_sku) if p)

            lines = [
                "^XA",
                "^CI28",
                f"^PW{pw}",
                f"^LL{ll}",
                f"^FO{pad},{pad}^A0N,{int(3.2 * dpmm)},{int(2.8 * dpmm)}^FB{text_width},2,0,L^FD{_zpl_escape(item.title)}^FS",
                f"^FO{pad},{int(9.5 * dpmm)}^A0N,{int(2.2 * dpmm)},{int(2.0 * dpmm)}^FB{text_width},1,0,L^FD{_zpl_escape(attrs_text or item.subtitle)}^FS",
                f"^FO{pad},{int(14.5 * dpmm)}^A0N,{int(2.2 * dpmm)},{int(2.0 * dpmm)}^FD{lot_lbl}: {_zpl_escape(item.lot_number or '-')}^FS",
                f"^FO{pad},{int(18.5 * dpmm)}^A0N,{int(2.2 * dpmm)},{int(2.0 * dpmm)}^FD{mhd_lbl}: {_fmt_date(item.best_before_date, lang)}  |  {_zpl_escape(_fmt_qty(item))}^FS",
                f"^FO{pad},{int(22.5 * dpmm)}^A0N,{int(2.0 * dpmm)},{int(1.9 * dpmm)}^FD{loc_lbl}: {_zpl_escape(item.storage_location or '-')}^FS",
            ]
            if sup_line:
                lines.append(
                    f"^FO{pad},{int(26.0 * dpmm)}^A0N,{int(1.9 * dpmm)},{int(1.8 * dpmm)}^FB{text_width},1,0,L^FD{_zpl_escape(sup_line)}^FS"
                )
            if item.qr_payload:
                qr_x = max(pad, pw - qr_size - pad)
                lines.append(f"^FO{qr_x},{pad}^BQN,2,{qr_mag}^FDQA,{_zpl_escape(item.qr_payload)}^FS")
            lines.append("^XZ")
            blocks.append("\n".join(lines))

        content = "\n\n".join(blocks).encode("utf-8")
        filename = f"brewkeller-labels-{size_key}-{dpi}dpi-{_slug(document.source_reference)}.zpl"
        return LabelExportResult(filename=filename, mime_type=self.metadata.mime_type, content=content)


# ---------------------------------------------------------------------------
# Built-in Plugin 3: A4 Sheet HTML (Print / PDF)
# ---------------------------------------------------------------------------


def _render_html_card(item: IngredientLabelItemRead, lang: str, *, compact: bool = False) -> str:
    attrs_html = "".join(
        f'<span class="attr"><strong>{html.escape(a.label_en if lang == "en" else a.label_de)}:</strong> {html.escape(a.value)}</span>'
        for a in item.attributes
    )
    lot_lbl = "Lot:" if lang == "en" else "Charge:"
    mhd_lbl = "Best before:" if lang == "en" else "MHD:"
    rec_lbl = "Received:" if lang == "en" else "Eingang:"
    qty_lbl = "Qty:" if lang == "en" else "Menge:"
    sup_lbl = "Supplier / SKU:" if lang == "en" else "Lieferant / SKU:"
    sup_val = " · ".join(p for p in (item.supplier_name, item.supplier_sku) if p) or "-"

    loc_badge = (
        f'<span class="loc">{html.escape(item.storage_location)}</span>'
        if item.storage_location
        else ""
    )
    subtitle_html = (
        f'<div class="sub">{html.escape(item.subtitle)}</div>' if item.subtitle else ""
    )
    card_cls = "card compact" if compact else "card"
    return (
        f'<article class="{card_cls}">'
        f'  <div class="head">'
        f'    <span class="badge">{html.escape(_type_label(item.ingredient_type, lang))}</span>'
        f"    {loc_badge}"
        f"  </div>"
        f'  <h2 class="title">{html.escape(item.title)}</h2>'
        f"  {subtitle_html}"
        f'  <div class="attrs">{attrs_html}</div>'
        f'  <dl class="meta">'
        f"    <div><dt>{lot_lbl}</dt><dd>{html.escape(item.lot_number or '-')}</dd></div>"
        f"    <div><dt>{mhd_lbl}</dt><dd>{html.escape(_fmt_date(item.best_before_date, lang))}</dd></div>"
        f"    <div><dt>{rec_lbl}</dt><dd>{html.escape(_fmt_date(item.received_date, lang))}</dd></div>"
        f"    <div><dt>{qty_lbl}</dt><dd>{html.escape(_fmt_qty(item))}</dd></div>"
        f'    <div class="wide"><dt>{sup_lbl}</dt><dd>{html.escape(sup_val)}</dd></div>'
        f"  </dl>"
        f"</article>"
    )


class HtmlA4SheetLabelPlugin:
    metadata = LabelPluginMetadataRead(
        plugin_id="html-a4-sheet",
        name_de="A4-Etikettenbogen (HTML / PDF-Druck)",
        name_en="A4 Label Sheet (HTML / PDF Print)",
        description_de="Eigenständiger A4-Druckbogen für Standarddrucker oder Klebeetiketten (2×4, 2×5 oder 3×7 Raster).",
        description_en="Standalone A4 print sheet for standard printers or adhesive sheets (2×4, 2×5, or 3×7 grid).",
        category="sheet",
        mime_type="text/html; charset=utf-8",
        file_extension="html",
        previewable_html=True,
        options=[
            LabelPluginOptionRead(
                key="grid",
                label_de="A4-Raster",
                label_en="A4 Grid",
                default="2x4",
                choices=[
                    LabelPluginOptionChoiceRead(value="2x4", label_de="2 × 4 (8 Etiketten / Seite)", label_en="2 × 4 (8 labels / page)"),
                    LabelPluginOptionChoiceRead(value="2x5", label_de="2 × 5 (10 Etiketten / Seite)", label_en="2 × 5 (10 labels / page)"),
                    LabelPluginOptionChoiceRead(value="3x7", label_de="3 × 7 (21 Etiketten / Seite)", label_en="3 × 7 (21 labels / page)"),
                ],
            ),
            LabelPluginOptionRead(
                key="show_cut_lines",
                label_de="Rahmen / Schnittlinien",
                label_en="Borders / Cut Lines",
                default="yes",
                choices=[
                    LabelPluginOptionChoiceRead(value="yes", label_de="Anzeigen", label_en="Show"),
                    LabelPluginOptionChoiceRead(value="no", label_de="Ohne Rahmen (Klebeetiketten)", label_en="Borderless (adhesive sheets)"),
                ],
            ),
        ],
    )

    def render(
        self,
        document: IngredientLabelDocumentRead,
        *,
        lang: str = "de",
        options: dict[str, Any] | None = None,
    ) -> LabelExportResult:
        opts = options or {}
        grid_key = str(opts.get("grid", "2x4"))
        grid_cfg = {"2x4": (2, 62), "2x5": (2, 50), "3x7": (3, 36)}
        cols, min_h_mm = grid_cfg.get(grid_key, (2, 62))
        show_borders = str(opts.get("show_cut_lines", "yes")) != "no"
        border_css = "1px dashed #333" if show_borders else "1px solid transparent"
        compact = cols >= 3

        cards_html = "\n".join(_render_html_card(item, lang, compact=compact) for item in document.items)
        page_title = f"BrewKeller Labels ({grid_key})"
        doc_html = f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8" />
  <title>{html.escape(page_title)}</title>
  <style>
    @page {{ size: A4 portrait; margin: 10mm; }}
    * {{ box-sizing: border-box; }}
    body {{ font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; color: #111; background: #fff; margin: 0; padding: 8mm; }}
    .grid {{ display: grid; grid-template-columns: repeat({cols}, 1fr); gap: 3mm; }}
    .card {{ border: {border_css}; border-radius: 2mm; padding: 3.5mm; min-height: {min_h_mm}mm; break-inside: avoid; display: flex; flex-direction: column; justify-content: space-between; }}
    .card.compact {{ padding: 2.2mm; font-size: 9px; }}
    .head {{ display: flex; flex-wrap: wrap; gap: 1.5mm; align-items: center; margin-bottom: 1.5mm; }}
    .badge {{ background: #111; color: #fff; font-size: 9px; font-weight: 700; text-transform: uppercase; padding: 0.6mm 1.6mm; border-radius: 1mm; }}
    .loc {{ border: 1px solid #555; font-size: 9px; font-weight: 600; padding: 0.4mm 1.5mm; border-radius: 1mm; }}
    .title {{ margin: 0 0 1mm; font-size: {12 if compact else 14}px; line-height: 1.2; }}
    .sub {{ font-size: {9 if compact else 11}px; color: #444; margin-bottom: 1.5mm; }}
    .attrs {{ display: flex; flex-wrap: wrap; gap: 1.2mm; margin-bottom: 2mm; }}
    .attr {{ background: #f2f2f2; font-size: {8.5 if compact else 10}px; padding: 0.5mm 1.4mm; border-radius: 1mm; }}
    .meta {{ display: grid; grid-template-columns: 1fr 1fr; gap: 0.8mm 2.5mm; margin: 0; font-size: {8.5 if compact else 10}px; }}
    .meta div {{ display: flex; gap: 1mm; }}
    .meta div.wide {{ grid-column: 1 / -1; }}
    .meta dt {{ font-weight: 700; margin: 0; }}
    .meta dd {{ margin: 0; }}
    @media print {{ body {{ padding: 0; }} }}
  </style>
</head>
<body>
  <main class="grid">
    {cards_html}
  </main>
</body>
</html>
"""
        filename = f"brewkeller-a4-{grid_key}-{_slug(document.source_reference)}.html"
        return LabelExportResult(
            filename=filename,
            mime_type=self.metadata.mime_type,
            content=doc_html.encode("utf-8"),
        )


# ---------------------------------------------------------------------------
# Built-in Plugin 4: 62 mm Continuous / Thermal Roll HTML (Brother QL / Dymo)
# ---------------------------------------------------------------------------


class HtmlThermal62LabelPlugin:
    metadata = LabelPluginMetadataRead(
        plugin_id="html-thermal-62",
        name_de="Thermo-Etikett 62 mm (Brother QL / Endlos)",
        name_en="Thermal Roll 62 mm (Brother QL / Continuous)",
        description_de="Kompaktes 62-mm-Einzel-Etikett für Browser-Druck über Brother-QL- oder Dymo-Treiber.",
        description_en="Compact 62 mm single-label stream for browser printing via Brother QL or Dymo drivers.",
        category="thermal",
        mime_type="text/html; charset=utf-8",
        file_extension="html",
        previewable_html=True,
        options=[
            LabelPluginOptionRead(
                key="length_mm",
                label_de="Etikettenlänge",
                label_en="Label Length",
                default="auto",
                choices=[
                    LabelPluginOptionChoiceRead(value="auto", label_de="Automatisch (Endlosband)", label_en="Auto (continuous tape)"),
                    LabelPluginOptionChoiceRead(value="40", label_de="40 mm (kompakt)", label_en="40 mm (compact)"),
                    LabelPluginOptionChoiceRead(value="60", label_de="60 mm (Standard)", label_en="60 mm (standard)"),
                ],
            )
        ],
    )

    def render(
        self,
        document: IngredientLabelDocumentRead,
        *,
        lang: str = "de",
        options: dict[str, Any] | None = None,
    ) -> LabelExportResult:
        opts = options or {}
        len_key = str(opts.get("length_mm", "auto"))
        min_h = "auto" if len_key == "auto" else f"{int(len_key)}mm"
        page_size = f"62mm {min_h}" if len_key != "auto" else "62mm auto"

        cards_html = "\n".join(_render_html_card(item, lang, compact=True) for item in document.items)
        doc_html = f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8" />
  <title>BrewKeller 62mm Thermal Labels</title>
  <style>
    @page {{ size: {page_size}; margin: 2mm; }}
    * {{ box-sizing: border-box; }}
    body {{ font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; color: #000; background: #fff; margin: 0; padding: 0; width: 58mm; }}
    .card {{ width: 58mm; min-height: {min_h}; border: 1px solid #000; border-radius: 1.5mm; padding: 2mm; margin-bottom: 3mm; page-break-after: always; break-inside: avoid; }}
    .card:last-child {{ page-break-after: auto; }}
    .head {{ display: flex; flex-wrap: wrap; gap: 1mm; align-items: center; margin-bottom: 1mm; }}
    .badge {{ background: #000; color: #fff; font-size: 8px; font-weight: 700; text-transform: uppercase; padding: 0.4mm 1.2mm; border-radius: 0.8mm; }}
    .loc {{ border: 1px solid #000; font-size: 8px; font-weight: 600; padding: 0.3mm 1mm; border-radius: 0.8mm; }}
    .title {{ margin: 0 0 0.8mm; font-size: 11px; line-height: 1.15; }}
    .sub {{ font-size: 8.5px; color: #222; margin-bottom: 1mm; }}
    .attrs {{ display: flex; flex-wrap: wrap; gap: 0.8mm; margin-bottom: 1.2mm; }}
    .attr {{ background: #eee; font-size: 8px; padding: 0.3mm 1mm; border-radius: 0.6mm; }}
    .meta {{ display: grid; grid-template-columns: 1fr 1fr; gap: 0.5mm 1.5mm; margin: 0; font-size: 8px; }}
    .meta div {{ display: flex; gap: 0.8mm; }}
    .meta div.wide {{ grid-column: 1 / -1; }}
    .meta dt {{ font-weight: 700; margin: 0; }}
    .meta dd {{ margin: 0; }}
  </style>
</head>
<body>
  {cards_html}
</body>
</html>
"""
        filename = f"brewkeller-thermal-62mm-{_slug(document.source_reference)}.html"
        return LabelExportResult(
            filename=filename,
            mime_type=self.metadata.mime_type,
            content=doc_html.encode("utf-8"),
        )


# ---------------------------------------------------------------------------
# Built-in Plugin 5: CSV Mail-Merge (Brother P-touch Editor / Dymo Connect)
# ---------------------------------------------------------------------------


class CsvMailMergeLabelPlugin:
    metadata = LabelPluginMetadataRead(
        plugin_id="csv-mailmerge",
        name_de="CSV-Export (P-touch Editor / Dymo / Seriendruck)",
        name_en="CSV Export (P-touch Editor / Dymo / Mail Merge)",
        description_de="UTF-8-CSV-Tabelle für direkten Import in Brother P-touch Editor, Dymo Connect oder LibreOffice.",
        description_en="UTF-8 CSV table ready for import into Brother P-touch Editor, Dymo Connect, or LibreOffice.",
        category="data",
        mime_type="text/csv; charset=utf-8",
        file_extension="csv",
        previewable_html=False,
        options=[
            LabelPluginOptionRead(
                key="delimiter",
                label_de="Trennzeichen",
                label_en="Delimiter",
                default=";",
                choices=[
                    LabelPluginOptionChoiceRead(value=";", label_de="Semikolon (;) – DE Standard", label_en="Semicolon (;) – EU default"),
                    LabelPluginOptionChoiceRead(value=",", label_de="Komma (,)", label_en="Comma (,)"),
                ],
            )
        ],
    )

    def render(
        self,
        document: IngredientLabelDocumentRead,
        *,
        lang: str = "de",
        options: dict[str, Any] | None = None,
    ) -> LabelExportResult:
        opts = options or {}
        delim = "," if str(opts.get("delimiter", ";")) == "," else ";"
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=delim)
        writer.writerow(
            [
                "label_id",
                "ingredient_type",
                "title",
                "subtitle",
                "attributes",
                "lot_number",
                "best_before_date",
                "received_date",
                "storage_location",
                "supplier_name",
                "supplier_sku",
                "quantity",
                "unit",
                "qr_payload",
            ]
        )
        def _csv_safe(value: Any) -> str:
            text = "" if value is None else str(value)
            if not text:
                return ""
            stripped = text.lstrip(" ")
            if text[0] in ("=", "+", "-", "@", "\t", "\r") or (
                stripped and stripped[0] in ("=", "+", "-", "@")
            ):
                return "'" + text
            return text

        for item in document.items:
            attrs_joined = " | ".join(
                f"{a.label_en if lang == 'en' else a.label_de}: {a.value}"
                for a in item.attributes
            )
            writer.writerow(
                [
                    _csv_safe(item.label_id),
                    _csv_safe(_type_label(item.ingredient_type, lang)),
                    _csv_safe(item.title),
                    _csv_safe(item.subtitle),
                    _csv_safe(attrs_joined),
                    _csv_safe(item.lot_number),
                    _csv_safe(_fmt_date(item.best_before_date, lang)),
                    _csv_safe(_fmt_date(item.received_date, lang)),
                    _csv_safe(item.storage_location),
                    _csv_safe(item.supplier_name),
                    _csv_safe(item.supplier_sku),
                    "" if item.quantity is None else item.quantity,
                    _csv_safe(item.unit),
                    _csv_safe(item.qr_payload),
                ]
            )
        # Prefix UTF-8 BOM for seamless Windows / Excel / P-touch Editor import
        content = ("\ufeff" + buf.getvalue()).encode("utf-8")
        filename = f"brewkeller-labels-{_slug(document.source_reference)}.csv"
        return LabelExportResult(filename=filename, mime_type=self.metadata.mime_type, content=content)


# ---------------------------------------------------------------------------
# Plugin Registry & Entry-Point Discovery
# ---------------------------------------------------------------------------

_PLUGINS: dict[str, LabelExporterPlugin] = {}
_ENTRY_POINTS_LOADED = False


def register_label_plugin(plugin: LabelExporterPlugin) -> None:
    """Register or override a label printer/exporter plugin by its plugin_id."""
    _PLUGINS[plugin.metadata.plugin_id] = plugin


def _ensure_plugins_loaded() -> None:
    global _ENTRY_POINTS_LOADED
    if not _PLUGINS:
        for builtin in (
            HtmlA4SheetLabelPlugin(),
            HtmlThermal62LabelPlugin(),
            ZplThermalLabelPlugin(),
            CsvMailMergeLabelPlugin(),
            JsonV1LabelPlugin(),
        ):
            register_label_plugin(builtin)
    if not _ENTRY_POINTS_LOADED:
        _ENTRY_POINTS_LOADED = True
        try:
            eps = importlib.metadata.entry_points(group="brewkeller.label_plugins")
        except (ImportError, OSError, RuntimeError, ValueError):
            eps = ()
        for ep in eps:
            try:
                loaded = ep.load()
                plugin = loaded() if callable(loaded) else loaded
                if hasattr(plugin, "metadata") and hasattr(plugin, "render"):
                    register_label_plugin(plugin)
            except (ImportError, AttributeError, TypeError, ValueError, RuntimeError, OSError) as exc:
                logger.warning("Failed to load external label plugin %s: %s", ep.name, exc)


def list_label_plugins() -> list[LabelPluginMetadataRead]:
    _ensure_plugins_loaded()
    return [p.metadata for p in _PLUGINS.values()]


def get_label_plugin(plugin_id: str) -> LabelExporterPlugin | None:
    _ensure_plugins_loaded()
    return _PLUGINS.get(plugin_id)


def export_labels_with_plugin(
    plugin_id: str,
    document: IngredientLabelDocumentRead,
    *,
    lang: str = "de",
    options: dict[str, Any] | None = None,
) -> LabelExportResult:
    plugin = get_label_plugin(plugin_id)
    if plugin is None:
        raise KeyError(f"Unknown label plugin: {plugin_id}")
    return plugin.render(document, lang=lang, options=options)
