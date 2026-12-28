import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Beer,
  Check,
  ChevronDown,
  ChevronUp,
  Download,
  Loader2,
  Lock,
  MoreVertical,
  ShieldCheck,
  ShoppingCart,
  Sparkles,
  Unlock,
} from "lucide-react";
import { ApiError } from "../api/client";
import {
  exportRecipeFile,
  type RecipeExportFormat,
  useCreateBrewFromRecipe,
  useEquipment,
  useRecipe,
  useUpdateRecipe,
} from "../api/hooks";
import type { RecipeDetail } from "../api/types";
import { useAuth } from "../context/AuthContext";
import { useI18n } from "../context/I18nContext";
import { formatDate, formatNum, reviewBadgeStyle, statusBadgeStyle } from "../utils/brewing";
import {
  BeerColorBadge,
  Button,
  Card,
  CardHeader,
  Field,
  Input,
  Modal,
  Select,
} from "../components/ui/primitives";
import { RecipeEditorTab } from "../components/workspace/RecipeEditorTab";
import { DetailsAndCostsTab } from "../components/workspace/DetailsAndCostsTab";
import { MashPlanTab } from "../components/workspace/MashPlanTab";
import { WaterTab } from "../components/workspace/WaterTab";
import { ReviewPanel } from "../components/workspace/ReviewPanel";

type TabKey = "rezept" | "details" | "maischplan" | "wasser" | "review" | "sude";

function serializeRecipePayload(d: RecipeDetail) {
  return {
    name: d.name,
    style: d.style,
    version: d.version,
    label_image_url: d.label_image_url,
    description: d.description,
    notes: d.notes,
    equipment_id: d.equipment_id,
    water_profile_id: d.water_profile_id,
    secondary_water_profile_id: d.secondary_water_profile_id,
    water_blend_ratio_pct: d.water_blend_ratio_pct,
    water_description: d.water_description,
    target_volume_l: d.target_volume_l,
    og_mode: d.og_mode,
    target_og_plato: d.target_og_plato,
    ibu_mode: d.ibu_mode,
    target_ibu: d.target_ibu,
    ibu_formula: d.ibu_formula,
    boil_time_min: d.boil_time_min,
    mash_water_ratio_l_per_kg: d.mash_water_ratio_l_per_kg,
    mash_efficiency_pct: d.mash_efficiency_pct,
    efficiency_mode: d.efficiency_mode,
    lauter_method: d.lauter_method,
    evaporation_rate_l_per_h: d.evaporation_rate_l_per_h,
    trub_loss_l: d.trub_loss_l,
    underlet_water_l: d.underlet_water_l,
    sparge_water_correction_l: d.sparge_water_correction_l ?? 0,
    grain_absorption_l_per_kg: d.grain_absorption_l_per_kg,
    cooling_shrinkage_pct: d.cooling_shrinkage_pct,
    whirlpool_isomerization_min: d.whirlpool_isomerization_min,
    heating_rate_c_per_min: d.heating_rate_c_per_min,
    energy_cost: d.energy_cost,
    target_co2_g_l: d.target_co2_g_l,
    priming_agent: d.priming_agent,
    carbonation_temp_c: d.carbonation_temp_c,
    fermentation_days: d.fermentation_days,
    fermentation_temp_c: d.fermentation_temp_c,
    maturation_days: d.maturation_days,
    maturation_temp_c: d.maturation_temp_c,
    shelf_life_weeks: d.shelf_life_weeks,
    grain_temp_c: d.grain_temp_c,
    mash_in_target_temp_c: d.mash_in_target_temp_c,
    malts: d.malts.map(({ id: _id, ...rest }) => rest),
    hops: d.hops.map(({ id: _id, ...rest }) => rest),
    yeasts: d.yeasts.map(({ id: _id, ...rest }) => rest),
    miscs: d.miscs.map(({ id: _id, ...rest }) => rest),
    mash_steps: d.mash_steps.map(({ id: _id, ...rest }) => rest),
    water_additions: d.water_additions.map(({ id: _id, ...rest }) => rest),
  };
}

export function RecipeDetailPage() {
  const { dict, tr } = useI18n();
  const { isReadOnly } = useAuth();
  const { id } = useParams();
  const navigate = useNavigate();
  const recipeId = Number(id);
  const { data: recipe, isLoading } = useRecipe(recipeId);
  const { data: equipmentList = [] } = useEquipment();
  const updateRecipe = useUpdateRecipe(recipeId);
  const createBrew = useCreateBrewFromRecipe();

  const [tab, setTab] = useState<TabKey>("rezept");
  const [draft, setDraft] = useState<RecipeDetail | null>(null);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved">("saved");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [mobileKpiExpanded, setMobileKpiExpanded] = useState(false);
  const [brewModalOpen, setBrewModalOpen] = useState(false);
  const [brewLaunchError, setBrewLaunchError] = useState<string | null>(null);
  const [brewLaunch, setBrewLaunch] = useState({
    brew_number: "",
    name: "",
    target_volume_l: "20",
    equipment_id: "",
    planned_date: new Date().toISOString().slice(0, 10),
  });
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    if (recipe) {
      setDraft((prev) => {
        if (!prev || prev.id !== recipe.id) return recipe;
        return {
          ...prev,
          is_locked: recipe.is_locked,
          calculations: recipe.calculations,
          brews: recipe.brews,
        };
      });
    }
  }, [recipe]);

  useEffect(() => {
    return () => {
      if (timerRef.current) window.clearTimeout(timerRef.current);
    };
  }, []);

  if (isLoading || !draft) {
    return (
      <div className="py-12 text-center text-sm text-stone-500">
        {tr("Lade Rezept…", "Loading recipe…")}
      </div>
    );
  }

  const handleToggleLock = async () => {
    const nextLocked = !draft.is_locked;
    setDraft((prev) => (prev ? { ...prev, is_locked: nextLocked } : prev));
    await updateRecipe.mutateAsync({ is_locked: nextLocked });
  };

  const handleExport = async (fmt: RecipeExportFormat = "brewkeller") => {
    setExportMenuOpen(false);
    await exportRecipeFile(draft.id, fmt, draft.name);
  };

  const effectiveReadOnly = draft.is_locked || isReadOnly;

  const handlePatch = (patch: Partial<RecipeDetail>) => {
    if (effectiveReadOnly) return;
    const next = { ...draft, ...patch };
    setDraft(next);
    setSaveState("saving");
    if (timerRef.current) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(async () => {
      try {
        const updated = await updateRecipe.mutateAsync(serializeRecipePayload(next));
        setDraft((cur) => (cur ? { ...cur, calculations: updated.calculations } : updated));
        setSaveState("saved");
      } catch {
        setSaveState("idle");
      }
    }, 420);
  };

  const calc = draft.calculations;

  return (
    <div className="space-y-4 sm:space-y-5">
      {/* Compact Mobile & Landscape-Phone Header */}
      <div className="lg:hidden space-y-2">
        <div className="flex items-center gap-2">
          <Link
            to="/rezepte"
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 text-stone-600 dark:text-stone-300"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1.5">
              <span className="rounded bg-amber-100 dark:bg-amber-950/70 px-1.5 py-0.5 text-[11px] font-bold text-amber-900 dark:text-amber-300 shrink-0">
                v{draft.version}
              </span>
              <h1 className="text-sm font-bold text-stone-900 dark:text-stone-100 truncate">
                {draft.name}
              </h1>
            </div>
            <div className="flex items-center gap-2 mt-0.5 text-[11px] text-stone-500">
              {draft.style && <span className="truncate">{draft.style}</span>}
              <span className="inline-flex items-center gap-1 shrink-0">
                {effectiveReadOnly ? (
                  <>
                    <Lock className="h-3 w-3 text-amber-600" />
                    {tr("Nur Lesen", "Read-only")}
                  </>
                ) : saveState === "saving" ? (
                  <>
                    <Loader2 className="h-3 w-3 animate-spin text-amber-600" />
                    {dict.common.saving}
                  </>
                ) : (
                  <>
                    <Check className="h-3 w-3 text-emerald-600" />
                    {tr("Gespeichert", "Saved")}
                  </>
                )}
              </span>
            </div>
          </div>
          {!isReadOnly && (
            <Button
              size="sm"
              className="shrink-0"
              onClick={() => {
                setBrewLaunchError(null);
                setBrewLaunch({
                  brew_number: "",
                  name: draft.name,
                  target_volume_l: String(draft.target_volume_l),
                  equipment_id: draft.equipment_id ? String(draft.equipment_id) : "",
                  planned_date: new Date().toISOString().slice(0, 10),
                });
                setBrewModalOpen(true);
              }}
            >
              <Beer className="h-3.5 w-3.5" /> {tr("Brauen", "Brew")}
            </Button>
          )}
          <button
            type="button"
            onClick={() => setMobileMenuOpen((v) => !v)}
            aria-label={tr("Weitere Aktionen", "More actions")}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 text-stone-600 dark:text-stone-300 cursor-pointer"
          >
            <MoreVertical className="h-4 w-4" />
          </button>
        </div>

        {mobileMenuOpen && (
          <div className="rounded-xl border border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900 p-3 space-y-2.5 shadow-sm">
            <Input
              disabled={effectiveReadOnly}
              value={draft.name}
              placeholder={tr("Rezeptname", "Recipe name")}
              onChange={(e) => handlePatch({ name: e.target.value })}
              className="font-semibold"
            />
            <div className="grid grid-cols-3 gap-2">
              <Input
                disabled={effectiveReadOnly}
                value={draft.style}
                placeholder={tr("Bierstil", "Beer style")}
                onChange={(e) => handlePatch({ style: e.target.value })}
                className="col-span-2"
              />
              <Input
                disabled={effectiveReadOnly}
                value={draft.version}
                placeholder="v1.0"
                onChange={(e) => handlePatch({ version: e.target.value })}
                className="text-center"
              />
            </div>
            <div className="flex flex-wrap gap-1.5 pt-1">
              {!isReadOnly && (
                <>
                  <Button
                    size="sm"
                    variant={draft.is_locked ? "primary" : "secondary"}
                    onClick={handleToggleLock}
                  >
                    {draft.is_locked ? (
                      <>
                        <Unlock className="h-3.5 w-3.5" /> {tr("Entsperren", "Unlock")}
                      </>
                    ) : (
                      <>
                        <Lock className="h-3.5 w-3.5" /> {tr("Sperren", "Lock")}
                      </>
                    )}
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => handleExport("brewkeller")}>
                    <Download className="h-3.5 w-3.5" /> JSON
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => handleExport("mmum")}>
                    <Download className="h-3.5 w-3.5" /> MMuM
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => handleExport("beerxml")}>
                    <Download className="h-3.5 w-3.5" /> BeerXML
                  </Button>
                </>
              )}
              <Link
                to={`/einkaufsliste?recipeId=${draft.id}`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 px-2.5 py-1.5 text-xs font-medium text-stone-700 dark:text-stone-200"
              >
                <ShoppingCart className="h-3.5 w-3.5 text-emerald-600" /> {tr("Einkaufsliste", "Shopping List")}
              </Link>
              <Link
                to={`/rezepte/${draft.id}/steckbrief`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 px-2.5 py-1.5 text-xs font-medium text-stone-700 dark:text-stone-200"
              >
                <Sparkles className="h-3.5 w-3.5 text-amber-600" /> {tr("Steckbrief", "Beer Profile")}
              </Link>
            </div>
          </div>
        )}
      </div>

      {/* Desktop Header */}
      <div className="hidden lg:flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <Link
            to="/rezepte"
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 text-stone-600 dark:text-stone-300 hover:bg-stone-50 dark:hover:bg-stone-700"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <span className="rounded-lg bg-amber-100 dark:bg-amber-950/70 px-2.5 py-1 text-xs font-bold text-amber-900 dark:text-amber-300">
            {tr("Rezept", "Recipe")}
          </span>
          <Input
            disabled={effectiveReadOnly}
            value={draft.name}
            onChange={(e) => handlePatch({ name: e.target.value })}
            className="w-56 sm:w-64 font-bold text-base disabled:bg-stone-100 dark:disabled:bg-stone-800/60"
          />
          <Input
            disabled={effectiveReadOnly}
            value={draft.style}
            placeholder={tr("Bierstil", "Beer style")}
            onChange={(e) => handlePatch({ style: e.target.value })}
            className="w-36 disabled:bg-stone-100 dark:disabled:bg-stone-800/60"
          />
          <Input
            disabled={effectiveReadOnly}
            value={draft.version}
            placeholder="v1.0"
            onChange={(e) => handlePatch({ version: e.target.value })}
            className="w-16 text-center disabled:bg-stone-100 dark:disabled:bg-stone-800/60"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-500">
            {effectiveReadOnly ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 dark:bg-amber-950/50 border border-amber-200 dark:border-amber-800 px-2.5 py-0.5 text-amber-900 dark:text-amber-300 font-semibold">
                <Lock className="h-3 w-3" />{" "}
                {isReadOnly
                  ? tr("Nur Lesen", "Read-only")
                  : tr("Schreibgeschützt", "Read-only")}
              </span>
            ) : saveState === "saving" ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-600" />
                {dict.common.saving}
              </>
            ) : (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-600" />
                {tr("Gespeichert", "Saved")}
              </>
            )}
          </span>
          {!isReadOnly && (
            <>
              <Button
                size="sm"
                variant={draft.is_locked ? "primary" : "secondary"}
                onClick={handleToggleLock}
                title={
                  draft.is_locked
                    ? tr("Rezept entsperren", "Unlock recipe")
                    : tr("Rezept gegen versehentliche Änderungen sperren", "Lock recipe against accidental edits")
                }
              >
                {draft.is_locked ? (
                  <>
                    <Unlock className="h-3.5 w-3.5" /> {tr("Entsperren", "Unlock")}
                  </>
                ) : (
                  <>
                    <Lock className="h-3.5 w-3.5" /> {tr("Sperren", "Lock")}
                  </>
                )}
              </Button>
              <div className="relative">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setExportMenuOpen((v) => !v)}
                  title={tr("Rezept exportieren (JSON, MMuM, BeerXML)", "Export recipe (JSON, MMuM, BeerXML)")}
                >
                  <Download className="h-3.5 w-3.5" /> {tr("Export", "Export")}
                  <ChevronDown className="h-3 w-3 opacity-70" />
                </Button>
                {exportMenuOpen && (
                  <div className="absolute right-0 z-30 mt-1.5 w-52 rounded-xl border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-900 p-1 shadow-lg">
                    <button
                      type="button"
                      onClick={() => handleExport("brewkeller")}
                      className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-xs font-medium text-stone-700 dark:text-stone-200 hover:bg-stone-100 dark:hover:bg-stone-800 cursor-pointer"
                    >
                      <span>BrewKeller JSON</span>
                      <span className="text-[10px] text-stone-400">.json</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleExport("mmum")}
                      className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-xs font-medium text-stone-700 dark:text-stone-200 hover:bg-stone-100 dark:hover:bg-stone-800 cursor-pointer"
                    >
                      <span>MaischeMalzundMehr</span>
                      <span className="text-[10px] text-stone-400">.mmum.json</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleExport("beerxml")}
                      className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-xs font-medium text-stone-700 dark:text-stone-200 hover:bg-stone-100 dark:hover:bg-stone-800 cursor-pointer"
                    >
                      <span>BeerXML 1.0</span>
                      <span className="text-[10px] text-stone-400">.xml</span>
                    </button>
                  </div>
                )}
              </div>
            </>
          )}
          <Link
            to={`/einkaufsliste?recipeId=${draft.id}`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 px-3 py-1.5 text-xs font-medium text-stone-700 dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-700"
          >
            <ShoppingCart className="h-3.5 w-3.5 text-emerald-600" /> {tr("Einkaufsliste", "Shopping List")}
          </Link>
          <Link
            to={`/rezepte/${draft.id}/steckbrief`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-800 px-3 py-1.5 text-xs font-medium text-stone-700 dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-700"
          >
            <Sparkles className="h-3.5 w-3.5 text-amber-600" /> {tr("Steckbrief", "Beer Profile")}
          </Link>
          {!isReadOnly && (
            <Button
              size="sm"
              onClick={() => {
                setBrewLaunchError(null);
                setBrewLaunch({
                  brew_number: "",
                  name: draft.name,
                  target_volume_l: String(draft.target_volume_l),
                  equipment_id: draft.equipment_id ? String(draft.equipment_id) : "",
                  planned_date: new Date().toISOString().slice(0, 10),
                });
                setBrewModalOpen(true);
              }}
            >
              <Beer className="h-3.5 w-3.5" /> {tr("Sud brauen", "Start Brew")}
            </Button>
          )}
        </div>
      </div>

      {/* Live KPI Strip incl. Ranges (compact collapsible on mobile/tablet, full 7-col on desktop) */}
      <div className="rounded-xl border border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900 p-3 sm:p-3.5 shadow-xs space-y-2.5">
        <div className="grid grid-cols-4 lg:grid-cols-7 gap-2 sm:gap-2.5">
          <div>
            <div className="text-[10px] sm:text-[11px] text-stone-500">{tr("Stammw.", "OG")}</div>
            <div className="text-sm sm:text-base font-bold tabular-nums">
              {formatNum(calc.og_plato, 1)} °P
            </div>
            <div className="hidden sm:block text-[11px] text-stone-400 tabular-nums">
              SG {formatNum(calc.og_sg, 3)}
            </div>
          </div>
          <div>
            <div className="text-[10px] sm:text-[11px] text-stone-500 dark:text-stone-400">
              {tr("Alkohol", "ABV")}
            </div>
            <div className="text-sm sm:text-base font-bold tabular-nums text-amber-800 dark:text-amber-300">
              {formatNum(calc.expected_abv_pct, 1)} %
            </div>
            <div className="hidden sm:block text-[11px] text-stone-400 tabular-nums">
              {formatNum(calc.expected_abv_min_pct, 1)}–{formatNum(calc.expected_abv_max_pct, 1)} %
            </div>
          </div>
          <div>
            <div className="text-[10px] sm:text-[11px] text-stone-500 dark:text-stone-400">
              {tr("Bittere", "IBU")}
            </div>
            <div className="text-sm sm:text-base font-bold tabular-nums text-emerald-800 dark:text-emerald-400">
              {formatNum(calc.total_ibu, 0)}
            </div>
            <div className="hidden sm:block text-[11px] text-stone-400 tabular-nums">
              {formatNum(calc.total_ibu_min, 0)}–{formatNum(calc.total_ibu_max, 0)} · BU/GU{" "}
              {formatNum(calc.bu_gu_ratio, 2)}
            </div>
          </div>
          <div className="hidden lg:block">
            <div className="text-[11px] text-stone-500">{tr("Farbspanne", "Color Range")}</div>
            <div className="mt-0.5">
              <BeerColorBadge
                ebc={calc.color_ebc}
                ebcMin={calc.color_ebc_min}
                ebcMax={calc.color_ebc_max}
              />
            </div>
          </div>
          <div>
            <div className="text-[10px] sm:text-[11px] text-stone-500">{tr("Schüttung", "Grain")}</div>
            <div className="text-sm sm:text-base font-bold tabular-nums">
              {formatNum(calc.total_grain_kg, 2)} kg
            </div>
            <div className="hidden sm:block text-[11px] text-stone-400">
              {tr("Wasser", "Water")} {formatNum(calc.water_balance.total_water_l, 1)} L
            </div>
          </div>
          <div className="hidden lg:block">
            <div className="text-[11px] text-stone-500">{tr("Kosten", "Cost")}</div>
            <div className="text-base font-bold tabular-nums">
              {formatNum(calc.costs.total_cost_eur, 2)} €
            </div>
            <div className="text-[11px] text-stone-400">
              {formatNum(calc.costs.cost_per_liter_eur, 2)} €/L
            </div>
          </div>
          <div className="hidden lg:block">
            <div className="text-[11px] text-stone-500">{tr("Review-Score", "Review Score")}</div>
            <button
              type="button"
              onClick={() => setTab("review")}
              className={`mt-0.5 inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-bold cursor-pointer ${reviewBadgeStyle(
                calc.review.status
              )}`}
            >
              <ShieldCheck className="h-3.5 w-3.5" /> {calc.review.score}/100
            </button>
          </div>
        </div>

        <div className="lg:hidden">
          {mobileKpiExpanded && (
            <div className="grid grid-cols-3 gap-2 border-t border-stone-100 dark:border-stone-800 pt-2.5 text-xs">
              <div>
                <div className="text-[10px] text-stone-500">{tr("Farbe", "Color")}</div>
                <div className="mt-0.5">
                  <BeerColorBadge
                    ebc={calc.color_ebc}
                    ebcMin={calc.color_ebc_min}
                    ebcMax={calc.color_ebc_max}
                  />
                </div>
              </div>
              <div>
                <div className="text-[10px] text-stone-500">{tr("Kosten", "Cost")}</div>
                <div className="font-bold tabular-nums">
                  {formatNum(calc.costs.total_cost_eur, 2)} € ({formatNum(calc.costs.cost_per_liter_eur, 2)} €/L)
                </div>
              </div>
              <div>
                <div className="text-[10px] text-stone-500">{tr("Review", "Review")}</div>
                <button
                  type="button"
                  onClick={() => setTab("review")}
                  className={`mt-0.5 inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-bold cursor-pointer ${reviewBadgeStyle(
                    calc.review.status
                  )}`}
                >
                  <ShieldCheck className="h-3 w-3" /> {calc.review.score}/100
                </button>
              </div>
            </div>
          )}
          <button
            type="button"
            onClick={() => setMobileKpiExpanded((v) => !v)}
            className="w-full flex items-center justify-center gap-1 pt-1 text-[11px] font-medium text-stone-400 hover:text-stone-600 dark:hover:text-stone-300 cursor-pointer"
          >
            {mobileKpiExpanded ? (
              <>
                <ChevronUp className="h-3.5 w-3.5" /> {tr("Weniger Kennwerte", "Fewer metrics")}
              </>
            ) : (
              <>
                <ChevronDown className="h-3.5 w-3.5" />{" "}
                {tr("Farbe, Kosten & Review", "Color, Costs & Review")} ({calc.review.score}/100)
              </>
            )}
          </button>
        </div>
      </div>

      {/* Horizontally Swipeable Single-Row Tabs */}
      <div className="flex flex-nowrap overflow-x-auto gap-1 border-b border-stone-200 dark:border-stone-800 pb-2 -mx-1 px-1">
        {(
          [
            ["rezept", tr("Rezept & Zutaten", "Recipe & Ingredients")],
            ["maischplan", tr("Maischplan & Wasser", "Mash Plan & Water")],
            ["wasser", tr("Wasseraufbereitung", "Water Chemistry")],
            ["details", tr("Details & Kosten", "Details & Costs")],
            ["review", `${tr("Brautechnisches Review", "Brewing Review")} (${calc.review.score})`],
            ["sude", `${tr("Gebraute Sude", "Brewed Batches")} (${draft.brews.length})`],
          ] as Array<[TabKey, string]>
        ).map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            onClick={() => setTab(k)}
            className={`shrink-0 whitespace-nowrap rounded-lg px-3.5 py-2 text-xs sm:text-sm font-medium transition-colors cursor-pointer ${
              tab === k
                ? "bg-[var(--bk-primary)] text-[var(--bk-primary-fg)] shadow-xs"
                : "text-stone-600 dark:text-stone-400 hover:bg-stone-200/70 dark:hover:bg-stone-800"
            }`}
          >
            {lbl}
          </button>
        ))}
      </div>

      {tab === "rezept" && (
        <RecipeEditorTab draft={draft} onChange={handlePatch} readOnly={effectiveReadOnly} />
      )}
      {tab === "details" && (
        <DetailsAndCostsTab draft={draft} onChange={handlePatch} readOnly={effectiveReadOnly} />
      )}
      {tab === "maischplan" && (
        <fieldset disabled={effectiveReadOnly} className={effectiveReadOnly ? "opacity-90" : ""}>
          <MashPlanTab draft={draft} onChange={handlePatch} readOnly={effectiveReadOnly} />
        </fieldset>
      )}
      {tab === "wasser" && (
        <fieldset disabled={effectiveReadOnly} className={effectiveReadOnly ? "opacity-90" : ""}>
          <WaterTab draft={draft} onChange={handlePatch} readOnly={effectiveReadOnly} />
        </fieldset>
      )}
      {tab === "review" && <ReviewPanel review={calc.review} />}
      {tab === "sude" && (
        <Card>
          <CardHeader
            title={tr(`Sude aus „${draft.name}“`, `Brews from "${draft.name}"`)}
            subtitle={tr(
              "Alle konkreten Sude, die aus diesem Rezept erstellt wurden",
              "All brews created from this recipe"
            )}
          />
          <div className="divide-y divide-stone-100">
            {draft.brews.length === 0 ? (
              <div className="p-8 text-center text-sm text-stone-400">
                {tr(
                  "Aus diesem Rezept wurde noch kein Sud gebraut. Klicke oben auf „Sud brauen“.",
                  'No brew has been created from this recipe yet. Click "Start Brew" above.'
                )}
              </div>
            ) : (
              draft.brews.map((b) => (
                <div
                  key={b.id}
                  className="flex items-center justify-between px-5 py-3.5 text-sm hover:bg-stone-50"
                >
                  <div className="flex items-center gap-3">
                    <span className="font-bold text-amber-700">#{b.brew_number}</span>
                    <Link
                      to={`/sude/${b.id}`}
                      className="font-semibold text-stone-900 hover:text-amber-700"
                    >
                      {b.name}
                    </Link>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-xs font-medium ${statusBadgeStyle(
                        b.status
                      )}`}
                    >
                      {dict.status[b.status]}
                    </span>
                  </div>
                  <div className="flex items-center gap-4 text-xs text-stone-500">
                    <span>{formatNum(b.target_volume_l, 0)} L</span>
                    <span>{formatDate(b.brewed_at)}</span>
                    <Link
                      to={`/sude/${b.id}`}
                      className="rounded-lg bg-stone-900 px-2.5 py-1 text-xs font-medium text-white"
                    >
                      {dict.common.open}
                    </Link>
                  </div>
                </div>
              ))
            )}
          </div>
        </Card>
      )}

      <Modal
        open={brewModalOpen}
        title={tr(`Neuen Sud aus „${draft.name}“ planen`, `Schedule Brew from "${draft.name}"`)}
        onClose={() => setBrewModalOpen(false)}
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBrewLaunchError(null);
            try {
              const created = await createBrew.mutateAsync({
                recipeId: draft.id,
                payload: {
                  brew_number: brewLaunch.brew_number.trim()
                    ? Number(brewLaunch.brew_number)
                    : null,
                  name: brewLaunch.name.trim() || draft.name,
                  target_volume_l: Number(brewLaunch.target_volume_l) || draft.target_volume_l,
                  equipment_id: brewLaunch.equipment_id ? Number(brewLaunch.equipment_id) : null,
                  brewed_at: brewLaunch.planned_date
                    ? new Date(`${brewLaunch.planned_date}T09:00:00`).toISOString()
                    : null,
                },
              });
              setBrewModalOpen(false);
              navigate(`/sude/${created.id}`);
            } catch (err) {
              setBrewLaunchError(
                err instanceof ApiError
                  ? err.detail
                  : tr("Sud konnte nicht angelegt werden.", "Could not create brew.")
              );
            }
          }}
          className="space-y-4"
        >
          <Field label={tr("Sudname", "Brew Name")}>
            <Input
              value={brewLaunch.name}
              onChange={(e) => setBrewLaunch({ ...brewLaunch, name: e.target.value })}
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={tr("Ziel-Ausschlagmenge (L)", "Target Batch Volume (L)")}>
              <Input
                type="number"
                step="0.5"
                value={brewLaunch.target_volume_l}
                onChange={(e) =>
                  setBrewLaunch({ ...brewLaunch, target_volume_l: e.target.value })
                }
              />
            </Field>
            <Field label={tr("Brauanlage", "Equipment")}>
              <Select
                value={brewLaunch.equipment_id}
                onChange={(e) => setBrewLaunch({ ...brewLaunch, equipment_id: e.target.value })}
              >
                <option value="">{tr("Vom Rezept übernehmen", "Inherit from recipe")}</option>
                {equipmentList.map((eq) => (
                  <option key={eq.id} value={eq.id}>
                    {eq.name}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field
              label={tr("Geplanter Brautermin (optional)", "Planned Brew Date (optional)")}
              hint={tr(
                "Brautag, Abfüllung & Trinkreife erscheinen im Kalender",
                "Brew day, bottling & ready date appear in calendar"
              )}
            >
              <Input
                type="date"
                value={brewLaunch.planned_date}
                onChange={(e) => setBrewLaunch({ ...brewLaunch, planned_date: e.target.value })}
              />
            </Field>
            <Field
              label={tr("Sudnummer (optional)", "Brew Number (optional)")}
              hint={tr("Leer = automatisch · z. B. für historische Sude", "Blank = auto · e.g. for historical brews")}
            >
              <Input
                type="number"
                min={1}
                placeholder={tr("Automatisch", "Automatic")}
                value={brewLaunch.brew_number}
                onChange={(e) => setBrewLaunch({ ...brewLaunch, brew_number: e.target.value })}
              />
            </Field>
          </div>
          {brewLaunchError && (
            <div className="rounded-lg border border-rose-200 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/50 px-3 py-2 text-xs text-rose-800 dark:text-rose-200">
              {brewLaunchError}
            </div>
          )}
          {brewLaunch.planned_date && draft.calculations.fermentation_plan && (() => {
            const fp = draft.calculations.fermentation_plan;
            const start = new Date(`${brewLaunch.planned_date}T09:00:00`);
            if (Number.isNaN(start.getTime())) return null;
            const bottle = new Date(start);
            bottle.setDate(bottle.getDate() + fp.effective_fermentation_days);
            const ready = new Date(bottle);
            ready.setDate(ready.getDate() + fp.effective_maturation_days);
            const bestBefore = new Date(ready);
            bestBefore.setDate(bestBefore.getDate() + fp.effective_shelf_life_weeks * 7);
            return (
              <div className="rounded-xl border border-sky-200/80 dark:border-sky-800 bg-sky-50/70 dark:bg-sky-950/40 px-3.5 py-2.5 text-xs space-y-1 text-sky-950 dark:text-sky-100">
                <div className="font-semibold">
                  {tr("Automatische Kalender-Termine:", "Projected Calendar Milestones:")}
                </div>
                <div>
                  • {tr("Geplante Abfüllung:", "Planned Packaging:")}{" "}
                  <strong>{formatDate(bottle.toISOString())}</strong> ({fp.effective_fermentation_days}{" "}
                  {tr("Tage bei", "days at")} {formatNum(fp.effective_fermentation_temp_c, 1)} °C)
                </div>
                <div>
                  • {tr("Voraussichtlich trinkreif:", "Expected Ready:")}{" "}
                  <strong>{formatDate(ready.toISOString())}</strong> (+{fp.effective_maturation_days}{" "}
                  {tr("Tage bei", "days at")} {formatNum(fp.effective_maturation_temp_c, 1)} °C)
                </div>
                {fp.effective_shelf_life_weeks > 0 && (
                  <div>
                    • {tr("Frischefenster bis:", "Freshness Window Until:")}{" "}
                    <strong>{formatDate(bestBefore.toISOString())}</strong> (+{fp.effective_shelf_life_weeks}{" "}
                    {tr(
                      fp.effective_shelf_life_weeks === 1 ? "Woche" : "Wochen",
                      fp.effective_shelf_life_weeks === 1 ? "week" : "weeks"
                    )}
                    )
                  </div>
                )}
              </div>
            );
          })()}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setBrewModalOpen(false)}>
              {dict.common.cancel}
            </Button>
            <Button type="submit" disabled={createBrew.isPending}>
              <Beer className="h-4 w-4" /> {tr("Sud anlegen", "Create Brew")}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
