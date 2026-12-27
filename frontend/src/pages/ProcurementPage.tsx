import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  ExternalLink,
  PackageCheck,
  Plus,
  ShoppingCart,
  Tag,
  Trash2,
  Truck,
} from "lucide-react";
import {
  useBrews,
  useCreateGoodsReceipt,
  useDeleteGoodsReceipt,
  useGoodsReceipts,
  useHops,
  useMalts,
  useMiscIngredients,
  useRecipes,
  useShoppingList,
  useSuppliers,
  useYeasts,
} from "../api/hooks";
import type {
  GoodsReceiptItemInput,
  IngredientType,
  ReceiptConditionStatus,
  ShoppingListRequest,
  ShoppingListSupplierGroup,
} from "../api/types";
import { useAuth } from "../context/AuthContext";
import { useI18n } from "../context/I18nContext";
import { formatDate, formatNum, translateStoredLabel } from "../utils/brewing";
import { Button, Card, Field, Input, Select } from "../components/ui/primitives";

type PageTab = "shopping" | "receipts";

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function emptyReceiptItem(): GoodsReceiptItemInput {
  return {
    ingredient_type: "malt",
    ingredient_id: null,
    ingredient_name_snapshot: "",
    supplier_sku: "",
    ordered_amount: null,
    received_amount: 1,
    unit: "kg",
    unit_price_eur: null,
    lot_number: "",
    best_before_date: null,
    storage_location: "",
    harvest_year: null,
    measured_alpha_acid_pct: null,
    malt_form: "ungeschrotet",
    inspection_ok: true,
    inspection_notes: "",
  };
}

export function ProcurementPage() {
  const { lang, dict, tr } = useI18n();
  const { isReadOnly } = useAuth();
  const [searchParams] = useSearchParams();

  const initialTab: PageTab = searchParams.get("tab") === "receipts" ? "receipts" : "shopping";
  const initialRecipeId = Number(searchParams.get("recipeId") || 0);

  const [tab, setTab] = useState<PageTab>(initialTab);
  const [includeEmpty, setIncludeEmpty] = useState(initialRecipeId <= 0);
  const [includeLow, setIncludeLow] = useState(initialRecipeId <= 0);
  const [includeExpiring, setIncludeExpiring] = useState(false);
  const [onlyMissing, setOnlyMissing] = useState(true);
  const [selectedRecipeIds, setSelectedRecipeIds] = useState<number[]>(
    initialRecipeId > 0 ? [initialRecipeId] : []
  );
  const [selectedBrewIds, setSelectedBrewIds] = useState<number[]>([]);
  const [copiedGroupKey, setCopiedGroupKey] = useState<string | null>(null);

  // Goods receipt form state
  const [receiptSupplierId, setReceiptSupplierId] = useState<number | null>(null);
  const [receiptSupplierFallback, setReceiptSupplierFallback] = useState("");
  const [referenceNumber, setReferenceNumber] = useState("");
  const [receivedDate, setReceivedDate] = useState(todayIso());
  const [packagingOk, setPackagingOk] = useState(true);
  const [temperatureOk, setTemperatureOk] = useState(true);
  const [conditionStatus, setConditionStatus] = useState<ReceiptConditionStatus>("ok");
  const [receiptNotes, setReceiptNotes] = useState("");
  const [applyToInventory, setApplyToInventory] = useState(true);
  const [updateMasterData, setUpdateMasterData] = useState(true);
  const [receiptItems, setReceiptItems] = useState<GoodsReceiptItemInput[]>([emptyReceiptItem()]);
  const [lastCreatedReceiptId, setLastCreatedReceiptId] = useState<number | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    const rid = Number(searchParams.get("recipeId") || 0);
    if (rid > 0) {
      setSelectedRecipeIds((prev) => (prev.includes(rid) ? prev : [...prev, rid]));
      setTab("shopping");
    }
  }, [searchParams]);

  const { data: recipes = [] } = useRecipes();
  const { data: brews = [] } = useBrews();
  const { data: suppliers = [] } = useSuppliers();
  const { data: malts = [] } = useMalts();
  const { data: hops = [] } = useHops();
  const { data: yeasts = [] } = useYeasts();
  const { data: miscs = [] } = useMiscIngredients();
  const { data: receipts = [] } = useGoodsReceipts();

  const createReceipt = useCreateGoodsReceipt();
  const deleteReceipt = useDeleteGoodsReceipt();

  const plannedBrews = useMemo(
    () => brews.filter((b) => b.status === "geplant"),
    [brews]
  );

  const shoppingRequest: ShoppingListRequest = useMemo(
    () => ({
      include_empty: includeEmpty,
      include_low: includeLow,
      include_expiring_days: includeExpiring ? 30 : null,
      recipe_ids: selectedRecipeIds,
      brew_ids: selectedBrewIds,
      only_missing: onlyMissing,
    }),
    [includeEmpty, includeLow, includeExpiring, selectedRecipeIds, selectedBrewIds, onlyMissing]
  );

  const { data: shoppingList, isLoading: shoppingLoading } = useShoppingList(shoppingRequest, true);

  const toggleId = (list: number[], id: number, setter: (next: number[]) => void) => {
    setter(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  };

  const reasonLabel = (reason: string) => {
    switch (reason) {
      case "empty":
        return tr("Leer", "Empty");
      case "low":
        return tr("Niedrig", "Low");
      case "expired":
        return tr("MHD abgelaufen", "Expired");
      case "expiring_soon":
        return tr("MHD bald", "Expiring soon");
      case "recipe_need":
        return tr("Rezeptbedarf", "Recipe need");
      default:
        return reason;
    }
  };

  const reasonClass = (reason: string) => {
    if (reason === "empty" || reason === "expired") {
      return "bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-950/60 dark:text-rose-300 dark:border-rose-800";
    }
    if (reason === "low" || reason === "expiring_soon") {
      return "bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800";
    }
    return "bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-950/60 dark:text-sky-300 dark:border-sky-800";
  };

  const handleCopyGroup = async (group: ShoppingListSupplierGroup) => {
    const title = group.supplier_name || tr("Ohne Lieferant", "Unassigned Supplier");
    const lines = [
      `${title}:`,
      ...group.items.map((item) => {
        const parts = [`- ${formatNum(item.recommended_order_amount, 2)} ${item.unit} ${item.name}`];
        if (item.ingredient_type === "malt" && item.malt_form) {
          parts.push(`(${translateStoredLabel(item.malt_form, lang)})`);
        }
        if (item.supplier_sku) {
          parts.push(`[SKU: ${item.supplier_sku}]`);
        }
        return parts.join(" ");
      }),
    ];
    await navigator.clipboard.writeText(lines.join("\n"));
    const key = String(group.supplier_id ?? "none");
    setCopiedGroupKey(key);
    window.setTimeout(() => setCopiedGroupKey(null), 2000);
  };

  const startReceiptFromGroup = (group: ShoppingListSupplierGroup) => {
    setReceiptSupplierId(group.supplier_id);
    setReceiptSupplierFallback(group.supplier_name || "");
    setReferenceNumber("");
    setReceivedDate(todayIso());
    setPackagingOk(true);
    setTemperatureOk(true);
    setConditionStatus("ok");
    setReceiptNotes("");
    setApplyToInventory(true);
    setUpdateMasterData(true);
    setLastCreatedReceiptId(null);
    setFormError(null);
    setReceiptItems(
      group.items.map((item) => {
        const hopInv =
          item.ingredient_type === "hop" && item.ingredient_id
            ? hops.find((h) => h.id === item.ingredient_id)
            : undefined;
        return {
          ingredient_type: item.ingredient_type,
          ingredient_id: item.ingredient_id,
          ingredient_name_snapshot: item.name,
          supplier_sku: item.supplier_sku,
          ordered_amount: item.recommended_order_amount,
          received_amount: item.recommended_order_amount,
          unit: item.unit,
          unit_price_eur: item.unit_price_eur > 0 ? item.unit_price_eur : null,
          lot_number: "",
          best_before_date: null,
          storage_location: item.storage_location || "",
          harvest_year: hopInv?.harvest_year ?? null,
          measured_alpha_acid_pct: hopInv?.alpha_acid_pct ?? null,
          malt_form: item.malt_form || (item.ingredient_type === "malt" ? "ungeschrotet" : ""),
          inspection_ok: true,
          inspection_notes: "",
        };
      })
    );
    setTab("receipts");
  };

  const updateItemRow = (index: number, patch: Partial<GoodsReceiptItemInput>) => {
    setReceiptItems((prev) => prev.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  };

  const handleSelectInventoryItem = (index: number, itype: IngredientType, id: number | null) => {
    if (!id) {
      updateItemRow(index, { ingredient_id: null });
      return;
    }
    if (itype === "malt") {
      const m = malts.find((x) => x.id === id);
      if (m) {
        updateItemRow(index, {
          ingredient_id: m.id,
          ingredient_name_snapshot: m.name,
          supplier_sku: m.supplier_sku,
          unit: "kg",
          unit_price_eur: m.price_per_kg,
          storage_location: m.storage_location,
          malt_form: m.malt_form || "ungeschrotet",
        });
      }
    } else if (itype === "hop") {
      const h = hops.find((x) => x.id === id);
      if (h) {
        updateItemRow(index, {
          ingredient_id: h.id,
          ingredient_name_snapshot: h.name,
          supplier_sku: h.supplier_sku,
          unit: "g",
          unit_price_eur: h.price_per_100g,
          storage_location: h.storage_location,
          harvest_year: h.harvest_year,
          measured_alpha_acid_pct: h.alpha_acid_pct,
        });
      }
    } else if (itype === "yeast") {
      const y = yeasts.find((x) => x.id === id);
      if (y) {
        updateItemRow(index, {
          ingredient_id: y.id,
          ingredient_name_snapshot: y.name,
          supplier_sku: y.supplier_sku,
          unit: "Pkg",
          unit_price_eur: y.price_per_unit,
          storage_location: y.storage_location,
        });
      }
    } else {
      const mi = miscs.find((x) => x.id === id);
      if (mi) {
        updateItemRow(index, {
          ingredient_id: mi.id,
          ingredient_name_snapshot: mi.name,
          supplier_sku: mi.supplier_sku,
          unit: mi.unit,
          unit_price_eur: mi.price_per_unit,
          storage_location: mi.storage_location,
        });
      }
    }
  };

  const handleSubmitReceipt = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const validItems = receiptItems.filter((i) => i.ingredient_name_snapshot.trim().length > 0);
    if (validItems.length === 0) {
      setFormError(tr("Bitte mindestens eine Position erfassen.", "Please enter at least one item."));
      return;
    }
    try {
      const created = await createReceipt.mutateAsync({
        supplier_id: receiptSupplierId,
        supplier_name_snapshot: receiptSupplierFallback,
        reference_number: referenceNumber,
        received_date: receivedDate || null,
        packaging_ok: packagingOk,
        temperature_ok: temperatureOk,
        condition_status: conditionStatus,
        notes: receiptNotes,
        apply_to_inventory: applyToInventory,
        update_master_data: updateMasterData,
        items: validItems.map((row) => ({
          ...row,
          best_before_date: row.best_before_date || null,
        })),
      });
      setLastCreatedReceiptId(created.id);
      setReferenceNumber("");
      setReceiptNotes("");
      setReceiptItems([emptyReceiptItem()]);
    } catch (err) {
      setFormError(
        err instanceof Error
          ? err.message
          : tr("Wareneingang konnte nicht gespeichert werden.", "Could not save goods receipt.")
      );
    }
  };

  const conditionBadge = (status: string) => {
    if (status === "reklamation") {
      return "bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-950/60 dark:text-rose-300 dark:border-rose-800";
    }
    if (status === "hinweis") {
      return "bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800";
    }
    return "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800";
  };

  return (
    <div className="space-y-5">
      {/* Page Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-bold tracking-tight text-stone-900 dark:text-stone-100">
            {dict.nav.procurement}
          </h1>
          <p className="text-sm text-stone-500 dark:text-stone-400 mt-1">
            {tr(
              "Fehlbestände aus Lager und Rezepten bündeln, im Shop bestellen, Wareneingang prüfen und Rohstoffe auszeichnen.",
              "Aggregate shortages from inventory and recipes, order from shops, inspect deliveries, and label ingredients."
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/lieferanten"
            className="inline-flex items-center gap-1.5 rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 px-3 py-2 text-xs font-medium text-stone-700 dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-700"
          >
            <Truck className="h-3.5 w-3.5" /> {dict.nav.suppliers} ({suppliers.length})
          </Link>
          <Link
            to="/rohstoffe/etiketten"
            className="inline-flex items-center gap-1.5 rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 px-3 py-2 text-xs font-medium text-stone-700 dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-700"
          >
            <Tag className="h-3.5 w-3.5" /> {tr("Auszeichnung", "Labels")}
          </Link>
        </div>
      </div>

      {/* Mode Tabs */}
      <div className="inline-flex flex-wrap gap-1 rounded-xl border border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900 p-1">
        <button
          type="button"
          onClick={() => setTab("shopping")}
          className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold transition-colors cursor-pointer ${
            tab === "shopping"
              ? "bg-[var(--bk-primary)] text-[var(--bk-primary-fg)] shadow-xs"
              : "text-stone-600 dark:text-stone-400 hover:bg-stone-100 dark:hover:bg-stone-800"
          }`}
        >
          <ShoppingCart className="h-3.5 w-3.5" />
          {tr("Einkaufsliste", "Shopping List")}
          {shoppingList && <span className="opacity-80">({shoppingList.total_items})</span>}
        </button>
        <button
          type="button"
          onClick={() => setTab("receipts")}
          className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold transition-colors cursor-pointer ${
            tab === "receipts"
              ? "bg-[var(--bk-primary)] text-[var(--bk-primary-fg)] shadow-xs"
              : "text-stone-600 dark:text-stone-400 hover:bg-stone-100 dark:hover:bg-stone-800"
          }`}
        >
          <ClipboardCheck className="h-3.5 w-3.5" />
          {tr("Wareneingangskontrolle", "Goods Receipt Inspection")}
          <span className="opacity-80">({receipts.length})</span>
        </button>
      </div>

      {tab === "shopping" && (
        <div className="space-y-5">
          {/* Shopping List Filter Card */}
          <Card className="p-4 sm:p-5 space-y-4">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="space-y-2.5">
                <div className="text-xs font-bold uppercase tracking-wider text-stone-500 dark:text-stone-400">
                  {tr("Lager-Kriterien", "Inventory Criteria")}
                </div>
                <div className="flex flex-wrap gap-3 text-sm text-stone-700 dark:text-stone-300">
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeEmpty}
                      onChange={(e) => setIncludeEmpty(e.target.checked)}
                    />
                    {tr("Leere Bestände (= 0)", "Empty stock (= 0)")}
                  </label>
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeLow}
                      onChange={(e) => setIncludeLow(e.target.checked)}
                    />
                    {tr("Niedrige Bestände", "Low stock")}
                  </label>
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeExpiring}
                      onChange={(e) => setIncludeExpiring(e.target.checked)}
                    />
                    {tr("MHD bald / abgelaufen (30 Tage)", "Expiring / expired (30 days)")}
                  </label>
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={onlyMissing}
                      onChange={(e) => setOnlyMissing(e.target.checked)}
                    />
                    {tr("Nur fehlende Rezeptmengen", "Only missing recipe amounts")}
                  </label>
                </div>
              </div>

              <div className="space-y-2.5">
                <div className="text-xs font-bold uppercase tracking-wider text-stone-500 dark:text-stone-400">
                  {tr("Bedarf aus Rezepten & geplanten Suden", "Needs from Recipes & Planned Brews")}
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <Select
                    value=""
                    onChange={(e) => {
                      const id = Number(e.target.value);
                      if (id) toggleId(selectedRecipeIds, id, setSelectedRecipeIds);
                    }}
                  >
                    <option value="">{tr("Rezept hinzufügen…", "Add recipe…")}</option>
                    {recipes.map((r) => (
                      <option key={r.id} value={r.id}>
                        {selectedRecipeIds.includes(r.id) ? "✓ " : ""}
                        {r.name} ({formatNum(r.target_volume_l, 0)} L)
                      </option>
                    ))}
                  </Select>
                  <Select
                    value=""
                    onChange={(e) => {
                      const id = Number(e.target.value);
                      if (id) toggleId(selectedBrewIds, id, setSelectedBrewIds);
                    }}
                  >
                    <option value="">{tr("Geplanten Sud hinzufügen…", "Add planned brew…")}</option>
                    {plannedBrews.map((b) => (
                      <option key={b.id} value={b.id}>
                        {selectedBrewIds.includes(b.id) ? "✓ " : ""}#{b.brew_number} {b.name}
                      </option>
                    ))}
                  </Select>
                </div>

                {(selectedRecipeIds.length > 0 || selectedBrewIds.length > 0) && (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {selectedRecipeIds.map((id) => {
                      const r = recipes.find((x) => x.id === id);
                      return (
                        <span
                          key={`rec-${id}`}
                          className="inline-flex items-center gap-1 rounded-full bg-amber-100 dark:bg-amber-950/70 px-2.5 py-0.5 text-xs font-medium text-amber-900 dark:text-amber-200"
                        >
                          {r?.name ?? `Rezept #${id}`}
                          <button
                            type="button"
                            className="hover:text-rose-600 cursor-pointer"
                            onClick={() => toggleId(selectedRecipeIds, id, setSelectedRecipeIds)}
                          >
                            ×
                          </button>
                        </span>
                      );
                    })}
                    {selectedBrewIds.map((id) => {
                      const b = brews.find((x) => x.id === id);
                      return (
                        <span
                          key={`brew-${id}`}
                          className="inline-flex items-center gap-1 rounded-full bg-sky-100 dark:bg-sky-950/70 px-2.5 py-0.5 text-xs font-medium text-sky-900 dark:text-sky-200"
                        >
                          {b ? `#${b.brew_number} ${b.name}` : `Sud #${id}`}
                          <button
                            type="button"
                            className="hover:text-rose-600 cursor-pointer"
                            onClick={() => toggleId(selectedBrewIds, id, setSelectedBrewIds)}
                          >
                            ×
                          </button>
                        </span>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>

            {shoppingList && (
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-stone-100 dark:border-stone-800 pt-3 text-xs text-stone-600 dark:text-stone-300">
                <div className="flex flex-wrap items-center gap-4">
                  <span>
                    <strong className="text-stone-900 dark:text-stone-100">
                      {shoppingList.total_items}
                    </strong>{" "}
                    {tr("Positionen", "items")}
                  </span>
                  <span>
                    {tr("Geschätzte Kosten:", "Estimated cost:")}{" "}
                    <strong className="text-stone-900 dark:text-stone-100 tabular-nums">
                      {formatNum(shoppingList.estimated_total_eur, 2)} €
                    </strong>
                  </span>
                  {shoppingList.default_supplier_name && (
                    <span>
                      {tr("Standard-Shop:", "Default shop:")}{" "}
                      <strong>{shoppingList.default_supplier_name}</strong>
                    </span>
                  )}
                </div>
              </div>
            )}
          </Card>

          {/* Supplier Groups */}
          {shoppingLoading ? (
            <div className="py-10 text-center text-sm text-stone-500">
              {tr("Berechne Einkaufsliste…", "Calculating shopping list…")}
            </div>
          ) : !shoppingList || shoppingList.groups.length === 0 ? (
            <Card className="p-10 text-center space-y-2">
              <CheckCircle2 className="h-8 w-8 text-emerald-500 mx-auto" />
              <div className="text-sm font-medium text-stone-700 dark:text-stone-200">
                {tr("Keine offenen Einkaufspositionen", "No open shopping items")}
              </div>
              <p className="text-xs text-stone-400">
                {tr(
                  "Alle geprüften Bestände reichen aus oder es sind noch keine Filter/Rezepte gewählt.",
                  "All checked stock levels are sufficient or no filters or recipes are selected."
                )}
              </p>
            </Card>
          ) : (
            <div className="space-y-4">
              {shoppingList.groups.map((group) => {
                const groupKey = String(group.supplier_id ?? "none");
                return (
                  <Card key={groupKey} className="overflow-hidden">
                    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-stone-100 dark:border-stone-800 bg-stone-50 dark:bg-stone-800/60 px-4 sm:px-5 py-3">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <h2 className="text-base font-bold text-stone-900 dark:text-stone-100">
                            {group.supplier_name || tr("Ohne Lieferant", "No Supplier")}
                          </h2>
                          {group.is_default_fallback && (
                            <span className="rounded-full bg-amber-100 dark:bg-amber-950 px-2 py-0.5 text-[10px] font-semibold text-amber-800 dark:text-amber-300">
                              {tr("Standard-Shop", "Default Shop")}
                            </span>
                          )}
                          <span className="text-xs text-stone-500 dark:text-stone-400 tabular-nums">
                            {group.items.length} {tr("Pos.", "items")} · ~
                            {formatNum(group.estimated_total_eur, 2)} €
                          </span>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Button size="sm" variant="secondary" onClick={() => handleCopyGroup(group)}>
                          {copiedGroupKey === groupKey ? (
                            <Check className="h-3.5 w-3.5" />
                          ) : (
                            <Copy className="h-3.5 w-3.5" />
                          )}
                          {copiedGroupKey === groupKey
                            ? dict.common.copied
                            : tr("Liste kopieren", "Copy List")}
                        </Button>
                        {!isReadOnly && (
                          <Button size="sm" onClick={() => startReceiptFromGroup(group)}>
                            <PackageCheck className="h-3.5 w-3.5" />
                            {tr("Wareneingang starten", "Start Goods Receipt")}
                          </Button>
                        )}
                      </div>
                    </div>

                    {/* Desktop Table */}
                    <div className="hidden md:block overflow-x-auto">
                      <table className="w-full text-sm">
                        <thead>
                          <tr className="border-b border-stone-100 dark:border-stone-800 text-left text-xs font-semibold text-stone-500 dark:text-stone-400">
                            <th className="px-5 py-2.5">{tr("Rohstoff & Grund", "Ingredient & Reason")}</th>
                            <th className="px-4 py-2.5 text-right">{tr("Bedarf", "Needed")}</th>
                            <th className="px-4 py-2.5 text-right">{tr("Bestand", "Stock")}</th>
                            <th className="px-4 py-2.5 text-right">{tr("Bestellvorschlag", "Order Qty")}</th>
                            <th className="px-4 py-2.5 text-right">{tr("ca. Kosten", "Est. Cost")}</th>
                            <th className="px-4 py-2.5 text-right">{tr("Shop", "Shop")}</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-stone-100 dark:divide-stone-800">
                          {group.items.map((item, idx) => (
                            <tr
                              key={`${item.ingredient_type}-${item.ingredient_id ?? item.name}-${idx}`}
                              className="hover:bg-stone-50/60 dark:hover:bg-stone-800/40"
                            >
                              <td className="px-5 py-3">
                                <div className="font-medium text-stone-900 dark:text-stone-100">
                                  {item.name}
                                  {item.ingredient_type === "malt" && item.malt_form && (
                                    <span className="ml-1.5 text-xs font-normal text-stone-500">
                                      ({translateStoredLabel(item.malt_form, lang)})
                                    </span>
                                  )}
                                </div>
                                <div className="flex flex-wrap items-center gap-1.5 mt-1">
                                  {item.reasons.map((r) => (
                                    <span
                                      key={r}
                                      className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${reasonClass(r)}`}
                                    >
                                      {reasonLabel(r)}
                                    </span>
                                  ))}
                                  {item.supplier_sku && (
                                    <span className="text-[11px] text-stone-400">
                                      SKU: {item.supplier_sku}
                                    </span>
                                  )}
                                  {item.source_names.length > 0 && (
                                    <span className="text-[11px] text-stone-400">
                                      {item.source_names.join(", ")}
                                    </span>
                                  )}
                                </div>
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-stone-600 dark:text-stone-300">
                                {item.required_amount > 0
                                  ? `${formatNum(item.required_amount, 2)} ${item.unit}`
                                  : "–"}
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-stone-600 dark:text-stone-300">
                                {formatNum(item.stock_amount, 2)} {item.unit}
                              </td>
                              <td className="px-4 py-3 text-right font-semibold tabular-nums text-stone-900 dark:text-stone-100">
                                {formatNum(item.recommended_order_amount, 2)} {item.unit}
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-stone-700 dark:text-stone-300">
                                {formatNum(item.estimated_cost_eur, 2)} €
                              </td>
                              <td className="px-4 py-3 text-right">
                                {item.shop_url ? (
                                  <a
                                    href={item.shop_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1 rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 px-2.5 py-1 text-xs font-medium text-amber-700 dark:text-amber-400 hover:bg-stone-50 dark:hover:bg-stone-700"
                                  >
                                    {tr("Im Shop öffnen", "Open in Shop")}
                                    <ExternalLink className="h-3 w-3" />
                                  </a>
                                ) : (
                                  <span className="text-xs text-stone-400">–</span>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>

                    {/* Mobile Cards */}
                    <div className="md:hidden divide-y divide-stone-100 dark:divide-stone-800">
                      {group.items.map((item, idx) => (
                        <div
                          key={`m-${item.ingredient_type}-${item.ingredient_id ?? item.name}-${idx}`}
                          className="p-4 space-y-2"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <div className="font-semibold text-sm text-stone-900 dark:text-stone-100">
                                {item.name}
                              </div>
                              <div className="flex flex-wrap gap-1 mt-1">
                                {item.reasons.map((r) => (
                                  <span
                                    key={r}
                                    className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${reasonClass(r)}`}
                                  >
                                    {reasonLabel(r)}
                                  </span>
                                ))}
                              </div>
                            </div>
                            <div className="text-right shrink-0">
                              <div className="text-sm font-bold tabular-nums text-stone-900 dark:text-stone-100">
                                {formatNum(item.recommended_order_amount, 2)} {item.unit}
                              </div>
                              <div className="text-xs text-stone-500 tabular-nums">
                                ~{formatNum(item.estimated_cost_eur, 2)} €
                              </div>
                            </div>
                          </div>
                          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-stone-500 dark:text-stone-400">
                            <span>
                              {tr("Bestand:", "Stock:")} {formatNum(item.stock_amount, 2)} {item.unit}
                              {item.required_amount > 0 &&
                                ` · ${tr("Bedarf:", "Need:")} ${formatNum(item.required_amount, 2)} ${item.unit}`}
                            </span>
                            {item.shop_url && (
                              <a
                                href={item.shop_url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 font-medium text-amber-700 dark:text-amber-400"
                              >
                                {tr("Im Shop öffnen", "Open in Shop")}
                                <ExternalLink className="h-3 w-3" />
                              </a>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </Card>
                );
              })}
            </div>
          )}
        </div>
      )}

      {tab === "receipts" && (
        <div className="space-y-5">
          {lastCreatedReceiptId && (
            <Card className="p-4 border-emerald-200 dark:border-emerald-800 bg-emerald-50/70 dark:bg-emerald-950/30 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2 text-sm font-medium text-emerald-900 dark:text-emerald-200">
                <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" />
                {tr(
                  "Wareneingang wurde gespeichert und ins Rohstofflager eingebucht.",
                  "Goods receipt saved and applied to ingredient inventory."
                )}
              </div>
              <Link
                to={`/rohstoffe/etiketten?receiptId=${lastCreatedReceiptId}`}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--bk-primary)] px-3 py-1.5 text-xs font-semibold text-[var(--bk-primary-fg)]"
              >
                <Tag className="h-3.5 w-3.5" />
                {tr("Etiketten für diese Lieferung öffnen", "Open labels for this delivery")}
              </Link>
            </Card>
          )}

          {!isReadOnly && (
            <Card className="p-4 sm:p-5">
              <form onSubmit={handleSubmitReceipt} className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-base font-bold text-stone-900 dark:text-stone-100">
                    {tr("Neuen Wareneingang prüfen & buchen", "Inspect & Book New Goods Receipt")}
                  </h2>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    onClick={() => setReceiptItems((prev) => [...prev, emptyReceiptItem()])}
                  >
                    <Plus className="h-3.5 w-3.5" /> {tr("Position hinzufügen", "Add Item")}
                  </Button>
                </div>

                {formError && (
                  <div className="rounded-lg border border-rose-200 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/40 px-3 py-2 text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 shrink-0" />
                    {formError}
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  <Field label={tr("Lieferant", "Supplier")}>
                    <Select
                      value={receiptSupplierId ? String(receiptSupplierId) : ""}
                      onChange={(e) => {
                        const id = e.target.value ? Number(e.target.value) : null;
                        setReceiptSupplierId(id);
                        const found = suppliers.find((s) => s.id === id);
                        setReceiptSupplierFallback(found?.name ?? "");
                      }}
                    >
                      <option value="">{tr("Freie Eingabe / kein Lieferant", "Custom / no supplier")}</option>
                      {suppliers.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label={tr("Bestell- / Lieferschein-Nr.", "Order / Delivery Ref.")}>
                    <Input
                      placeholder={tr("z. B. BP-2026-1042", "e.g. BP-2026-1042")}
                      value={referenceNumber}
                      onChange={(e) => setReferenceNumber(e.target.value)}
                    />
                  </Field>
                  <Field label={tr("Eingangsdatum", "Received Date")}>
                    <Input
                      type="date"
                      value={receivedDate}
                      onChange={(e) => setReceivedDate(e.target.value)}
                    />
                  </Field>
                  <Field label={tr("Gesamtzustand", "Overall Condition")}>
                    <Select
                      value={conditionStatus}
                      onChange={(e) => setConditionStatus(e.target.value as ReceiptConditionStatus)}
                    >
                      <option value="ok">{tr("In Ordnung", "OK")}</option>
                      <option value="hinweis">{tr("Hinweis / leichte Abweichung", "Note / minor deviation")}</option>
                      <option value="reklamation">{tr("Reklamation / Mangel", "Issue / Claim")}</option>
                    </Select>
                  </Field>
                </div>

                <div className="flex flex-wrap gap-4 text-sm text-stone-700 dark:text-stone-300">
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={packagingOk}
                      onChange={(e) => setPackagingOk(e.target.checked)}
                    />
                    {tr("Verpackung / Vakuum unbeschädigt", "Packaging / vacuum intact")}
                  </label>
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={temperatureOk}
                      onChange={(e) => setTemperatureOk(e.target.checked)}
                    />
                    {tr("Temperatur / Kühlkette in Ordnung", "Temperature / cold chain OK")}
                  </label>
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={applyToInventory}
                      onChange={(e) => setApplyToInventory(e.target.checked)}
                    />
                    {tr("Gelieferte Mengen auf Bestand buchen", "Add received quantities to stock")}
                  </label>
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={updateMasterData}
                      onChange={(e) => setUpdateMasterData(e.target.checked)}
                    />
                    {tr("Charge, MHD, Lagerort, Preis & Alpha übernehmen", "Update lot, MHD, storage, price & alpha")}
                  </label>
                </div>

                {/* Line Items */}
                <div className="space-y-3">
                  {receiptItems.map((row, idx) => {
                    const invOptions =
                      row.ingredient_type === "malt"
                        ? malts
                        : row.ingredient_type === "hop"
                          ? hops
                          : row.ingredient_type === "yeast"
                            ? yeasts
                            : miscs;
                    return (
                      <div
                        key={idx}
                        className="rounded-xl border border-stone-200 dark:border-stone-800 bg-stone-50/50 dark:bg-stone-900/50 p-3.5 space-y-3"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-bold text-stone-500 dark:text-stone-400">
                            {tr(`Position ${idx + 1}`, `Item ${idx + 1}`)}
                          </span>
                          {receiptItems.length > 1 && (
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              onClick={() =>
                                setReceiptItems((prev) => prev.filter((_, i) => i !== idx))
                              }
                            >
                              <Trash2 className="h-3.5 w-3.5 text-rose-600" />
                            </Button>
                          )}
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                          <Field label={tr("Typ", "Type")}>
                            <Select
                              value={row.ingredient_type}
                              onChange={(e) => {
                                const nextType = e.target.value as IngredientType;
                                updateItemRow(idx, {
                                  ingredient_type: nextType,
                                  ingredient_id: null,
                                  unit:
                                    nextType === "malt"
                                      ? "kg"
                                      : nextType === "hop"
                                        ? "g"
                                        : nextType === "yeast"
                                          ? "Pkg"
                                          : "g",
                                  malt_form: nextType === "malt" ? "ungeschrotet" : "",
                                });
                              }}
                            >
                              <option value="malt">{tr("Malz", "Malt")}</option>
                              <option value="hop">{tr("Hopfen", "Hop")}</option>
                              <option value="yeast">{tr("Hefe", "Yeast")}</option>
                              <option value="misc">{tr("Weitere Zutat", "Other Ingredient")}</option>
                            </Select>
                          </Field>

                          <Field label={tr("Rohstoff aus Lager", "Inventory Ingredient")}>
                            <Select
                              value={row.ingredient_id ? String(row.ingredient_id) : ""}
                              onChange={(e) =>
                                handleSelectInventoryItem(
                                  idx,
                                  row.ingredient_type,
                                  e.target.value ? Number(e.target.value) : null
                                )
                              }
                            >
                              <option value="">{tr("Manuelle Position…", "Manual item…")}</option>
                              {invOptions.map((opt) => (
                                <option key={opt.id} value={opt.id}>
                                  {opt.name}
                                </option>
                              ))}
                            </Select>
                          </Field>

                          <Field label={tr("Bezeichnung *", "Item Name *")}>
                            <Input
                              required
                              value={row.ingredient_name_snapshot}
                              onChange={(e) =>
                                updateItemRow(idx, { ingredient_name_snapshot: e.target.value })
                              }
                            />
                          </Field>

                          <Field label={tr("Lieferanten-SKU", "Supplier SKU")}>
                            <Input
                              value={row.supplier_sku}
                              onChange={(e) => updateItemRow(idx, { supplier_sku: e.target.value })}
                            />
                          </Field>
                        </div>

                        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3">
                          <Field label={tr("Bestellt", "Ordered")}>
                            <Input
                              type="number"
                              step="0.01"
                              value={row.ordered_amount ?? ""}
                              onChange={(e) =>
                                updateItemRow(idx, {
                                  ordered_amount: e.target.value ? Number(e.target.value) : null,
                                })
                              }
                            />
                          </Field>
                          <Field label={tr("Geliefert *", "Received *")}>
                            <Input
                              type="number"
                              step="0.01"
                              required
                              value={row.received_amount}
                              onChange={(e) =>
                                updateItemRow(idx, { received_amount: Number(e.target.value) })
                              }
                            />
                          </Field>
                          <Field label={tr("Einheit", "Unit")}>
                            <Input
                              value={row.unit}
                              onChange={(e) => updateItemRow(idx, { unit: e.target.value })}
                            />
                          </Field>
                          <Field
                            label={
                              row.ingredient_type === "hop"
                                ? tr("Preis (€/100 g)", "Price (€/100 g)")
                                : row.ingredient_type === "malt"
                                  ? tr("Preis (€/kg)", "Price (€/kg)")
                                  : tr("Preis / Einh. (€)", "Price / Unit (€)")
                            }
                          >
                            <Input
                              type="number"
                              step="0.01"
                              value={row.unit_price_eur ?? ""}
                              onChange={(e) =>
                                updateItemRow(idx, {
                                  unit_price_eur: e.target.value ? Number(e.target.value) : null,
                                })
                              }
                            />
                          </Field>
                          <Field label={tr("Charge / Los", "Lot Number")}>
                            <Input
                              value={row.lot_number}
                              onChange={(e) => updateItemRow(idx, { lot_number: e.target.value })}
                            />
                          </Field>
                          <Field label={tr("MHD", "Best Before")}>
                            <Input
                              type="date"
                              value={row.best_before_date ?? ""}
                              onChange={(e) =>
                                updateItemRow(idx, { best_before_date: e.target.value || null })
                              }
                            />
                          </Field>
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                          <Field label={tr("Lagerort", "Storage Location")}>
                            <Input
                              placeholder={tr("z. B. Malztonne 2 / Gefrierfach", "e.g. Grain bin 2 / Freezer")}
                              value={row.storage_location}
                              onChange={(e) =>
                                updateItemRow(idx, { storage_location: e.target.value })
                              }
                            />
                          </Field>

                          {row.ingredient_type === "hop" && (
                            <>
                              <Field label={tr("Alphasäure Ist (%)", "Actual Alpha Acid (%)")}>
                                <Input
                                  type="number"
                                  step="0.1"
                                  value={row.measured_alpha_acid_pct ?? ""}
                                  onChange={(e) =>
                                    updateItemRow(idx, {
                                      measured_alpha_acid_pct: e.target.value
                                        ? Number(e.target.value)
                                        : null,
                                    })
                                  }
                                />
                              </Field>
                              <Field label={tr("Erntejahr", "Harvest Year")}>
                                <Input
                                  type="number"
                                  value={row.harvest_year ?? ""}
                                  onChange={(e) =>
                                    updateItemRow(idx, {
                                      harvest_year: e.target.value ? Number(e.target.value) : null,
                                    })
                                  }
                                />
                              </Field>
                            </>
                          )}

                          {row.ingredient_type === "malt" && (
                            <Field label={tr("Schrotung", "Milling")}>
                              <Select
                                value={row.malt_form || "ungeschrotet"}
                                onChange={(e) => updateItemRow(idx, { malt_form: e.target.value })}
                              >
                                <option value="ungeschrotet">{tr("Ungeschrotet", "Uncrushed")}</option>
                                <option value="geschrotet">{tr("Geschrotet", "Crushed")}</option>
                              </Select>
                            </Field>
                          )}

                          <Field label={tr("Prüfnotiz", "Inspection Notes")}>
                            <Input
                              placeholder={tr("Sicht-/Geruchsprüfung, Abweichung…", "Visual/aroma check, deviation…")}
                              value={row.inspection_notes}
                              onChange={(e) =>
                                updateItemRow(idx, { inspection_notes: e.target.value })
                              }
                            />
                          </Field>
                        </div>

                        <label className="inline-flex items-center gap-2 text-xs text-stone-600 dark:text-stone-300 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={row.inspection_ok}
                            onChange={(e) =>
                              updateItemRow(idx, { inspection_ok: e.target.checked })
                            }
                          />
                          {tr("Wareneingangsprüfung dieser Position bestanden", "Inspection passed for this item")}
                        </label>
                      </div>
                    );
                  })}
                </div>

                <Field label={tr("Allgemeine Liefernotiz", "Delivery Notes")}>
                  <Input
                    value={receiptNotes}
                    onChange={(e) => setReceiptNotes(e.target.value)}
                    placeholder={tr("Optional: Reklamationsnummer, Spedition, Hinweise", "Optional: claim reference, carrier, notes")}
                  />
                </Field>

                <div className="flex justify-end">
                  <Button type="submit" disabled={createReceipt.isPending}>
                    <PackageCheck className="h-4 w-4" />
                    {tr("Wareneingang buchen", "Book Goods Receipt")}
                  </Button>
                </div>
              </form>
            </Card>
          )}

          {/* Receipts History */}
          <Card className="overflow-hidden">
            <div className="border-b border-stone-100 dark:border-stone-800 bg-stone-50 dark:bg-stone-800/60 px-5 py-3">
              <h2 className="text-sm font-bold text-stone-900 dark:text-stone-100">
                {tr("Bisherige Wareneingänge", "Goods Receipt History")} ({receipts.length})
              </h2>
            </div>

            {receipts.length === 0 ? (
              <div className="p-8 text-center text-xs text-stone-400">
                {tr("Noch keine Wareneingänge erfasst.", "No goods receipts recorded yet.")}
              </div>
            ) : (
              <div className="divide-y divide-stone-100 dark:divide-stone-800">
                {receipts.map((rec) => (
                  <div key={rec.id} className="p-4 sm:px-5 space-y-2.5">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold text-sm text-stone-900 dark:text-stone-100">
                            {rec.supplier_name_snapshot || tr("Lieferung", "Delivery")}
                          </span>
                          {rec.reference_number && (
                            <span className="rounded bg-stone-100 dark:bg-stone-800 px-2 py-0.5 text-xs font-mono text-stone-600 dark:text-stone-300">
                              {rec.reference_number}
                            </span>
                          )}
                          <span
                            className={`rounded border px-2 py-0.5 text-[10px] font-semibold ${conditionBadge(rec.condition_status)}`}
                          >
                            {translateStoredLabel(rec.condition_status, lang)}
                          </span>
                        </div>
                        <div className="text-xs text-stone-500 dark:text-stone-400 flex flex-wrap gap-x-3 gap-y-1">
                          <span>{formatDate(rec.received_date)}</span>
                          <span>
                            {tr("Verpackung:", "Packaging:")}{" "}
                            {rec.packaging_ok ? dict.common.yes : dict.common.no}
                          </span>
                          <span>
                            {tr("Temperatur:", "Temperature:")}{" "}
                            {rec.temperature_ok ? dict.common.yes : dict.common.no}
                          </span>
                          <span>
                            {rec.items.length} {tr("Positionen", "items")}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center gap-2 shrink-0">
                        <Link
                          to={`/rohstoffe/etiketten?receiptId=${rec.id}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 px-2.5 py-1.5 text-xs font-medium text-stone-700 dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-700"
                        >
                          <Tag className="h-3.5 w-3.5" /> {tr("Etiketten", "Labels")}
                        </Link>
                        {!isReadOnly && (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              if (
                                window.confirm(
                                  tr(
                                    "Wareneingangs-Protokoll löschen? (Lagerbestände bleiben unverändert.)",
                                    "Delete goods receipt log? (Current inventory levels remain unchanged.)"
                                  )
                                )
                              ) {
                                deleteReceipt.mutate(rec.id);
                              }
                            }}
                          >
                            <Trash2 className="h-3.5 w-3.5 text-rose-600" />
                          </Button>
                        )}
                      </div>
                    </div>

                    <div className="flex flex-wrap gap-1.5">
                      {rec.items.map((it) => (
                        <span
                          key={it.id}
                          className="inline-flex items-center gap-1 rounded-lg bg-stone-50 dark:bg-stone-800/70 border border-stone-200 dark:border-stone-700 px-2.5 py-1 text-xs text-stone-700 dark:text-stone-200"
                        >
                          <span className="font-semibold tabular-nums">
                            {formatNum(it.received_amount, 2)} {it.unit}
                          </span>
                          <span>{it.ingredient_name_snapshot}</span>
                          {it.lot_number && (
                            <span className="text-stone-400">· {it.lot_number}</span>
                          )}
                          {it.best_before_date && (
                            <span className="text-stone-400">
                              · {tr("MHD", "MHD")} {formatDate(it.best_before_date)}
                            </span>
                          )}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
