import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Calendar as CalendarIcon,
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
  FlaskConical,
  Pencil,
  ShoppingBag,
} from "lucide-react";
import type {
  BrewFitStatus,
  BrewWindowStatus,
  CalendarTrackItem,
  CalendarTrackMilestone,
  CalendarTrackSegment,
} from "../api/types";
import { useI18n } from "../context/I18nContext";
import { formatDate, formatNum } from "../utils/brewing";
import { Button, Card, CardHeader } from "./ui/primitives";

type ZoomMonths = 3 | 6 | 12;

interface CalendarGanttViewProps {
  tracks: CalendarTrackItem[];
  onEditEvent?: (eventId: number) => void;
  isReadOnly?: boolean;
}

const MS_PER_DAY = 86_400_000;

function parseIsoUtc(iso: string): number {
  const [y, m, d] = iso.split("-").map(Number);
  return Date.UTC(y, (m || 1) - 1, d || 1);
}

function todayUtc(): number {
  const now = new Date();
  return Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
}

function monthStartUtc(year: number, monthIndex: number): number {
  return Date.UTC(year, monthIndex, 1);
}

function addMonths(base: { year: number; month: number }, delta: number): { year: number; month: number } {
  const d = new Date(Date.UTC(base.year, base.month + delta, 1));
  return { year: d.getUTCFullYear(), month: d.getUTCMonth() };
}

function segmentClass(
  seg: CalendarTrackSegment,
  windowStatus: BrewWindowStatus | null
): string {
  switch (seg.kind) {
    case "brew_window":
      if (windowStatus === "overdue") {
        return "bg-rose-500/80 dark:bg-rose-600/80 text-white border border-rose-600/60 dark:border-rose-400/50";
      }
      if (windowStatus === "in_window") {
        return "bg-emerald-500/90 dark:bg-emerald-600/85 text-white border border-emerald-600/60 dark:border-emerald-400/50";
      }
      if (windowStatus === "upcoming") {
        return "bg-amber-400/90 dark:bg-amber-500/85 text-stone-950 border border-amber-500/60 dark:border-amber-400/50";
      }
      if (windowStatus === "done" || windowStatus === "past") {
        return "bg-stone-300/75 dark:bg-stone-700/70 text-stone-700 dark:text-stone-300 border border-stone-400/50 dark:border-stone-600";
      }
      return "bg-amber-200/90 dark:bg-amber-900/70 text-amber-950 dark:text-amber-200 border border-amber-400/70 dark:border-amber-700";
    case "lead_time":
      return "bg-stone-200/85 dark:bg-stone-800/80 text-stone-700 dark:text-stone-300 border border-dashed border-stone-400/80 dark:border-stone-600";
    case "fermentation":
      return "bg-sky-500/85 dark:bg-sky-600/80 text-white border border-sky-600/50 dark:border-sky-400/40";
    case "maturation":
      return "bg-indigo-500/85 dark:bg-indigo-600/80 text-white border border-indigo-600/50 dark:border-indigo-400/40";
    case "freshness":
      return "bg-emerald-100/90 dark:bg-emerald-950/70 text-emerald-900 dark:text-emerald-200 border border-emerald-400/70 dark:border-emerald-700";
  }
}

function linkedBrewDotClass(fit: BrewFitStatus | null): string {
  if (fit === "too_early") {
    return "bg-amber-500 ring-white dark:ring-stone-950";
  }
  if (fit === "too_late") {
    return "bg-rose-600 ring-white dark:ring-stone-950";
  }
  return "bg-emerald-600 ring-white dark:ring-stone-950";
}

function milestoneClass(ms: CalendarTrackMilestone, fit: BrewFitStatus | null): string {
  switch (ms.kind) {
    case "event":
      return "h-3 w-3 rotate-45 bg-amber-500 border-2 border-white dark:border-stone-950 shadow-xs";
    case "order_due":
      return "h-3 w-3 rotate-45 bg-violet-600 border-2 border-white dark:border-stone-950 shadow-xs";
    case "linked_brew":
      return `h-3.5 w-3.5 rounded-full ring-2 shadow-xs ${linkedBrewDotClass(fit)}`;
    case "brew_day":
      return "h-2.5 w-2.5 rounded-full bg-sky-600 ring-2 ring-white dark:ring-stone-950";
    case "bottling":
      return "h-2.5 w-2.5 rounded-full bg-indigo-600 ring-2 ring-white dark:ring-stone-950";
    case "ready":
      return "h-2.5 w-2.5 rounded-full bg-emerald-600 ring-2 ring-white dark:ring-stone-950";
    case "best_before":
      return "h-2.5 w-2.5 rounded-full bg-stone-500 ring-2 ring-white dark:ring-stone-950";
  }
}

export function CalendarGanttView({
  tracks,
  onEditEvent,
  isReadOnly = false,
}: CalendarGanttViewProps) {
  const { lang, tr } = useI18n();
  const locale = lang === "en" ? "en-US" : "de-DE";

  const [zoomMonths, setZoomMonths] = useState<ZoomMonths>(6);
  const [startMonth, setStartMonth] = useState(() => {
    const now = new Date();
    return addMonths({ year: now.getFullYear(), month: now.getMonth() }, -1);
  });

  const [showEvents, setShowEvents] = useState(true);
  const [showBrews, setShowBrews] = useState(true);
  const [showOrders, setShowOrders] = useState(true);
  const [hidePast, setHidePast] = useState(true);

  const hasOrderTracks = useMemo(() => tracks.some((t) => t.track_type === "order"), [tracks]);
  const nowDayUtc = useMemo(() => todayUtc(), []);

  const rangeStartUtc = useMemo(
    () => monthStartUtc(startMonth.year, startMonth.month),
    [startMonth]
  );
  const endMonth = useMemo(() => addMonths(startMonth, zoomMonths), [startMonth, zoomMonths]);
  const rangeEndUtc = useMemo(() => monthStartUtc(endMonth.year, endMonth.month), [endMonth]);
  const totalDays = Math.max(1, (rangeEndUtc - rangeStartUtc) / MS_PER_DAY);

  const monthColumns = useMemo(() => {
    const cols: Array<{ key: string; label: string; leftPct: number; widthPct: number }> = [];
    for (let i = 0; i < zoomMonths; i++) {
      const m = addMonths(startMonth, i);
      const next = addMonths(startMonth, i + 1);
      const mStart = monthStartUtc(m.year, m.month);
      const mEnd = monthStartUtc(next.year, next.month);
      const days = (mEnd - mStart) / MS_PER_DAY;
      const dt = new Date(mStart);
      const label = dt.toLocaleDateString(locale, {
        month: zoomMonths === 12 ? "short" : "short",
        year: i === 0 || m.month === 0 ? "2-digit" : undefined,
        timeZone: "UTC",
      });
      cols.push({
        key: `${m.year}-${m.month}`,
        label,
        leftPct: ((mStart - rangeStartUtc) / MS_PER_DAY / totalDays) * 100,
        widthPct: (days / totalDays) * 100,
      });
    }
    return cols;
  }, [startMonth, zoomMonths, locale, rangeStartUtc, totalDays]);

  const todayPct = useMemo(() => {
    if (nowDayUtc < rangeStartUtc || nowDayUtc > rangeEndUtc) return null;
    return ((nowDayUtc - rangeStartUtc) / MS_PER_DAY / totalDays) * 100;
  }, [nowDayUtc, rangeStartUtc, rangeEndUtc, totalDays]);

  const { visibleTracks, hiddenPastCount } = useMemo(() => {
    let pastSkipped = 0;
    const list: CalendarTrackItem[] = [];
    for (const t of tracks) {
      if (t.track_type === "event" && !showEvents) continue;
      if (t.track_type === "brew" && !showBrews) continue;
      if (t.track_type === "order" && !showOrders) continue;

      const tStart = parseIsoUtc(t.start_date);
      const tEnd = parseIsoUtc(t.end_date);
      const isPastTrack = t.window_status === "past" || tEnd < nowDayUtc;
      if (hidePast && isPastTrack) {
        pastSkipped += 1;
        continue;
      }

      if (tEnd < rangeStartUtc || tStart > rangeEndUtc) continue;
      list.push(t);
    }
    return { visibleTracks: list, hiddenPastCount: pastSkipped };
  }, [tracks, showEvents, showBrews, showOrders, hidePast, nowDayUtc, rangeStartUtc, rangeEndUtc]);

  const panStep = zoomMonths === 12 ? 3 : zoomMonths === 6 ? 2 : 1;

  const rangeLabel = useMemo(() => {
    const startDt = new Date(rangeStartUtc);
    const endDt = new Date(rangeEndUtc - MS_PER_DAY);
    const fmt = (d: Date) =>
      d.toLocaleDateString(locale, { month: "short", year: "numeric", timeZone: "UTC" });
    return `${fmt(startDt)} – ${fmt(endDt)}`;
  }, [rangeStartUtc, rangeEndUtc, locale]);

  const statusBadge = (track: CalendarTrackItem) => {
    if (track.brew_fit_status === "too_early") {
      return (
        <span className="inline-flex rounded-full bg-amber-100 dark:bg-amber-950/70 px-1.5 py-0.5 text-[10px] font-medium text-amber-900 dark:text-amber-300">
          {tr("Früh gebraut", "Brewed early")}
        </span>
      );
    }
    if (track.brew_fit_status === "too_late") {
      return (
        <span className="inline-flex rounded-full bg-rose-100 dark:bg-rose-950/70 px-1.5 py-0.5 text-[10px] font-medium text-rose-800 dark:text-rose-300">
          {tr("Spät gebraut", "Brewed late")}
        </span>
      );
    }
    if (track.brew_fit_status === "on_track") {
      return (
        <span className="inline-flex rounded-full bg-emerald-100 dark:bg-emerald-950/70 px-1.5 py-0.5 text-[10px] font-medium text-emerald-800 dark:text-emerald-300">
          {tr("Im Zeitplan", "On schedule")}
        </span>
      );
    }
    if (track.window_status === "overdue") {
      return (
        <span className="inline-flex rounded-full bg-rose-100 dark:bg-rose-950/70 px-1.5 py-0.5 text-[10px] font-medium text-rose-800 dark:text-rose-300">
          {tr("Knapp / überfällig", "Overdue")}
        </span>
      );
    }
    if (track.window_status === "in_window") {
      return (
        <span className="inline-flex rounded-full bg-emerald-100 dark:bg-emerald-950/70 px-1.5 py-0.5 text-[10px] font-medium text-emerald-800 dark:text-emerald-300">
          {tr("Im Braufenster", "In brew window")}
        </span>
      );
    }
    if (track.window_status === "upcoming") {
      return (
        <span className="inline-flex rounded-full bg-amber-100 dark:bg-amber-950/70 px-1.5 py-0.5 text-[10px] font-medium text-amber-900 dark:text-amber-300">
          {tr("Öffnet bald", "Opens soon")}
        </span>
      );
    }
    return null;
  };

  const trackIcon = (type: CalendarTrackItem["track_type"]) => {
    if (type === "event") {
      return <CalendarIcon className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400 shrink-0" />;
    }
    if (type === "order") {
      return <ShoppingBag className="h-3.5 w-3.5 text-violet-600 dark:text-violet-400 shrink-0" />;
    }
    return <FlaskConical className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400 shrink-0" />;
  };

  return (
    <Card>
      <CardHeader
        title={`${tr("Brau-Zeitstrahl", "Brew Timeline")} (${rangeLabel})`}
        subtitle={tr(
          "Braufenster, Gärung, Reifung und Frischezeiten im Mehr-Monats-Überblick.",
          "Brew windows, fermentation, maturation, and freshness windows across multiple months."
        )}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800/70 p-0.5 text-xs">
              {([3, 6, 12] as ZoomMonths[]).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setZoomMonths(m)}
                  className={`rounded-md px-2 sm:px-2.5 py-1 font-medium transition-colors cursor-pointer ${
                    zoomMonths === m
                      ? "bg-[var(--bk-primary)] text-[var(--bk-primary-fg)] shadow-xs"
                      : "text-stone-600 dark:text-stone-300 hover:text-stone-900 dark:hover:text-stone-100"
                  }`}
                >
                  <span className="sm:hidden">{m}M</span>
                  <span className="hidden sm:inline">
                    {m} {tr("Monate", "Months")}
                  </span>
                </button>
              ))}
            </div>
            <div className="flex items-center gap-1">
              <Button
                size="sm"
                variant="secondary"
                onClick={() => setStartMonth((prev) => addMonths(prev, -panStep))}
                title={tr("Zurückblättern", "Previous range")}
              >
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  const now = new Date();
                  setStartMonth(addMonths({ year: now.getFullYear(), month: now.getMonth() }, -1));
                }}
              >
                {tr("Heute", "Today")}
              </Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => setStartMonth((prev) => addMonths(prev, panStep))}
                title={tr("Vorblättern", "Next range")}
              >
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
          </div>
        }
      />

      {/* Filter & Legend bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-stone-100 dark:border-stone-800 px-5 py-2.5 text-[11px]">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowEvents((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-medium cursor-pointer transition-colors ${
              showEvents
                ? "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-700 dark:bg-amber-950/60 dark:text-amber-200"
                : "border-stone-200 bg-white text-stone-400 dark:border-stone-700 dark:bg-stone-900 dark:text-stone-500"
            }`}
          >
            <CalendarIcon className="h-3 w-3" /> {tr("Feste & Termine", "Events")}
          </button>
          <button
            type="button"
            onClick={() => setShowBrews((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-medium cursor-pointer transition-colors ${
              showBrews
                ? "border-sky-300 bg-sky-50 text-sky-900 dark:border-sky-700 dark:bg-sky-950/60 dark:text-sky-200"
                : "border-stone-200 bg-white text-stone-400 dark:border-stone-700 dark:bg-stone-900 dark:text-stone-500"
            }`}
          >
            <FlaskConical className="h-3 w-3" /> {tr("Sude", "Brews")}
          </button>
          {hasOrderTracks && (
            <button
              type="button"
              onClick={() => setShowOrders((v) => !v)}
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-medium cursor-pointer transition-colors ${
                showOrders
                  ? "border-violet-300 bg-violet-50 text-violet-900 dark:border-violet-700 dark:bg-violet-950/60 dark:text-violet-200"
                  : "border-stone-200 bg-white text-stone-400 dark:border-stone-700 dark:bg-stone-900 dark:text-stone-500"
              }`}
            >
              <ShoppingBag className="h-3 w-3" /> {tr("Bestellungen", "Orders")}
            </button>
          )}
          <button
            type="button"
            onClick={() => setHidePast((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-medium cursor-pointer transition-colors ${
              !hidePast
                ? "border-stone-400 bg-stone-100 text-stone-800 dark:border-stone-600 dark:bg-stone-800 dark:text-stone-200"
                : "border-stone-200 bg-white text-stone-500 dark:border-stone-700 dark:bg-stone-900 dark:text-stone-400"
            }`}
          >
            {hidePast ? <EyeOff className="h-3 w-3" /> : <Eye className="h-3 w-3" />}
            {hidePast
              ? tr(
                  `Vergangene ausgeblendet${hiddenPastCount > 0 ? ` (${hiddenPastCount})` : ""}`,
                  `Past hidden${hiddenPastCount > 0 ? ` (${hiddenPastCount})` : ""}`
                )
              : tr("Vergangene sichtbar", "Showing past")}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 text-stone-500 dark:text-stone-400">
          <span className="inline-flex items-center gap-1">
            <span className="h-2.5 w-4 rounded-xs bg-emerald-500/90 inline-block" />
            {tr("Braufenster", "Brew window")}
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2.5 w-4 rounded-xs border border-dashed border-stone-400 bg-stone-200/80 dark:bg-stone-800 inline-block" />
            {tr("Vorlauf", "Lead time")}
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2.5 w-4 rounded-xs bg-sky-500/85 inline-block" />
            {tr("Gärung", "Fermentation")}
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2.5 w-4 rounded-xs bg-indigo-500/85 inline-block" />
            {tr("Reifung", "Maturation")}
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2.5 w-4 rounded-xs border border-emerald-400 bg-emerald-100 dark:bg-emerald-950/70 inline-block" />
            {tr("Frischefenster", "Freshness")}
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2.5 w-2.5 rotate-45 bg-amber-500 inline-block" />
            {tr("Termin", "Event")}
          </span>
        </div>
      </div>

      {/* Gantt Grid */}
      <div className="overflow-x-auto">
        <div className="min-w-[620px] sm:min-w-[780px]">
          {/* Timeline Header Row */}
          <div className="flex border-b border-stone-200 dark:border-stone-800 bg-stone-50 dark:bg-stone-900">
            <div className="sticky left-0 z-30 w-36 sm:w-56 lg:w-64 shrink-0 border-r border-stone-200 dark:border-stone-800 bg-stone-50 dark:bg-stone-900 px-3 sm:px-4 py-2.5 text-xs font-semibold text-stone-600 dark:text-stone-300">
              {tr("Eintrag", "Item")}
            </div>
            <div className="relative flex-1 h-9">
              {monthColumns.map((col, idx) => (
                <div
                  key={col.key}
                  style={{ left: `${col.leftPct}%`, width: `${col.widthPct}%` }}
                  className={`absolute top-0 bottom-0 flex items-center px-2 text-[11px] font-semibold text-stone-600 dark:text-stone-300 border-r border-stone-200/70 dark:border-stone-800/80 ${
                    idx % 2 === 1 ? "bg-stone-100/40 dark:bg-stone-800/25" : ""
                  }`}
                >
                  <span className="truncate">{col.label}</span>
                </div>
              ))}
              {todayPct !== null && (
                <div
                  style={{ left: `${todayPct}%` }}
                  className="absolute top-0 bottom-0 z-20 -translate-x-1/2 flex items-start pointer-events-none"
                >
                  <span className="mt-1 rounded bg-rose-600 px-1.5 py-0.5 text-[9px] font-bold text-white shadow-xs whitespace-nowrap">
                    {tr("Heute", "Today")}
                  </span>
                </div>
              )}
            </div>
          </div>

          {/* Track Rows */}
          {visibleTracks.length === 0 ? (
            <div className="px-5 py-10 text-center space-y-2">
              <div className="text-sm text-stone-500 dark:text-stone-400">
                {tr(
                  "Keine Einträge im gewählten Zeitraum.",
                  "No items in the selected time range."
                )}
              </div>
              {hidePast && hiddenPastCount > 0 && (
                <Button size="sm" variant="secondary" onClick={() => setHidePast(false)}>
                  {tr(
                    `Vergangene Einträge anzeigen (${hiddenPastCount})`,
                    `Show past items (${hiddenPastCount})`
                  )}
                </Button>
              )}
            </div>
          ) : (
            <div className="divide-y divide-stone-100 dark:divide-stone-800/80">
              {visibleTracks.map((track) => {
                const title = lang === "en" ? track.title_en || track.title : track.title;
                const subtitle =
                  lang === "en" ? track.subtitle_en || track.subtitle : track.subtitle;
                const badge = statusBadge(track);

                return (
                  <div
                    key={track.id}
                    className="flex items-stretch hover:bg-stone-50/70 dark:hover:bg-stone-800/30 transition-colors"
                  >
                    {/* Left Track Label (sticky for horizontal scrolling on narrow screens) */}
                    <div className="sticky left-0 z-20 w-36 sm:w-56 lg:w-64 shrink-0 border-r border-stone-200/80 dark:border-stone-800 bg-white dark:bg-stone-900 px-3 sm:px-4 py-2.5 flex items-center justify-between gap-1.5 sm:gap-2">
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex items-center gap-1.5 min-w-0">
                          {trackIcon(track.track_type)}
                          {track.link_path ? (
                            <Link
                              to={track.link_path}
                              className="truncate text-xs font-semibold text-stone-900 dark:text-stone-100 hover:underline"
                              title={title}
                            >
                              {title}
                            </Link>
                          ) : (
                            <span
                              className="truncate text-xs font-semibold text-stone-900 dark:text-stone-100"
                              title={title}
                            >
                              {title}
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-stone-500 dark:text-stone-400">
                          <span className="truncate max-w-[92px] sm:max-w-[130px]">{subtitle}</span>
                          {track.volume_l !== null && track.volume_l > 0 && (
                            <span className="tabular-nums text-stone-400">
                              · {formatNum(track.volume_l, 0)} L
                            </span>
                          )}
                        </div>
                        {badge && <div className="pt-0.5">{badge}</div>}
                      </div>
                      {!isReadOnly && track.event_id && onEditEvent && (
                        <button
                          type="button"
                          onClick={() => onEditEvent(track.event_id!)}
                          title={tr("Termin bearbeiten", "Edit event")}
                          className="shrink-0 rounded p-1 text-stone-400 hover:bg-stone-200/60 hover:text-stone-700 dark:hover:bg-stone-700 dark:hover:text-stone-200 cursor-pointer"
                        >
                          <Pencil className="h-3 w-3" />
                        </button>
                      )}
                    </div>

                    {/* Right Track Timeline Bars */}
                    <div className="relative flex-1 min-h-14">
                      {/* Month column grid lines */}
                      {monthColumns.map((col, idx) => (
                        <div
                          key={col.key}
                          style={{ left: `${col.leftPct}%`, width: `${col.widthPct}%` }}
                          className={`absolute top-0 bottom-0 border-r border-stone-100 dark:border-stone-800/60 pointer-events-none ${
                            idx % 2 === 1 ? "bg-stone-50/40 dark:bg-stone-900/25" : ""
                          }`}
                        />
                      ))}

                      {/* Today vertical hairline */}
                      {todayPct !== null && (
                        <div
                          style={{ left: `${todayPct}%` }}
                          className="absolute top-0 bottom-0 z-10 w-px bg-rose-500/75 dark:bg-rose-400/75 pointer-events-none"
                        />
                      )}

                      {/* Segments */}
                      {track.segments.map((seg, idx) => {
                        const rawStart = parseIsoUtc(seg.start_date);
                        const rawEnd = parseIsoUtc(seg.end_date);
                        if (rawEnd < rangeStartUtc || rawStart > rangeEndUtc) return null;

                        const clampedStart = Math.max(rawStart, rangeStartUtc);
                        const clampedEnd = Math.min(rawEnd, rangeEndUtc);
                        const leftPct = ((clampedStart - rangeStartUtc) / MS_PER_DAY / totalDays) * 100;
                        const widthPct = Math.max(
                          0.8,
                          ((clampedEnd - clampedStart) / MS_PER_DAY / totalDays) * 100
                        );
                        const clippedLeft = rawStart < rangeStartUtc;
                        const clippedRight = rawEnd > rangeEndUtc;
                        const segLabel = lang === "en" ? seg.label_en || seg.label : seg.label;
                        const tooltip = `${segLabel}: ${formatDate(seg.start_date)} – ${formatDate(seg.end_date)}`;

                        return (
                          <div
                            key={`${track.id}-seg-${idx}`}
                            style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                            title={tooltip}
                            className={`absolute top-1/2 -translate-y-1/2 h-6 px-1.5 flex items-center overflow-hidden text-[10px] font-medium transition-opacity hover:opacity-95 ${
                              clippedLeft ? "rounded-l-none border-l-0" : "rounded-l-md"
                            } ${clippedRight ? "rounded-r-none border-r-0" : "rounded-r-md"} ${segmentClass(
                              seg,
                              track.window_status
                            )}`}
                          >
                            {widthPct >= 11 && <span className="truncate">{segLabel}</span>}
                          </div>
                        );
                      })}

                      {/* Milestones */}
                      {track.milestones.map((ms, idx) => {
                        const msUtc = parseIsoUtc(ms.date);
                        if (msUtc < rangeStartUtc || msUtc > rangeEndUtc) return null;
                        const leftPct = ((msUtc - rangeStartUtc) / MS_PER_DAY / totalDays) * 100;
                        const msLabel = lang === "en" ? ms.label_en || ms.label : ms.label;
                        const tooltip = `${msLabel} (${formatDate(ms.date)})`;
                        return (
                          <div
                            key={`${track.id}-ms-${idx}`}
                            style={{ left: `${leftPct}%` }}
                            title={tooltip}
                            className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 z-20"
                          >
                            <div className={milestoneClass(ms, track.brew_fit_status)} />
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}
