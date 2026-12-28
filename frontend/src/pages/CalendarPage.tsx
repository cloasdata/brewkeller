import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bell,
  Calendar as CalendarIcon,
  CalendarDays,
  CalendarPlus,
  ChevronLeft,
  ChevronRight,
  GanttChart,
  MessageSquareHeart,
  Pencil,
  Plus,
  Star,
  Trash2,
  Users,
  X,
} from "lucide-react";
import { useBrews, useCalendar, useCalendarMutations, useRecipes } from "../api/hooks";
import type {
  BrewWindowStatus,
  CalendarEvent,
  CalendarEventType,
  CalendarTemplateApplyResponse,
  CalendarTimelineItem,
} from "../api/types";
import { useAuth } from "../context/AuthContext";
import { useI18n } from "../context/I18nContext";
import { formatDate, formatNum } from "../utils/brewing";
import { CalendarGanttView } from "../components/CalendarGanttView";
import { CalendarTemplateModal } from "../components/CalendarTemplateModal";
import { Button, Card, CardHeader, Field, Input, Modal, Select } from "../components/ui/primitives";

const KIND_BADGE: Record<CalendarTimelineItem["kind"], string> = {
  event:
    "bg-amber-100 text-amber-900 border-amber-200 dark:bg-amber-950/70 dark:text-amber-300 dark:border-amber-800",
  brew_window_open:
    "bg-emerald-50 text-emerald-900 border-emerald-300 dark:bg-emerald-950/70 dark:text-emerald-300 dark:border-emerald-800",
  brew_reminder:
    "bg-rose-100 text-rose-900 border-rose-200 dark:bg-rose-950/70 dark:text-rose-300 dark:border-rose-800",
  brew_day:
    "bg-sky-100 text-sky-900 border-sky-200 dark:bg-sky-950/70 dark:text-sky-300 dark:border-sky-800",
  brew_bottling:
    "bg-indigo-100 text-indigo-900 border-indigo-200 dark:bg-indigo-950/70 dark:text-indigo-300 dark:border-indigo-800",
  brew_ready:
    "bg-emerald-100 text-emerald-900 border-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-300 dark:border-emerald-800",
  brew_best_before:
    "bg-stone-100 text-stone-700 border-stone-300 dark:bg-stone-800 dark:text-stone-300 dark:border-stone-700",
  order_due:
    "bg-violet-100 text-violet-900 border-violet-200 dark:bg-violet-950/70 dark:text-violet-300 dark:border-violet-800",
  order_window_open:
    "bg-orange-50 text-orange-900 border-orange-300 dark:bg-orange-950/70 dark:text-orange-300 dark:border-orange-800",
  order_reminder:
    "bg-orange-100 text-orange-900 border-orange-200 dark:bg-orange-950/70 dark:text-orange-300 dark:border-orange-800",
};

function toIsoDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function subtractWeeksIso(isoDate: string, weeks: number): string | null {
  if (!isoDate) return null;
  const [y, m, d] = isoDate.split("-").map(Number);
  if (!y || !m || !d) return null;
  const dt = new Date(Date.UTC(y, m - 1, d));
  dt.setUTCDate(dt.getUTCDate() - Math.max(0, weeks) * 7);
  const yy = dt.getUTCFullYear();
  const mm = String(dt.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(dt.getUTCDate()).padStart(2, "0");
  return `${yy}-${mm}-${dd}`;
}

export function CalendarPage() {
  const { lang, dict, tr } = useI18n();
  const { isReadOnly } = useAuth();
  const { data, isLoading } = useCalendar();
  const { data: recipes = [] } = useRecipes();
  const { data: brews = [] } = useBrews();
  const calMut = useCalendarMutations();

  const [viewMode, setViewMode] = useState<"gantt" | "month">("gantt");

  const kindLabel: Record<CalendarTimelineItem["kind"], string> = {
    event: tr("Termin / Fest", "Event / Celebration"),
    brew_window_open: tr("Braufenster öffnet", "Brew Window Opens"),
    brew_reminder: tr("Spätester Brautag", "Latest Brew Day"),
    brew_day: tr("Brautag", "Brew Day"),
    brew_bottling: tr("Abfüllung", "Packaging"),
    brew_ready: tr("Trinkreif", "Ready to Drink"),
    brew_best_before: tr("Frischefenster endet", "Freshness Ends"),
    order_due: tr("Bestellung", "Order Due"),
    order_window_open: tr("Bestell-Braufenster", "Order Brew Window"),
    order_reminder: tr("Bestell-Braustart", "Order Latest Brew"),
  };

  const weekdays =
    lang === "en"
      ? ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
      : ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];

  const [cursor, setCursor] = useState(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  });
  const [selectedDateIso, setSelectedDateIso] = useState<string>(() => toIsoDate(new Date()));

  const [eventModalOpen, setEventModalOpen] = useState(false);
  const [templateModalOpen, setTemplateModalOpen] = useState(false);
  const [templateNotice, setTemplateNotice] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [manualTimingTouched, setManualTimingTouched] = useState(false);
  const [feedbackEvent, setFeedbackEvent] = useState<CalendarEvent | null>(null);

  const [form, setForm] = useState({
    title: "",
    event_type: "fest" as CalendarEventType,
    event_date: toIsoDate(new Date(Date.now() + 90 * 86400 * 1000)),
    lead_time_weeks: "12",
    shelf_life_weeks: "8",
    planned_volume_l: "20",
    is_recurring_yearly: false,
    recipe_id: "",
    brew_id: "",
    notes: "",
  });

  const [fbForm, setFbForm] = useState({
    consumed_volume_l: "",
    guests_count: "",
    feedback_rating: "",
    feedback_notes: "",
  });

  const timelineByDate = useMemo(() => {
    const map = new Map<string, CalendarTimelineItem[]>();
    for (const item of data?.timeline ?? []) {
      const list = map.get(item.date) ?? [];
      list.push(item);
      map.set(item.date, list);
    }
    return map;
  }, [data?.timeline]);

  const activeWindowRanges = useMemo(() => {
    const ranges: Array<{ start: string; end: string; status: BrewWindowStatus }> = [];
    for (const ev of data?.events ?? []) {
      if (
        ev.shelf_life_weeks > 0 &&
        ev.earliest_brew_date < ev.latest_brew_date &&
        ev.window_status !== "done" &&
        ev.window_status !== "past"
      ) {
        ranges.push({
          start: ev.earliest_brew_date,
          end: ev.latest_brew_date,
          status: ev.window_status,
        });
      }
    }
    return ranges;
  }, [data?.events]);

  const monthCells = useMemo(() => {
    const year = cursor.getFullYear();
    const month = cursor.getMonth();
    const first = new Date(year, month, 1);
    const startOffset = (first.getDay() + 6) % 7; // Monday = 0
    const daysInMonth = new Date(year, month + 1, 0).getDate();
    const cells: Array<{ date: Date | null; iso: string }> = [];
    for (let i = 0; i < startOffset; i++) cells.push({ date: null, iso: `empty-${i}` });
    for (let d = 1; d <= daysInMonth; d++) {
      const dt = new Date(year, month, d);
      cells.push({ date: dt, iso: toIsoDate(dt) });
    }
    return cells;
  }, [cursor]);

  const openNewEvent = () => {
    setEditingId(null);
    setManualTimingTouched(false);
    setForm({
      title: "",
      event_type: "fest",
      event_date: toIsoDate(new Date(Date.now() + 90 * 86400 * 1000)),
      lead_time_weeks: "12",
      shelf_life_weeks: "8",
      planned_volume_l: "20",
      is_recurring_yearly: false,
      recipe_id: "",
      brew_id: "",
      notes: "",
    });
    setEventModalOpen(true);
  };

  const openEditEvent = (ev: CalendarEvent) => {
    setEditingId(ev.id);
    setManualTimingTouched(true);
    setForm({
      title: ev.title,
      event_type: ev.event_type,
      event_date: ev.event_date,
      lead_time_weeks: String(ev.lead_time_weeks),
      shelf_life_weeks: String(ev.shelf_life_weeks ?? 8),
      planned_volume_l: String(ev.planned_volume_l),
      is_recurring_yearly: ev.is_recurring_yearly,
      recipe_id: ev.recipe_id ? String(ev.recipe_id) : "",
      brew_id: ev.brew_id ? String(ev.brew_id) : "",
      notes: ev.notes,
    });
    setEventModalOpen(true);
  };

  const openEditEventById = (eventId: number) => {
    const ev = data?.events.find((e) => e.id === eventId);
    if (ev) openEditEvent(ev);
  };

  const openFeedback = (ev: CalendarEvent) => {
    setFeedbackEvent(ev);
    setFbForm({
      consumed_volume_l: ev.consumed_volume_l !== null ? String(ev.consumed_volume_l) : "",
      guests_count: ev.guests_count !== null ? String(ev.guests_count) : "",
      feedback_rating: ev.feedback_rating !== null ? String(ev.feedback_rating) : "",
      feedback_notes: ev.feedback_notes,
    });
  };

  const handleSaveEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    const payload = {
      title: form.title.trim(),
      event_type: form.event_type,
      event_date: form.event_date,
      lead_time_weeks: Math.max(0, Number(form.lead_time_weeks) || 0),
      shelf_life_weeks: Math.max(0, Number(form.shelf_life_weeks) || 0),
      planned_volume_l: Number(form.planned_volume_l) || 20,
      is_recurring_yearly: form.is_recurring_yearly,
      recipe_id: form.recipe_id ? Number(form.recipe_id) : null,
      brew_id: form.brew_id ? Number(form.brew_id) : null,
      notes: form.notes,
    };
    if (editingId) {
      await calMut.update.mutateAsync({ id: editingId, payload });
    } else {
      await calMut.create.mutateAsync(payload);
    }
    setEventModalOpen(false);
  };

  const handleSaveFeedback = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!feedbackEvent) return;
    await calMut.update.mutateAsync({
      id: feedbackEvent.id,
      payload: {
        consumed_volume_l: fbForm.consumed_volume_l ? Number(fbForm.consumed_volume_l) : null,
        guests_count: fbForm.guests_count ? Number(fbForm.guests_count) : null,
        feedback_rating: fbForm.feedback_rating ? Number(fbForm.feedback_rating) : null,
        feedback_notes: fbForm.feedback_notes,
      },
    });
    setFeedbackEvent(null);
  };

  const previewLatest = subtractWeeksIso(form.event_date, Number(form.lead_time_weeks) || 0);
  const previewEarliest = previewLatest
    ? subtractWeeksIso(previewLatest, Number(form.shelf_life_weeks) || 0)
    : null;
  const selectedRecipe = form.recipe_id
    ? recipes.find((r) => String(r.id) === form.recipe_id) ?? null
    : null;

  const monthTitle = cursor.toLocaleDateString(lang === "en" ? "en-US" : "de-DE", {
    month: "long",
    year: "numeric",
  });
  const todayIso = toIsoDate(new Date());

  const windowStatusPill = (status: BrewWindowStatus | null) => {
    if (status === "overdue") {
      return (
        <span className="rounded-full bg-rose-100 dark:bg-rose-950/70 border border-rose-200 dark:border-rose-800 px-2 py-0.5 text-[11px] font-semibold text-rose-800 dark:text-rose-300">
          {tr("Spätester Brautag vorbei", "Past latest brew day")}
        </span>
      );
    }
    if (status === "in_window") {
      return (
        <span className="rounded-full bg-emerald-100 dark:bg-emerald-950/70 border border-emerald-200 dark:border-emerald-800 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 dark:text-emerald-300">
          {tr("Im Braufenster", "In brew window")}
        </span>
      );
    }
    if (status === "upcoming") {
      return (
        <span className="rounded-full bg-amber-100 dark:bg-amber-950/70 border border-amber-200 dark:border-amber-800 px-2 py-0.5 text-[11px] font-semibold text-amber-900 dark:text-amber-300">
          {tr("Öffnet bald", "Opens soon")}
        </span>
      );
    }
    return null;
  };

  const brewFitPill = (ev: CalendarEvent) => {
    if (!ev.brew_fit_status) return null;
    const delta = ev.brew_fit_delta_days ?? 0;
    const daysLabel = tr(delta === 1 ? "Tag" : "Tage", delta === 1 ? "day" : "days");
    if (ev.brew_fit_status === "on_track") {
      return (
        <span className="rounded-full bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 px-2 py-0.5 text-[11px] font-medium text-emerald-800 dark:text-emerald-300">
          {tr("Sud im Zeitplan", "Brew on schedule")}
        </span>
      );
    }
    if (ev.brew_fit_status === "too_early") {
      return (
        <span className="rounded-full bg-amber-50 dark:bg-amber-950/60 border border-amber-200 dark:border-amber-800 px-2 py-0.5 text-[11px] font-medium text-amber-900 dark:text-amber-300">
          {tr(
            `Früh gebraut (${delta} ${daysLabel} vor Fenster)`,
            `Brewed early (${delta} ${daysLabel} before window)`
          )}
        </span>
      );
    }
    return (
      <span className="rounded-full bg-rose-50 dark:bg-rose-950/60 border border-rose-200 dark:border-rose-800 px-2 py-0.5 text-[11px] font-medium text-rose-800 dark:text-rose-300">
        {tr(
          `Spät gebraut (${delta} ${daysLabel} nach Fenster)`,
          `Brewed late (${delta} ${daysLabel} after window)`
        )}
      </span>
    );
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-stone-900 dark:text-stone-100">
            {dict.nav.calendar}
          </h1>
          <p className="text-sm text-stone-500 dark:text-stone-400 mt-1">
            {tr(
              "Plane Braufenster für Feste und Bestellungen. Verfolge Gärung, Reifung und Frischezeiten aller Sude.",
              "Plan brew windows for events and orders. Track fermentation, maturation, and freshness windows for all brews."
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="inline-flex rounded-xl border border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900 p-1 text-xs">
            <button
              type="button"
              onClick={() => setViewMode("gantt")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition-colors cursor-pointer ${
                viewMode === "gantt"
                  ? "bg-[var(--bk-primary)] text-[var(--bk-primary-fg)] shadow-xs"
                  : "text-stone-600 dark:text-stone-400 hover:bg-stone-100 dark:hover:bg-stone-800"
              }`}
            >
              <GanttChart className="h-3.5 w-3.5" />
              {tr("Zeitstrahl", "Timeline")}
            </button>
            <button
              type="button"
              onClick={() => setViewMode("month")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition-colors cursor-pointer ${
                viewMode === "month"
                  ? "bg-[var(--bk-primary)] text-[var(--bk-primary-fg)] shadow-xs"
                  : "text-stone-600 dark:text-stone-400 hover:bg-stone-100 dark:hover:bg-stone-800"
              }`}
            >
              <CalendarDays className="h-3.5 w-3.5" />
              {tr("Monatskalender", "Monthly")}
            </button>
          </div>
          {!isReadOnly && (
            <>
              <Button variant="secondary" onClick={() => setTemplateModalOpen(true)}>
                <CalendarPlus className="h-4 w-4" />{" "}
                {tr("Bierkalender-Vorlage", "Beer Calendar Template")}
              </Button>
              <Button onClick={openNewEvent}>
                <Plus className="h-4 w-4" /> {tr("Termin eintragen", "Add Event")}
              </Button>
            </>
          )}
        </div>
      </div>

      {templateNotice && (
        <div className="flex items-center justify-between gap-3 rounded-xl border border-emerald-200 dark:border-emerald-800 bg-emerald-50/70 dark:bg-emerald-950/35 px-4 py-2.5 text-sm text-emerald-900 dark:text-emerald-200">
          <span>{templateNotice}</span>
          <button
            type="button"
            onClick={() => setTemplateNotice(null)}
            aria-label={dict.common.close}
            className="rounded-lg p-1 text-emerald-700 hover:bg-emerald-100 dark:text-emerald-300 dark:hover:bg-emerald-900/60 cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Active Brew Reminders */}
      {data && data.active_reminders.length > 0 && (
        <Card className="border-amber-300 dark:border-amber-800 bg-amber-50/60 dark:bg-amber-950/25">
          <div className="p-4 space-y-2.5">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-900 dark:text-amber-300">
              <Bell className="h-4 w-4" />
              {tr("Aktive Braufenster und Erinnerungen", "Active Brew Windows and Reminders")} (
              {data.active_reminders.length})
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {data.active_reminders.map((rem) => {
                const remTitle = lang === "en" ? rem.title_en || rem.title : rem.title;
                const remSub = lang === "en" ? rem.subtitle_en || rem.subtitle : rem.subtitle;
                const hasRange =
                  rem.earliest_brew_date &&
                  rem.latest_brew_date &&
                  rem.earliest_brew_date !== rem.latest_brew_date;
                const borderColor =
                  rem.window_status === "overdue"
                    ? "border-rose-300 dark:border-rose-800"
                    : rem.window_status === "in_window"
                      ? "border-emerald-300 dark:border-emerald-800"
                      : "border-amber-200 dark:border-amber-800/80";
                return (
                  <div
                    key={rem.id}
                    className={`flex items-center justify-between gap-3 rounded-xl border ${borderColor} bg-white dark:bg-stone-900 px-3.5 py-2.5 text-sm`}
                  >
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-semibold text-stone-900 dark:text-stone-100 truncate">
                          {remTitle}
                        </span>
                        {windowStatusPill(rem.window_status)}
                      </div>
                      <div className="text-xs text-stone-500 dark:text-stone-400">
                        {hasRange ? (
                          <>
                            {tr("Braufenster:", "Brew window:")}{" "}
                            <strong>
                              {formatDate(rem.earliest_brew_date!)} – {formatDate(rem.latest_brew_date!)}
                            </strong>{" "}
                            ·{" "}
                          </>
                        ) : (
                          <>
                            {tr("Braustart:", "Brew start:")}{" "}
                            <strong>{formatDate(rem.date)}</strong> ·{" "}
                          </>
                        )}
                        {remSub}
                      </div>
                    </div>
                    {rem.link_path && (
                      <Link
                        to={rem.link_path}
                        className="shrink-0 rounded-lg bg-[var(--bk-primary)] px-2.5 py-1.5 text-xs font-medium text-[var(--bk-primary-fg)] hover:opacity-90"
                      >
                        {tr("Öffnen", "Open")}
                      </Link>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </Card>
      )}

      {/* Main Calendar Visualization: Gantt Timeline (Default) or Monthly Grid */}
      {viewMode === "gantt" ? (
        <CalendarGanttView
          tracks={data?.tracks ?? []}
          onEditEvent={openEditEventById}
          isReadOnly={isReadOnly}
        />
      ) : (
        <Card>
          <CardHeader
            title={monthTitle}
            subtitle={tr(
              "Tagesansicht für Sude, Termine, Braufenster und Bestellungen.",
              "Daily view of brews, events, brew windows, and orders."
            )}
            action={
              <div className="flex items-center gap-1.5">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setCursor(new Date(cursor.getFullYear(), cursor.getMonth() - 1, 1))}
                >
                  <ChevronLeft className="h-4 w-4" />
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    const now = new Date();
                    setCursor(new Date(now.getFullYear(), now.getMonth(), 1));
                  }}
                >
                  {tr("Heute", "Today")}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setCursor(new Date(cursor.getFullYear(), cursor.getMonth() + 1, 1))}
                >
                  <ChevronRight className="h-4 w-4" />
                </Button>
              </div>
            }
          />

          {/* Legend */}
          <div className="flex flex-wrap gap-2 border-b border-stone-100 dark:border-stone-800 px-5 py-2.5 text-[11px]">
            {(Object.keys(KIND_BADGE) as CalendarTimelineItem["kind"][]).map((k) => (
              <span key={k} className={`rounded-full border px-2.5 py-0.5 font-medium ${KIND_BADGE[k]}`}>
                {kindLabel[k]}
              </span>
            ))}
          </div>

          <div className="p-3 sm:p-4 space-y-3">
            <div className="grid grid-cols-7 gap-1 sm:gap-1.5 text-center text-[11px] sm:text-xs font-semibold text-stone-500 dark:text-stone-400">
              {weekdays.map((w) => (
                <div key={w} className="py-1">
                  {w}
                </div>
              ))}
            </div>
            <div className="grid grid-cols-7 gap-1 sm:gap-1.5">
              {monthCells.map((cell) => {
                if (!cell.date) {
                  return (
                    <div
                      key={cell.iso}
                      className="min-h-12 sm:min-h-24 rounded-lg bg-stone-50/40 dark:bg-stone-950/30"
                    />
                  );
                }
                const items = timelineByDate.get(cell.iso) ?? [];
                const isToday = cell.iso === todayIso;
                const isSelected = cell.iso === selectedDateIso;
                const inAnyBrewWindow = activeWindowRanges.some(
                  (r) => cell.iso >= r.start && cell.iso <= r.end
                );
                return (
                  <div
                    key={cell.iso}
                    role="button"
                    tabIndex={0}
                    onClick={() => setSelectedDateIso(cell.iso)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setSelectedDateIso(cell.iso);
                      }
                    }}
                    className={`min-h-12 sm:min-h-24 rounded-lg border p-1 sm:p-1.5 flex flex-col gap-1 cursor-pointer sm:cursor-default transition-colors ${
                      isSelected
                        ? "ring-2 ring-[var(--bk-primary)] sm:ring-0"
                        : ""
                    } ${
                      isToday
                        ? "border-amber-500 bg-amber-50/40 dark:bg-amber-950/20"
                        : inAnyBrewWindow
                          ? "border-emerald-200/80 dark:border-emerald-900/70 bg-emerald-50/35 dark:bg-emerald-950/15"
                          : "border-stone-200/80 dark:border-stone-800 bg-white dark:bg-stone-950/60"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span
                        className={`text-[11px] font-bold tabular-nums ${
                          isToday
                            ? "text-amber-700 dark:text-amber-400"
                            : "text-stone-500 dark:text-stone-400"
                        }`}
                      >
                        {cell.date.getDate()}
                      </span>
                      {inAnyBrewWindow && (
                        <span
                          className="h-1.5 w-1.5 rounded-full bg-emerald-500"
                          title={tr("Tag im offenen Braufenster", "Day inside open brew window")}
                        />
                      )}
                    </div>

                    {/* Compact dot indicators on narrow mobile screens */}
                    {items.length > 0 && (
                      <div className="flex sm:hidden flex-wrap items-center gap-0.5 pt-0.5">
                        {items.slice(0, 4).map((it) => (
                          <span
                            key={it.id}
                            className={`h-1.5 w-1.5 rounded-full ${
                              it.kind === "event"
                                ? "bg-amber-500"
                                : it.kind === "brew_reminder" || it.kind === "order_reminder"
                                  ? "bg-rose-500"
                                  : it.kind === "brew_day"
                                    ? "bg-sky-500"
                                    : it.kind === "brew_bottling"
                                      ? "bg-indigo-500"
                                      : it.kind === "order_due"
                                        ? "bg-violet-500"
                                        : "bg-emerald-500"
                            }`}
                          />
                        ))}
                        {items.length > 4 && (
                          <span className="text-[9px] font-bold text-stone-400 leading-none">
                            +{items.length - 4}
                          </span>
                        )}
                      </div>
                    )}

                    {/* Full event chips on wider screens */}
                    <div className="hidden sm:block space-y-1">
                      {items.map((it) => {
                        const badge = KIND_BADGE[it.kind];
                        const itTitle = lang === "en" ? it.title_en || it.title : it.title;
                        const itSub = lang === "en" ? it.subtitle_en || it.subtitle : it.subtitle;
                        const chip = (
                          <div
                            className={`truncate rounded border px-1.5 py-0.5 text-[10px] font-medium ${badge}`}
                            title={`${itTitle}${itSub ? ` (${itSub})` : ""}`}
                          >
                            {itTitle}
                          </div>
                        );
                        return it.link_path ? (
                          <Link key={it.id} to={it.link_path} className="block hover:opacity-85">
                            {chip}
                          </Link>
                        ) : (
                          <div key={it.id}>{chip}</div>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Mobile Selected Day Agenda */}
            {(() => {
              const dayItems = timelineByDate.get(selectedDateIso) ?? [];
              return (
                <div className="sm:hidden rounded-xl border border-stone-200 dark:border-stone-800 bg-stone-50/70 dark:bg-stone-950/60 p-3 space-y-2">
                  <div className="flex items-center justify-between text-xs font-bold text-stone-800 dark:text-stone-200">
                    <span>{formatDate(selectedDateIso)}</span>
                    <span className="text-[11px] font-medium text-stone-500">
                      {dayItems.length}{" "}
                      {dayItems.length === 1
                        ? tr("Eintrag", "entry")
                        : tr("Einträge", "entries")}
                    </span>
                  </div>
                  {dayItems.length === 0 ? (
                    <p className="text-xs text-stone-400">
                      {tr(
                        "Keine Termine an diesem Tag. Tippe auf einen markierten Tag im Kalender.",
                        "No entries on this day. Tap a marked date in the calendar."
                      )}
                    </p>
                  ) : (
                    <div className="space-y-1.5">
                      {dayItems.map((it) => {
                        const itTitle = lang === "en" ? it.title_en || it.title : it.title;
                        const itSub = lang === "en" ? it.subtitle_en || it.subtitle : it.subtitle;
                        const content = (
                          <div className="flex items-center justify-between gap-2 rounded-lg border border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900 px-3 py-2 text-xs">
                            <div className="min-w-0">
                              <span
                                className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-medium ${KIND_BADGE[it.kind]}`}
                              >
                                {kindLabel[it.kind]}
                              </span>
                              <div className="mt-1 font-semibold text-stone-900 dark:text-stone-100">
                                {itTitle}
                              </div>
                              {itSub && (
                                <div className="text-[11px] text-stone-500 dark:text-stone-400">
                                  {itSub}
                                </div>
                              )}
                            </div>
                          </div>
                        );
                        return it.link_path ? (
                          <Link key={it.id} to={it.link_path} className="block hover:opacity-90">
                            {content}
                          </Link>
                        ) : (
                          <div key={it.id}>{content}</div>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })()}
          </div>
        </Card>
      )}

      {/* Events, Brew Windows, Consumption & Feedback */}
      <Card>
        <CardHeader
          title={tr("Geplante und vergangene Termine", "Planned and Past Events")}
          subtitle={tr(
            "Jeder Termin berechnet dein Braufenster aus Mindestvorlauf und Frischefenster. Danach erfasst du Verbrauch und Feedback.",
            "Each event calculates your brew window from lead time and freshness window. After the event, record consumption and feedback."
          )}
        />
        {isLoading ? (
          <div className="p-8 text-center text-sm text-stone-500">
            {tr("Lade Kalender...", "Loading calendar...")}
          </div>
        ) : (data?.events.length ?? 0) === 0 ? (
          <div className="p-8 text-center space-y-3">
            <div className="text-sm text-stone-400">
              {tr(
                "Noch keine Feste oder Verkostungen eingetragen.",
                "No events or tastings scheduled yet."
              )}
            </div>
            {!isReadOnly && (
              <div>
                <Button size="sm" variant="secondary" onClick={() => setTemplateModalOpen(true)}>
                  <CalendarPlus className="h-4 w-4" />{" "}
                  {tr("Bayerischen Bierkalender laden", "Load Bavarian Beer Calendar")}
                </Button>
              </div>
            )}
          </div>
        ) : (
          <div className="divide-y divide-stone-100 dark:divide-stone-800">
            {data!.events.map((ev) => {
              const hasWindow =
                ev.shelf_life_weeks > 0 && ev.earliest_brew_date !== ev.latest_brew_date;
              const leadUnit = tr(
                ev.lead_time_weeks === 1 ? "Woche" : "Wochen",
                ev.lead_time_weeks === 1 ? "week" : "weeks"
              );
              const shelfUnit = tr(
                ev.shelf_life_weeks === 1 ? "Woche" : "Wochen",
                ev.shelf_life_weeks === 1 ? "week" : "weeks"
              );
              return (
                <div
                  key={ev.id}
                  className="flex flex-wrap items-center justify-between gap-4 px-5 py-4 hover:bg-stone-50/50 dark:hover:bg-stone-800/30"
                >
                  <div className="space-y-1 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 dark:bg-amber-950/70 px-2.5 py-0.5 text-[11px] font-semibold text-amber-900 dark:text-amber-300">
                        <CalendarIcon className="h-3 w-3" /> {formatDate(ev.event_date)}
                      </span>
                      <span className="rounded bg-stone-100 dark:bg-stone-800 px-2 py-0.5 text-[11px] font-medium text-stone-600 dark:text-stone-300">
                        {dict.eventType[ev.event_type]}
                      </span>
                      {hasWindow ? (
                        <span className="rounded-full bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 px-2 py-0.5 text-[11px] font-medium text-emerald-800 dark:text-emerald-300">
                          {tr(
                            `Braufenster: ${formatDate(ev.earliest_brew_date)} – ${formatDate(ev.latest_brew_date)}`,
                            `Brew window: ${formatDate(ev.earliest_brew_date)} – ${formatDate(ev.latest_brew_date)}`
                          )}
                        </span>
                      ) : (
                        ev.lead_time_weeks > 0 && (
                          <span className="rounded-full bg-rose-50 dark:bg-rose-950/60 border border-rose-200 dark:border-rose-800 px-2 py-0.5 text-[11px] font-medium text-rose-800 dark:text-rose-300">
                            {tr(
                              `Spätestens brauen: ${formatDate(ev.latest_brew_date)}`,
                              `Brew by: ${formatDate(ev.latest_brew_date)}`
                            )}
                          </span>
                        )
                      )}
                      {windowStatusPill(ev.window_status)}
                      {brewFitPill(ev)}
                      {ev.is_recurring_yearly && (
                        <span className="text-[11px] text-stone-400">
                          {tr("Jährlich", "Yearly")}
                        </span>
                      )}
                    </div>
                    <div className="text-base font-bold text-stone-900 dark:text-stone-100">
                      {ev.title}
                    </div>
                    <div className="flex flex-wrap items-center gap-3 text-xs text-stone-500 dark:text-stone-400">
                      <span>
                        {tr("Geplant:", "Planned:")} {formatNum(ev.planned_volume_l, 0)} L
                      </span>
                      <span>
                        {tr(
                          `Vorlauf: ${ev.lead_time_weeks} ${leadUnit}`,
                          `Lead time: ${ev.lead_time_weeks} ${leadUnit}`
                        )}
                      </span>
                      {ev.shelf_life_weeks > 0 && (
                        <span>
                          {tr(
                            `Frischefenster: ${ev.shelf_life_weeks} ${shelfUnit}`,
                            `Freshness: ${ev.shelf_life_weeks} ${shelfUnit}`
                          )}
                        </span>
                      )}
                      {ev.recipe_name && (
                        <span>
                          {tr("Rezept:", "Recipe:")} {ev.recipe_name}
                        </span>
                      )}
                      {ev.brew_name && (
                        <Link
                          to={`/sude/${ev.brew_id}`}
                          className="text-amber-700 dark:text-amber-400 font-medium hover:underline"
                        >
                          {tr(`Sud #${ev.brew_number}`, `Brew #${ev.brew_number}`)} {ev.brew_name}
                        </Link>
                      )}
                      {ev.consumed_volume_l !== null && (
                        <span className="font-semibold text-emerald-700 dark:text-emerald-400">
                          {tr("Verbrauch:", "Consumed:")} {formatNum(ev.consumed_volume_l, 1)} L
                        </span>
                      )}
                      {ev.guests_count !== null && (
                        <span className="inline-flex items-center gap-1">
                          <Users className="h-3 w-3" /> {ev.guests_count} {tr("Gäste", "Guests")}
                        </span>
                      )}
                      {ev.feedback_rating !== null && (
                        <span className="inline-flex items-center gap-0.5 font-semibold text-amber-600 dark:text-amber-400">
                          <Star className="h-3.5 w-3.5 fill-amber-500" /> {ev.feedback_rating}/5
                        </span>
                      )}
                    </div>
                    {ev.notes && (
                      <p className="text-xs text-stone-600 dark:text-stone-400 mt-1">
                        {ev.notes}
                      </p>
                    )}
                    {ev.feedback_notes && (
                      <p className="text-xs italic text-stone-600 dark:text-stone-300 mt-1">
                        „{ev.feedback_notes}“
                      </p>
                    )}
                  </div>

                  {!isReadOnly && (
                    <div className="flex items-center gap-1.5">
                      <Button size="sm" variant="secondary" onClick={() => openFeedback(ev)}>
                        <MessageSquareHeart className="h-3.5 w-3.5 text-amber-600" />{" "}
                        {tr("Verbrauch & Feedback", "Consumption & Feedback")}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => openEditEvent(ev)}>
                        <Pencil className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                          if (
                            window.confirm(
                              tr(
                                `Termin „${ev.title}“ wirklich löschen?`,
                                `Delete event "${ev.title}"?`
                              )
                            )
                          ) {
                            calMut.remove.mutate(ev.id);
                          }
                        }}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-rose-600" />
                      </Button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Card>

      {/* Modal: Beer Calendar Template */}
      <CalendarTemplateModal
        open={templateModalOpen}
        recipes={recipes}
        onClose={() => setTemplateModalOpen(false)}
        onApplied={(res: CalendarTemplateApplyResponse, templateName: string) => {
          const createdLabel = tr(
            res.created_count === 1 ? "Termin" : "Termine",
            res.created_count === 1 ? "event" : "events"
          );
          const skippedPart =
            res.skipped_count > 0
              ? tr(
                  ` (${res.skipped_count} bereits vorhanden)`,
                  ` (${res.skipped_count} already existed)`
                )
              : "";
          setTemplateNotice(
            tr(
              `${res.created_count} ${createdLabel} aus „${templateName}“ für ${res.year} eingetragen${skippedPart}.`,
              `Added ${res.created_count} ${createdLabel} from "${templateName}" for ${res.year}${skippedPart}.`
            )
          );
        }}
      />

      {/* Modal: Create / Edit Event */}
      <Modal
        open={eventModalOpen}
        title={
          editingId
            ? tr("Termin bearbeiten", "Edit Event")
            : tr("Neuer Termin im Braukalender", "New Calendar Event")
        }
        onClose={() => setEventModalOpen(false)}
      >
        <form onSubmit={handleSaveEvent} className="space-y-3.5">
          <Field label={tr("Bezeichnung *", "Title *")}>
            <Input
              required
              placeholder={tr(
                "Zum Beispiel Starkbierverkostung, Sommerfest, Oktoberfest",
                "For example Bock Tasting, Summer Party, Oktoberfest"
              )}
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
            />
          </Field>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={tr("Art", "Type")}>
              <Select
                value={form.event_type}
                onChange={(e) => setForm({ ...form, event_type: e.target.value as CalendarEventType })}
              >
                {Object.entries(dict.eventType).map(([k, lbl]) => (
                  <option key={k} value={k}>
                    {lbl}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={tr("Datum der Veranstaltung *", "Event Date *")}>
              <Input
                type="date"
                required
                value={form.event_date}
                onChange={(e) => setForm({ ...form, event_date: e.target.value })}
              />
            </Field>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field
              label={tr("Mindestvorlauf (Wochen)", "Lead Time (Weeks)")}
              hint={tr("Spätester Brautag", "Latest brew day")}
            >
              <Input
                type="number"
                min={0}
                max={52}
                value={form.lead_time_weeks}
                onChange={(e) => {
                  setManualTimingTouched(true);
                  setForm({ ...form, lead_time_weeks: e.target.value });
                }}
              />
            </Field>
            <Field
              label={tr("Frischefenster (Wochen)", "Freshness (Weeks)")}
              hint={tr("Frühester Brautag", "Earliest brew day")}
            >
              <Input
                type="number"
                min={0}
                max={260}
                value={form.shelf_life_weeks}
                onChange={(e) => {
                  setManualTimingTouched(true);
                  setForm({ ...form, shelf_life_weeks: e.target.value });
                }}
              />
            </Field>
            <Field label={tr("Geplante Menge (L)", "Planned Volume (L)")}>
              <Input
                type="number"
                step="1"
                value={form.planned_volume_l}
                onChange={(e) => setForm({ ...form, planned_volume_l: e.target.value })}
              />
            </Field>
          </div>

          {/* Style presets (lead time + freshness window) */}
          <div className="space-y-1">
            <div className="text-[11px] font-medium text-stone-500 dark:text-stone-400">
              {tr("Bierstil-Vorlagen (Vorlauf / Frischefenster):", "Style presets (lead time / freshness):")}
            </div>
            <div className="flex flex-wrap gap-1.5 text-[11px]">
              {[
                [tr("Ale / IPA (5 / 6 Wochen)", "Ale / IPA (5 / 6 weeks)"), "5", "6"],
                [tr("Weizen (4 / 8 Wochen)", "Wheat (4 / 8 weeks)"), "4", "8"],
                [tr("Pils / Helles (8 / 14 Wochen)", "Pilsner / Helles (8 / 14 weeks)"), "8", "14"],
                [tr("Märzen / Festbier (12 / 16 Wochen)", "Märzen / Festbier (12 / 16 weeks)"), "12", "16"],
                [tr("Starkbier / Bock (16 / 26 Wochen)", "Strong Beer / Bock (16 / 26 weeks)"), "16", "26"],
              ].map(([lbl, lead, shelf]) => (
                <button
                  key={lbl}
                  type="button"
                  onClick={() => {
                    setManualTimingTouched(true);
                    setForm({ ...form, lead_time_weeks: lead, shelf_life_weeks: shelf });
                  }}
                  className="rounded-full border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800 px-2.5 py-0.5 text-stone-600 dark:text-stone-300 hover:border-amber-400 cursor-pointer"
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>

          {/* Live Brew Window Preview */}
          {previewLatest && (
            <div className="rounded-xl border border-emerald-200/80 dark:border-emerald-800/80 bg-emerald-50/60 dark:bg-emerald-950/30 px-3.5 py-2.5 text-xs text-emerald-950 dark:text-emerald-100">
              {previewEarliest && previewEarliest !== previewLatest ? (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>
                    {tr("Braufenster:", "Brew window:")}{" "}
                    <strong>
                      {formatDate(previewEarliest)} – {formatDate(previewLatest)}
                    </strong>
                  </span>
                  <span className="text-emerald-700 dark:text-emerald-300">
                    {tr("Termin:", "Event:")} {formatDate(form.event_date)}
                  </span>
                </div>
              ) : (
                <div>
                  {tr("Spätester Brautag:", "Latest brew day:")}{" "}
                  <strong>{formatDate(previewLatest)}</strong>
                </div>
              )}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={tr("Geplantes Rezept", "Planned Recipe")}>
              <Select
                value={form.recipe_id}
                onChange={(e) => {
                  const nextId = e.target.value;
                  const rec = recipes.find((r) => String(r.id) === nextId);
                  if (rec && !editingId && !manualTimingTouched) {
                    setForm({
                      ...form,
                      recipe_id: nextId,
                      lead_time_weeks: String(rec.recommended_lead_time_weeks),
                      shelf_life_weeks: String(rec.shelf_life_weeks),
                    });
                  } else {
                    setForm({ ...form, recipe_id: nextId });
                  }
                }}
              >
                <option value="">{tr("Noch kein Rezept", "No recipe yet")}</option>
                {recipes.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={tr("Verknüpfter Sud", "Linked Brew")}>
              <Select
                value={form.brew_id}
                onChange={(e) => setForm({ ...form, brew_id: e.target.value })}
              >
                <option value="">{tr("Noch kein Sud", "No brew yet")}</option>
                {brews.map((b) => (
                  <option key={b.id} value={b.id}>
                    #{b.brew_number} {b.name}
                  </option>
                ))}
              </Select>
            </Field>
          </div>

          {selectedRecipe && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-sky-200 dark:border-sky-800 bg-sky-50/70 dark:bg-sky-950/40 px-3 py-2 text-xs text-sky-900 dark:text-sky-200">
              <span>
                {tr(
                  `Rezept-Richtwert: ${selectedRecipe.recommended_lead_time_weeks} Wochen Vorlauf, ${selectedRecipe.shelf_life_weeks} Wochen Frischefenster.`,
                  `Recipe guideline: ${selectedRecipe.recommended_lead_time_weeks} weeks lead time, ${selectedRecipe.shelf_life_weeks} weeks freshness window.`
                )}
              </span>
              <button
                type="button"
                onClick={() => {
                  setManualTimingTouched(true);
                  setForm({
                    ...form,
                    lead_time_weeks: String(selectedRecipe.recommended_lead_time_weeks),
                    shelf_life_weeks: String(selectedRecipe.shelf_life_weeks),
                  });
                }}
                className="rounded-md border border-sky-300 dark:border-sky-700 bg-white dark:bg-stone-900 px-2 py-0.5 text-[11px] font-semibold text-sky-800 dark:text-sky-300 hover:bg-sky-100 dark:hover:bg-sky-900/60 cursor-pointer"
              >
                {tr("Übernehmen", "Apply")}
              </button>
            </div>
          )}

          <Field label={tr("Notizen", "Notes")}>
            <Input
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
            />
          </Field>
          <label className="flex items-center gap-2 text-xs text-stone-700 dark:text-stone-300">
            <input
              type="checkbox"
              checked={form.is_recurring_yearly}
              onChange={(e) => setForm({ ...form, is_recurring_yearly: e.target.checked })}
            />
            {tr(
              "Jährlich wiederkehrende Veranstaltung",
              "Recurring annual event"
            )}
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setEventModalOpen(false)}>
              {dict.common.cancel}
            </Button>
            <Button type="submit">{dict.common.save}</Button>
          </div>
        </form>
      </Modal>

      {/* Modal: Log Consumption & Feedback */}
      <Modal
        open={Boolean(feedbackEvent)}
        title={`${tr("Verbrauch & Feedback", "Consumption & Feedback")} (${feedbackEvent?.title ?? ""})`}
        onClose={() => setFeedbackEvent(null)}
      >
        <form onSubmit={handleSaveFeedback} className="space-y-3.5">
          <div className="grid grid-cols-3 gap-3">
            <Field label={tr("Verbrauch (Liter)", "Consumed (Liters)")}>
              <Input
                type="number"
                step="0.5"
                placeholder={tr("Zum Beispiel 18.5", "For example 18.5")}
                value={fbForm.consumed_volume_l}
                onChange={(e) => setFbForm({ ...fbForm, consumed_volume_l: e.target.value })}
              />
            </Field>
            <Field label={tr("Gäste (geschätzt)", "Guests (estimated)")}>
              <Input
                type="number"
                placeholder={tr("Zum Beispiel 15", "For example 15")}
                value={fbForm.guests_count}
                onChange={(e) => setFbForm({ ...fbForm, guests_count: e.target.value })}
              />
            </Field>
            <Field label={tr("Bewertung (1–5)", "Rating (1–5)")}>
              <Select
                value={fbForm.feedback_rating}
                onChange={(e) => setFbForm({ ...fbForm, feedback_rating: e.target.value })}
              >
                <option value="">–</option>
                <option value="5">★★★★★ (5)</option>
                <option value="4">★★★★☆ (4)</option>
                <option value="3">★★★☆☆ (3)</option>
                <option value="2">★★☆☆☆ (2)</option>
                <option value="1">★☆☆☆☆ (1)</option>
              </Select>
            </Field>
          </div>
          <Field
            label={tr(
              "Gäste-Feedback und Erkenntnisse",
              "Guest Feedback and Takeaways"
            )}
          >
            <textarea
              rows={4}
              value={fbForm.feedback_notes}
              onChange={(e) => setFbForm({ ...fbForm, feedback_notes: e.target.value })}
              placeholder={tr(
                "Wie kam das Bier an? Hat die Menge gereicht? Was passt du beim nächsten Sud an?",
                "How did guests receive the beer? Was the volume enough? What will you change on the next brew?"
              )}
              className="w-full rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-950 p-3 text-sm text-stone-900 dark:text-stone-100 focus:border-amber-500 focus:outline-none"
            />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setFeedbackEvent(null)}>
              {dict.common.cancel}
            </Button>
            <Button type="submit">{dict.common.save}</Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
