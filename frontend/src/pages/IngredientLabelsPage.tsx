import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import {
  ArrowLeft,
  Check,
  Copy,
  Download,
  ExternalLink,
  Loader2,
  Printer,
  Puzzle,
  Tag,
} from "lucide-react";
import {
  exportLabelsViaPlugin,
  useGoodsReceipts,
  useHops,
  useIngredientLabels,
  useLabelPlugins,
  useMalts,
  useMiscIngredients,
  useYeasts,
} from "../api/hooks";
import type { IngredientLabelRequest, IngredientType, LabelSelectionItem } from "../api/types";
import { useI18n } from "../context/I18nContext";
import { formatDate, formatNum, translateStoredLabel } from "../utils/brewing";
import { Button, Card, Select } from "../components/ui/primitives";

function parseItemsParam(raw: string | null): LabelSelectionItem[] {
  if (!raw) return [];
  const validTypes = new Set<IngredientType>(["malt", "hop", "yeast", "misc"]);
  const out: LabelSelectionItem[] = [];
  for (const part of raw.split(",")) {
    const [typeStr, idStr, copiesStr] = part.trim().split(":");
    const id = Number(idStr);
    const copies = copiesStr ? Math.max(1, Math.min(50, Number(copiesStr) || 1)) : 1;
    if (validTypes.has(typeStr as IngredientType) && Number.isInteger(id) && id > 0) {
      out.push({ ingredient_type: typeStr as IngredientType, ingredient_id: id, copies });
    }
  }
  return out;
}

export function IngredientLabelsPage() {
  const { lang, tr } = useI18n();
  const [searchParams, setSearchParams] = useSearchParams();
  const [copiedJson, setCopiedJson] = useState(false);
  const [selectedPluginId, setSelectedPluginId] = useState("html-a4-sheet");
  const [pluginOptions, setPluginOptions] = useState<Record<string, string>>({});
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const receiptIdParam = searchParams.get("receiptId");
  const parsedReceiptId = receiptIdParam ? Number(receiptIdParam) : null;
  const parsedItems = useMemo(() => parseItemsParam(searchParams.get("items")), [searchParams]);

  const { data: receipts = [] } = useGoodsReceipts();
  const { data: malts = [] } = useMalts();
  const { data: hops = [] } = useHops();
  const { data: yeasts = [] } = useYeasts();
  const { data: miscs = [] } = useMiscIngredients();
  const { data: plugins = [] } = useLabelPlugins();

  const [manualItems, setManualItems] = useState<LabelSelectionItem[]>([]);

  const selectedPlugin = useMemo(
    () => plugins.find((p) => p.plugin_id === selectedPluginId) ?? plugins[0] ?? null,
    [plugins, selectedPluginId]
  );

  useEffect(() => {
    if (!selectedPlugin) return;
    if (selectedPlugin.plugin_id !== selectedPluginId) {
      setSelectedPluginId(selectedPlugin.plugin_id);
    }
    const defaults: Record<string, string> = {};
    for (const opt of selectedPlugin.options) {
      defaults[opt.key] = opt.default;
    }
    setPluginOptions(defaults);
    setExportError(null);
  }, [selectedPlugin?.plugin_id]);

  const effectiveItems = parsedItems.length > 0 ? parsedItems : manualItems;
  const baseUrl = typeof window !== "undefined" ? window.location.origin : "";

  const labelRequest: IngredientLabelRequest = useMemo(() => {
    if (parsedReceiptId && Number.isInteger(parsedReceiptId) && parsedReceiptId > 0) {
      return { receipt_id: parsedReceiptId, base_url: baseUrl };
    }
    return { items: effectiveItems, base_url: baseUrl };
  }, [parsedReceiptId, effectiveItems, baseUrl]);

  const hasSelection = Boolean(labelRequest.receipt_id) || (labelRequest.items?.length ?? 0) > 0;
  const { data: labelDoc, isLoading } = useIngredientLabels(labelRequest, hasSelection);

  const addManualItem = (ingredient_type: IngredientType, ingredient_id: number) => {
    if (!ingredient_id) return;
    setManualItems((prev) => {
      const existing = prev.find(
        (x) => x.ingredient_type === ingredient_type && x.ingredient_id === ingredient_id
      );
      if (existing) {
        return prev.map((x) =>
          x.ingredient_type === ingredient_type && x.ingredient_id === ingredient_id
            ? { ...x, copies: Math.min(50, (x.copies ?? 1) + 1) }
            : x
        );
      }
      return [...prev, { ingredient_type, ingredient_id, copies: 1 }];
    });
  };

  const handleCopyJson = async () => {
    if (!labelDoc) return;
    await navigator.clipboard.writeText(JSON.stringify(labelDoc, null, 2));
    setCopiedJson(true);
    window.setTimeout(() => setCopiedJson(false), 2000);
  };

  const handlePluginExport = async (openInNewTab = false) => {
    if (!selectedPlugin || !hasSelection) return;
    setExporting(true);
    setExportError(null);
    try {
      await exportLabelsViaPlugin(
        {
          ...labelRequest,
          plugin_id: selectedPlugin.plugin_id,
          lang,
          options: pluginOptions,
        },
        { openInNewTab }
      );
    } catch (err) {
      setExportError(
        err instanceof Error
          ? err.message
          : tr("Plugin-Export fehlgeschlagen.", "Plugin export failed.")
      );
    } finally {
      setExporting(false);
    }
  };

  const ingredientTypeBadge = (itype: IngredientType) => {
    if (itype === "malt") return tr("Malz", "Malt");
    if (itype === "hop") return tr("Hopfen", "Hop");
    if (itype === "yeast") return tr("Hefe", "Yeast");
    return tr("Zutat", "Misc");
  };

  const pluginCategoryLabel = (cat: "data" | "thermal" | "sheet") => {
    if (cat === "thermal") return tr("Thermo", "Thermal");
    if (cat === "sheet") return tr("Bogen", "Sheet");
    return tr("Daten", "Data");
  };

  return (
    <div className="space-y-5">
      {/* Screen Toolbar */}
      <div className="print:hidden space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-2.5 min-w-0">
            <Link
              to="/rohstoffe"
              className="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 text-stone-600 dark:text-stone-300 hover:bg-stone-50 dark:hover:bg-stone-700"
            >
              <ArrowLeft className="h-4 w-4" />
            </Link>
            <div className="min-w-0">
              <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-stone-900 dark:text-stone-100">
                {tr("Rohstoff-Auszeichnung", "Ingredient Labeling")}
              </h1>
              <p className="text-xs sm:text-sm text-stone-500 dark:text-stone-400 mt-0.5">
                {tr(
                  "Abstraktes Etiketten-Format (Schema v1.0) mit erweiterbaren Drucker- und Export-Plugins.",
                  "Abstract label format (Schema v1.0) with extensible printer and export plugins."
                )}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={!labelDoc || labelDoc.items.length === 0}
              onClick={handleCopyJson}
            >
              {copiedJson ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copiedJson ? tr("JSON kopiert", "JSON copied") : tr("JSON kopieren", "Copy JSON")}
            </Button>
            <Button
              size="sm"
              disabled={!labelDoc || labelDoc.items.length === 0}
              onClick={() => window.print()}
            >
              <Printer className="h-3.5 w-3.5" /> {tr("Browser-Druck", "Browser Print")}
            </Button>
          </div>
        </div>

        {/* Source Picker */}
        <Card className="p-4 space-y-3">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-stone-600 dark:text-stone-300">
                {tr("Aus Wareneingang laden", "Load from goods receipt")}
              </label>
              <Select
                value={parsedReceiptId ? String(parsedReceiptId) : ""}
                onChange={(e) => {
                  const val = e.target.value;
                  if (val) {
                    setManualItems([]);
                    setSearchParams({ receiptId: val });
                  } else {
                    setSearchParams({});
                  }
                }}
              >
                <option value="">{tr("Wareneingang wählen…", "Select goods receipt…")}</option>
                {receipts.map((r) => (
                  <option key={r.id} value={r.id}>
                    {formatDate(r.received_date)} · {r.supplier_name_snapshot || tr("Lieferung", "Delivery")}{" "}
                    {r.reference_number ? `(${r.reference_number})` : `#${r.id}`} ({r.items.length})
                  </option>
                ))}
              </Select>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-semibold text-stone-600 dark:text-stone-300">
                {tr("Rohstoff manuell hinzufügen", "Add ingredient manually")}
              </label>
              <Select
                value=""
                onChange={(e) => {
                  const [itype, idStr] = e.target.value.split(":");
                  if (itype && idStr) {
                    if (parsedReceiptId || parsedItems.length > 0) {
                      setSearchParams({});
                    }
                    addManualItem(itype as IngredientType, Number(idStr));
                  }
                }}
              >
                <option value="">{tr("Rohstoff auswählen…", "Choose ingredient…")}</option>
                <optgroup label={tr("Malz", "Malts")}>
                  {malts.map((m) => (
                    <option key={`malt-${m.id}`} value={`malt:${m.id}`}>
                      {m.name}
                    </option>
                  ))}
                </optgroup>
                <optgroup label={tr("Hopfen", "Hops")}>
                  {hops.map((h) => (
                    <option key={`hop-${h.id}`} value={`hop:${h.id}`}>
                      {h.name}
                    </option>
                  ))}
                </optgroup>
                <optgroup label={tr("Hefe", "Yeasts")}>
                  {yeasts.map((y) => (
                    <option key={`yeast-${y.id}`} value={`yeast:${y.id}`}>
                      {y.name}
                    </option>
                  ))}
                </optgroup>
                <optgroup label={tr("Weitere Zutaten", "Other Ingredients")}>
                  {miscs.map((m) => (
                    <option key={`misc-${m.id}`} value={`misc:${m.id}`}>
                      {m.name}
                    </option>
                  ))}
                </optgroup>
              </Select>
            </div>
          </div>

          {manualItems.length > 0 && parsedItems.length === 0 && !parsedReceiptId && (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              {manualItems.map((sel) => (
                <span
                  key={`${sel.ingredient_type}-${sel.ingredient_id}`}
                  className="inline-flex items-center gap-1.5 rounded-full bg-stone-100 dark:bg-stone-800 px-2.5 py-1 text-xs text-stone-700 dark:text-stone-200"
                >
                  {ingredientTypeBadge(sel.ingredient_type)} #{sel.ingredient_id} × {sel.copies ?? 1}
                  <button
                    type="button"
                    className="text-stone-400 hover:text-rose-600 cursor-pointer"
                    onClick={() =>
                      setManualItems((prev) =>
                        prev.filter(
                          (x) =>
                            !(
                              x.ingredient_type === sel.ingredient_type &&
                              x.ingredient_id === sel.ingredient_id
                            )
                        )
                      )
                    }
                  >
                    ×
                  </button>
                </span>
              ))}
              <button
                type="button"
                className="text-xs text-rose-600 hover:underline cursor-pointer"
                onClick={() => setManualItems([])}
              >
                {tr("Auswahl leeren", "Clear selection")}
              </button>
            </div>
          )}
        </Card>

        {/* Printer & Exporter Plugins */}
        {plugins.length > 0 && (
          <Card className="p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-stone-600 dark:text-stone-300">
                <Puzzle className="h-3.5 w-3.5 text-amber-600" />
                {tr("Drucker- & Export-Plugins", "Printer & Export Plugins")}
              </div>
              {selectedPlugin && (
                <span className="rounded bg-stone-100 dark:bg-stone-800 px-2 py-0.5 text-[11px] font-medium text-stone-600 dark:text-stone-300">
                  {pluginCategoryLabel(selectedPlugin.category)} · .{selectedPlugin.file_extension}
                </span>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
              <div className="space-y-1 md:col-span-1">
                <label className="text-xs font-medium text-stone-600 dark:text-stone-300">
                  {tr("Ausgabe-Plugin", "Output Plugin")}
                </label>
                <Select
                  value={selectedPlugin?.plugin_id ?? ""}
                  onChange={(e) => setSelectedPluginId(e.target.value)}
                >
                  {plugins.map((p) => (
                    <option key={p.plugin_id} value={p.plugin_id}>
                      {lang === "en" ? p.name_en : p.name_de}
                    </option>
                  ))}
                </Select>
              </div>

              {selectedPlugin?.options.map((opt) => (
                <div key={opt.key} className="space-y-1">
                  <label className="text-xs font-medium text-stone-600 dark:text-stone-300">
                    {lang === "en" ? opt.label_en : opt.label_de}
                  </label>
                  <Select
                    value={pluginOptions[opt.key] ?? opt.default}
                    onChange={(e) =>
                      setPluginOptions((prev) => ({ ...prev, [opt.key]: e.target.value }))
                    }
                  >
                    {opt.choices.map((c) => (
                      <option key={c.value} value={c.value}>
                        {lang === "en" ? c.label_en : c.label_de}
                      </option>
                    ))}
                  </Select>
                </div>
              ))}
            </div>

            {selectedPlugin && (
              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                <p className="text-xs text-stone-500 dark:text-stone-400">
                  {lang === "en" ? selectedPlugin.description_en : selectedPlugin.description_de}
                </p>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  {selectedPlugin.previewable_html && (
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={!labelDoc || labelDoc.items.length === 0 || exporting}
                      onClick={() => handlePluginExport(true)}
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                      {tr("Druckansicht öffnen", "Open Print View")}
                    </Button>
                  )}
                  <Button
                    size="sm"
                    disabled={!labelDoc || labelDoc.items.length === 0 || exporting}
                    onClick={() => handlePluginExport(false)}
                  >
                    {exporting ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Download className="h-3.5 w-3.5" />
                    )}
                    {tr("Mit Plugin exportieren", "Export via Plugin")}
                  </Button>
                </div>
              </div>
            )}

            {exportError && (
              <p className="text-xs text-rose-600 dark:text-rose-400">{exportError}</p>
            )}
          </Card>
        )}
      </div>

      {/* Label Preview / Printable Grid */}
      {!hasSelection ? (
        <Card className="p-10 text-center space-y-2 print:hidden">
          <Tag className="h-8 w-8 text-stone-300 dark:text-stone-600 mx-auto" />
          <div className="text-sm font-medium text-stone-600 dark:text-stone-300">
            {tr("Noch keine Rohstoffe für Etiketten gewählt", "No ingredients selected for labels")}
          </div>
          <p className="text-xs text-stone-400">
            {tr(
              "Wähle oben einen Wareneingang oder einzelne Rohstoffe aus. Nutze den Browser-Druck oder ein Drucker-Plugin (A4-Bogen, 62 mm Thermo, Zebra ZPL, CSV oder JSON).",
              "Select a goods receipt or individual ingredients above. Use browser print or a printer plugin (A4 sheet, 62 mm thermal, Zebra ZPL, CSV, or JSON)."
            )}
          </p>
        </Card>
      ) : isLoading ? (
        <div className="py-10 text-center text-sm text-stone-500">
          {tr("Erzeuge Etiketten-Daten…", "Generating label data…")}
        </div>
      ) : !labelDoc || labelDoc.items.length === 0 ? (
        <Card className="p-8 text-center text-sm text-stone-500">
          {tr("Keine Etiketten für diese Auswahl gefunden.", "No labels found for this selection.")}
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 print:grid-cols-2 print:gap-3">
          {labelDoc.items.map((item) => (
            <div
              key={item.label_id}
              className="break-inside-avoid rounded-xl border-2 border-stone-800 dark:border-stone-400 print:border-black bg-white text-stone-950 p-4 flex flex-col justify-between gap-3"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded bg-stone-900 text-white print:bg-black px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider">
                      {ingredientTypeBadge(item.ingredient_type)}
                    </span>
                    {item.storage_location && (
                      <span className="rounded border border-stone-400 px-1.5 py-0.5 text-[10px] font-semibold text-stone-800">
                        {item.storage_location}
                      </span>
                    )}
                  </div>
                  <h2 className="text-base font-bold leading-snug text-stone-950 break-words">
                    {item.title}
                  </h2>
                  {item.subtitle && (
                    <div className="text-xs text-stone-600">
                      {item.subtitle
                        .split(" · ")
                        .map((part) => translateStoredLabel(part, lang))
                        .join(" · ")}
                    </div>
                  )}
                </div>

                {item.qr_payload && (
                  <div className="shrink-0 rounded border border-stone-200 bg-white p-1.5">
                    <QRCodeSVG value={item.qr_payload} size={64} level="M" />
                  </div>
                )}
              </div>

              {item.attributes.length > 0 && (
                <div className="flex flex-wrap gap-1.5 border-y border-stone-200 py-2">
                  {item.attributes.map((attr) => (
                    <span
                      key={attr.key}
                      className="rounded bg-stone-100 print:bg-stone-100 px-2 py-0.5 text-[11px] text-stone-900"
                    >
                      <span className="font-semibold">
                        {lang === "en" ? attr.label_en : attr.label_de}:
                      </span>{" "}
                      {translateStoredLabel(attr.value, lang)}
                    </span>
                  ))}
                </div>
              )}

              <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] text-stone-800">
                <div>
                  <span className="font-semibold">{tr("Charge / Los:", "Lot:")}</span>{" "}
                  {item.lot_number || "–"}
                </div>
                <div>
                  <span className="font-semibold">{tr("MHD:", "Best before:")}</span>{" "}
                  {formatDate(item.best_before_date)}
                </div>
                <div>
                  <span className="font-semibold">{tr("Eingang:", "Received:")}</span>{" "}
                  {formatDate(item.received_date)}
                </div>
                <div>
                  <span className="font-semibold">{tr("Menge:", "Qty:")}</span>{" "}
                  {item.quantity !== null ? `${formatNum(item.quantity, 2)} ${item.unit}` : "–"}
                </div>
                <div className="col-span-2 truncate">
                  <span className="font-semibold">{tr("Lieferant / SKU:", "Supplier / SKU:")}</span>{" "}
                  {[item.supplier_name, item.supplier_sku].filter(Boolean).join(" · ") || "–"}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
