import { useEffect, useMemo, useState } from "react";
import { Beer, Calendar as CalendarIcon, Check, Clock, X } from "lucide-react";
import { useApplyCalendarTemplate, useCalendarTemplates } from "../api/hooks";
import type {
  CalendarTemplateApplyResponse,
  CalendarTemplateEntry,
  CalendarTemplateSeason,
  RecipeSummary,
} from "../api/types";
import { useI18n } from "../context/I18nContext";
import { formatDate } from "../utils/brewing";
import { Button, Field, Input, Select } from "./ui/primitives";

interface CalendarTemplateModalProps {
  open: boolean;
  recipes: RecipeSummary[];
  onClose: () => void;
  onApplied: (result: CalendarTemplateApplyResponse, templateName: string) => void;
}

const SEASON_STYLES: Record<CalendarTemplateSeason, string> = {
  winter:
    "bg-sky-100 text-sky-900 border-sky-200 dark:bg-sky-950/70 dark:text-sky-300 dark:border-sky-800",
  spring:
    "bg-emerald-100 text-emerald-900 border-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-300 dark:border-emerald-800",
  summer:
    "bg-amber-100 text-amber-900 border-amber-200 dark:bg-amber-950/70 dark:text-amber-300 dark:border-amber-800",
  autumn:
    "bg-orange-100 text-orange-900 border-orange-200 dark:bg-orange-950/70 dark:text-orange-300 dark:border-orange-800",
};

function defaultPlanYear(): number {
  const now = new Date();
  return now.getMonth() >= 10 ? now.getFullYear() + 1 : now.getFullYear();
}

export function CalendarTemplateModal({
  open,
  recipes,
  onClose,
  onApplied,
}: CalendarTemplateModalProps) {
  const { lang, dict, tr } = useI18n();
  const currentYear = new Date().getFullYear();

  const [year, setYear] = useState<number>(() => defaultPlanYear());
  const [yearInput, setYearInput] = useState<string>(() => String(defaultPlanYear()));
  const [selectedTemplateId, setSelectedTemplateId] = useState<string>("bavarian_beer_calendar");
  const [seasonFilter, setSeasonFilter] = useState<"all" | CalendarTemplateSeason>("all");
  const [plannedVolume, setPlannedVolume] = useState<string>("20");
  const [isRecurringYearly, setIsRecurringYearly] = useState<boolean>(true);
  const [selectedKeys, setSelectedKeys] = useState<Set<string>>(new Set());
  const [recipeMap, setRecipeMap] = useState<Record<string, string>>({});
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const { data: templates = [], isLoading, isFetching } = useCalendarTemplates(year, open);
  const applyMut = useApplyCalendarTemplate();

  const activeTemplate = useMemo(
    () => templates.find((t) => t.id === selectedTemplateId) ?? templates[0] ?? null,
    [templates, selectedTemplateId]
  );

  // Sync default selection and recipe suggestions whenever the loaded template or year changes.
  useEffect(() => {
    if (!open || !activeTemplate || activeTemplate.year !== year) return;
    const nextSelected = new Set<string>();
    const nextRecipes: Record<string, string> = {};
    for (const entry of activeTemplate.entries) {
      if (!entry.already_exists && entry.window_status !== "past") {
        nextSelected.add(entry.key);
      }
      if (entry.suggested_recipe_id) {
        nextRecipes[entry.key] = String(entry.suggested_recipe_id);
      }
    }
    setSelectedKeys(nextSelected);
    setRecipeMap(nextRecipes);
    setErrorMessage(null);
  }, [open, activeTemplate, year]);

  const seasonLabel: Record<CalendarTemplateSeason, string> = {
    winter: tr("Winter", "Winter"),
    spring: tr("Frühjahr", "Spring"),
    summer: tr("Sommer", "Summer"),
    autumn: tr("Herbst", "Autumn"),
  };

  const visibleEntries = useMemo(() => {
    if (!activeTemplate) return [];
    if (seasonFilter === "all") return activeTemplate.entries;
    return activeTemplate.entries.filter((e) => e.season === seasonFilter);
  }, [activeTemplate, seasonFilter]);

  const selectedCount = selectedKeys.size;
  const totalCount = activeTemplate?.entries.length ?? 0;

  const toggleEntry = (key: string) => {
    setSelectedKeys((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const selectAllAvailable = () => {
    if (!activeTemplate) return;
    const next = new Set<string>();
    for (const entry of activeTemplate.entries) {
      if (!entry.already_exists) next.add(entry.key);
    }
    setSelectedKeys(next);
  };

  const selectUpcomingOnly = () => {
    if (!activeTemplate) return;
    const next = new Set<string>();
    for (const entry of activeTemplate.entries) {
      if (!entry.already_exists && entry.window_status !== "past") {
        next.add(entry.key);
      }
    }
    setSelectedKeys(next);
  };

  const selectNone = () => {
    setSelectedKeys(new Set());
  };

  const handleApply = async () => {
    if (!activeTemplate || selectedCount === 0) return;
    setErrorMessage(null);

    const parsedVolume = Math.max(0, Number(plannedVolume) || 20);
    const cleanedRecipeMap: Record<string, number> = {};
    for (const key of selectedKeys) {
      const rawId = recipeMap[key];
      if (rawId) {
        const numericId = Number(rawId);
        if (Number.isFinite(numericId) && numericId > 0) {
          cleanedRecipeMap[key] = numericId;
        }
      }
    }

    try {
      const res = await applyMut.mutateAsync({
        templateId: activeTemplate.id,
        payload: {
          year,
          lang,
          planned_volume_l: parsedVolume,
          is_recurring_yearly: isRecurringYearly,
          skip_existing: true,
          entry_keys: Array.from(selectedKeys),
          recipe_map: cleanedRecipeMap,
        },
      });
      const tplName = lang === "en" ? activeTemplate.name_en : activeTemplate.name_de;
      onApplied(res, tplName);
      onClose();
    } catch (err) {
      setErrorMessage(
        err instanceof Error
          ? err.message
          : tr("Vorlage konnte nicht übernommen werden.", "Could not apply template.")
      );
    }
  };

  if (!open) return null;

  const tplName = activeTemplate
    ? lang === "en"
      ? activeTemplate.name_en
      : activeTemplate.name_de
    : tr("Bierkalender-Vorlage", "Beer Calendar Template");
  const tplDescription = activeTemplate
    ? lang === "en"
      ? activeTemplate.description_en
      : activeTemplate.description_de
    : "";
  const tplRegion = activeTemplate
    ? lang === "en"
      ? activeTemplate.region_en
      : activeTemplate.region_de
    : "";

  const renderEntryCard = (entry: CalendarTemplateEntry) => {
    const isChecked = selectedKeys.has(entry.key);
    const title = lang === "en" ? entry.title_en : entry.title_de;
    const occasion = lang === "en" ? entry.occasion_en : entry.occasion_de;
    const style = lang === "en" ? entry.style_en : entry.style_de;
    const notes = lang === "en" ? entry.notes_en : entry.notes_de;
    const isPast = entry.window_status === "past";

    return (
      <div
        key={entry.key}
        className={`rounded-xl border p-3.5 transition-colors ${
          entry.already_exists
            ? "border-stone-200 dark:border-stone-800 bg-stone-50/70 dark:bg-stone-950/40 opacity-75"
            : isChecked
              ? "border-amber-400/90 dark:border-amber-700 bg-amber-50/35 dark:bg-amber-950/20"
              : "border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900"
        }`}
      >
        <div className="flex items-start gap-3">
          <input
            type="checkbox"
            checked={isChecked}
            disabled={entry.already_exists}
            onChange={() => toggleEntry(entry.key)}
            aria-label={title}
            className="mt-1 h-4 w-4 shrink-0 rounded border-stone-300 text-amber-600 focus:ring-amber-500 cursor-pointer disabled:cursor-not-allowed"
          />
          <div className="min-w-0 flex-1 space-y-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 dark:bg-amber-950/70 px-2 py-0.5 text-[11px] font-semibold text-amber-900 dark:text-amber-300 tabular-nums">
                <CalendarIcon className="h-3 w-3" />
                {formatDate(entry.event_date)}
              </span>
              <span
                className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${SEASON_STYLES[entry.season]}`}
              >
                {seasonLabel[entry.season]}
              </span>
              <span className="inline-flex items-center gap-1 rounded-full border border-stone-200 dark:border-stone-700 bg-stone-100/80 dark:bg-stone-800 px-2 py-0.5 text-[11px] font-medium text-stone-700 dark:text-stone-300">
                <Beer className="h-3 w-3" />
                {style}
              </span>
              {entry.already_exists && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 dark:bg-emerald-950/70 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 dark:text-emerald-300">
                  <Check className="h-3 w-3" />
                  {tr("Bereits im Kalender", "Already in calendar")}
                </span>
              )}
              {!entry.already_exists && isPast && (
                <span className="rounded-full bg-stone-200 dark:bg-stone-800 px-2 py-0.5 text-[11px] font-medium text-stone-600 dark:text-stone-400">
                  {tr("Vergangen", "Past")}
                </span>
              )}
            </div>

            <div>
              <div className="text-sm font-bold text-stone-900 dark:text-stone-100">{title}</div>
              <div className="text-xs text-stone-500 dark:text-stone-400">
                {occasion} · {notes}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-stone-600 dark:text-stone-400">
              <span className="inline-flex items-center gap-1 font-medium text-emerald-800 dark:text-emerald-300">
                <Clock className="h-3 w-3" />
                {tr("Braufenster:", "Brew window:")}{" "}
                <strong className="tabular-nums">
                  {formatDate(entry.earliest_brew_date)} – {formatDate(entry.latest_brew_date)}
                </strong>
              </span>
              <span>
                {tr(
                  `${entry.lead_time_weeks} ${entry.lead_time_weeks === 1 ? "Woche" : "Wochen"} Vorlauf · ${entry.shelf_life_weeks} ${entry.shelf_life_weeks === 1 ? "Woche" : "Wochen"} Frischefenster`,
                  `${entry.lead_time_weeks} ${entry.lead_time_weeks === 1 ? "week" : "weeks"} lead time · ${entry.shelf_life_weeks} ${entry.shelf_life_weeks === 1 ? "week" : "weeks"} freshness window`
                )}
              </span>
            </div>

            {!entry.already_exists && recipes.length > 0 && (
              <div className="flex flex-col sm:flex-row sm:items-center gap-1.5 pt-0.5">
                <span className="text-[11px] font-medium text-stone-500 dark:text-stone-400 shrink-0">
                  {tr("Rezept zuordnen:", "Link recipe:")}
                </span>
                <Select
                  value={recipeMap[entry.key] ?? ""}
                  onChange={(e) =>
                    setRecipeMap((prev) => ({ ...prev, [entry.key]: e.target.value }))
                  }
                  className="sm:max-w-xs py-1 text-base sm:text-xs"
                >
                  <option value="">{tr("Noch kein Rezept", "No recipe yet")}</option>
                  {recipes.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
                </Select>
                {entry.suggested_recipe_id &&
                  String(entry.suggested_recipe_id) === (recipeMap[entry.key] ?? "") && (
                    <span className="text-[11px] text-sky-700 dark:text-sky-400">
                      {tr("Vorschlag aus deinen Rezepten", "Suggested from your recipes")}
                    </span>
                  )}
              </div>
            )}
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-stone-950/55 p-2 sm:p-4 backdrop-blur-[1px]">
      <div className="flex w-full max-w-3xl max-h-[92dvh] flex-col overflow-hidden rounded-2xl border border-stone-200 bg-white shadow-xl dark:border-stone-800 dark:bg-stone-900">
        {/* Sticky Header */}
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-stone-100 dark:border-stone-800 px-4 sm:px-5 py-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold text-stone-900 dark:text-stone-100 truncate">
                {tplName}
              </h2>
              {tplRegion && (
                <span className="rounded-full bg-amber-100 dark:bg-amber-950/70 px-2 py-0.5 text-[11px] font-semibold text-amber-900 dark:text-amber-300">
                  {tplRegion}
                </span>
              )}
            </div>
            {tplDescription && (
              <p className="text-xs text-stone-500 dark:text-stone-400 mt-0.5 line-clamp-2">
                {tplDescription}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={dict.common.close}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-stone-500 hover:bg-stone-100 dark:text-stone-400 dark:hover:bg-stone-800 cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4">
          {/* Controls Row */}
          <div className="rounded-xl border border-stone-200 dark:border-stone-800 bg-stone-50/70 dark:bg-stone-950/50 p-3.5 space-y-3">
            {templates.length > 1 && (
              <Field label={tr("Vorlage", "Template")}>
                <Select
                  value={selectedTemplateId}
                  onChange={(e) => setSelectedTemplateId(e.target.value)}
                >
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>
                      {lang === "en" ? t.name_en : t.name_de}
                    </option>
                  ))}
                </Select>
              </Field>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
              <Field label={tr("Braujahr", "Brewing Year")}>
                <div className="flex items-center gap-1.5">
                  <div className="inline-flex rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-900 p-0.5 text-xs shrink-0">
                    {[currentYear, currentYear + 1, currentYear + 2].map((y) => (
                      <button
                        key={y}
                        type="button"
                        onClick={() => {
                          setYear(y);
                          setYearInput(String(y));
                        }}
                        className={`rounded-md px-2 py-1 font-medium tabular-nums transition-colors cursor-pointer ${
                          year === y
                            ? "bg-[var(--bk-primary)] text-[var(--bk-primary-fg)]"
                            : "text-stone-600 dark:text-stone-300 hover:bg-stone-100 dark:hover:bg-stone-800"
                        }`}
                      >
                        {y}
                      </button>
                    ))}
                  </div>
                  <Input
                    type="number"
                    min={2000}
                    max={2100}
                    value={yearInput}
                    onChange={(e) => {
                      const raw = e.target.value;
                      setYearInput(raw);
                      const val = Number(raw);
                      if (Number.isInteger(val) && val >= 2000 && val <= 2100) {
                        setYear(val);
                      }
                    }}
                    onBlur={() => setYearInput(String(year))}
                    className="w-24 tabular-nums"
                    aria-label={tr("Jahr wählen", "Choose year")}
                  />
                </div>
              </Field>

              <Field label={tr("Geplante Menge pro Sud (L)", "Planned Volume per Brew (L)")}>
                <Input
                  type="number"
                  min={0}
                  step="1"
                  value={plannedVolume}
                  onChange={(e) => setPlannedVolume(e.target.value)}
                />
              </Field>

              <label className="flex items-center gap-2 pb-1.5 text-xs text-stone-700 dark:text-stone-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={isRecurringYearly}
                  onChange={(e) => setIsRecurringYearly(e.target.checked)}
                />
                {tr("Als jährliche Termine anlegen", "Mark as recurring yearly")}
              </label>
            </div>
          </div>

          {/* Season Filter + Quick Select Bar */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              {(["all", "winter", "spring", "summer", "autumn"] as const).map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setSeasonFilter(s)}
                  className={`rounded-full border px-2.5 py-1 font-medium transition-colors cursor-pointer ${
                    seasonFilter === s
                      ? "border-transparent bg-[var(--bk-primary)] text-[var(--bk-primary-fg)]"
                      : "border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-900 text-stone-600 dark:text-stone-300 hover:bg-stone-50 dark:hover:bg-stone-800"
                  }`}
                >
                  {s === "all" ? dict.common.all : seasonLabel[s]}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <Button type="button" size="sm" variant="secondary" onClick={selectAllAvailable}>
                {tr("Alle offenen", "All new")}
              </Button>
              <Button type="button" size="sm" variant="secondary" onClick={selectUpcomingOnly}>
                {tr("Nur zukünftige", "Upcoming only")}
              </Button>
              <Button type="button" size="sm" variant="ghost" onClick={selectNone}>
                {dict.common.none}
              </Button>
            </div>
          </div>

          {/* Template Entries */}
          {isLoading || isFetching ? (
            <div className="py-10 text-center text-sm text-stone-500 dark:text-stone-400">
              {tr("Berechne Braukalender-Termine...", "Calculating calendar dates...")}
            </div>
          ) : (
            <div className="space-y-2.5">{visibleEntries.map(renderEntryCard)}</div>
          )}

          {errorMessage && (
            <div className="rounded-lg border border-rose-200 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/50 px-3.5 py-2.5 text-xs text-rose-800 dark:text-rose-200">
              {errorMessage}
            </div>
          )}
        </div>

        {/* Sticky Footer */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-stone-100 dark:border-stone-800 bg-stone-50/60 dark:bg-stone-950/40 px-4 sm:px-5 py-3">
          <div className="text-xs text-stone-600 dark:text-stone-400">
            {tr(
              `${selectedCount} von ${totalCount} Terminen für ${year} ausgewählt.`,
              `${selectedCount} of ${totalCount} events selected for ${year}.`
            )}
          </div>
          <div className="flex items-center gap-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              {dict.common.cancel}
            </Button>
            <Button
              type="button"
              disabled={selectedCount === 0 || applyMut.isPending}
              onClick={handleApply}
            >
              {applyMut.isPending
                ? tr("Trage ein...", "Adding...")
                : tr(
                    `${selectedCount} ${selectedCount === 1 ? "Termin" : "Termine"} eintragen`,
                    `Add ${selectedCount} ${selectedCount === 1 ? "Event" : "Events"}`
                  )}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
