import { useEffect, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import {
  Beer,
  BookOpen,
  Calculator,
  Calendar,
  Factory,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Package,
  Settings,
  ShoppingCart,
  Sun,
  Truck,
  Users,
  Wine,
  X,
} from "lucide-react";
import { useAppSettings, useBrewery } from "../api/hooks";
import { useAuth } from "../context/AuthContext";
import { useI18n } from "../context/I18nContext";
import { useTheme } from "../context/ThemeContext";
import { cn } from "./ui/primitives";
import { SetupWizardModal } from "./SetupWizardModal";

interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  end: boolean;
}

interface NavGroup {
  id: string;
  label: string;
  items: NavItem[];
}

export function Layout({ children }: { children: ReactNode }) {
  const { data: brewery } = useBrewery();
  const { data: appSettings } = useAppSettings();
  const { resolvedTheme, toggleDark } = useTheme();
  const { lang, toggleLang, dict, tr } = useI18n();
  const { status, logout, isReadOnly } = useAuth();
  const location = useLocation();
  const [wizardDismissedLocally, setWizardDismissedLocally] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  useEffect(() => {
    setMobileNavOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!mobileNavOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileNavOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileNavOpen]);

  const navGroups: NavGroup[] = [
    {
      id: "overview",
      label: dict.navGroups.overview,
      items: [
        { to: "/", label: dict.nav.dashboard, icon: LayoutDashboard, end: true },
        { to: "/kalender", label: dict.nav.calendar, icon: Calendar, end: false },
      ],
    },
    {
      id: "brewing",
      label: dict.navGroups.brewing,
      items: [
        { to: "/rezepte", label: dict.nav.recipes, icon: BookOpen, end: false },
        { to: "/sude", label: dict.nav.brews, icon: Beer, end: false },
        { to: "/verkostungen", label: dict.nav.tastings, icon: Wine, end: false },
        { to: "/rechner", label: dict.nav.calculators, icon: Calculator, end: false },
      ],
    },
    {
      id: "inventory",
      label: dict.navGroups.inventory,
      items: [
        { to: "/rohstoffe", label: dict.nav.ingredients, icon: Package, end: false },
        { to: "/einkaufsliste", label: dict.nav.procurement, icon: ShoppingCart, end: false },
        { to: "/lieferanten", label: dict.nav.suppliers, icon: Truck, end: false },
        { to: "/anlagen", label: dict.nav.equipment, icon: Factory, end: false },
      ],
    },
    ...(appSettings?.crm_enabled && !isReadOnly
      ? [
          {
            id: "sales",
            label: dict.navGroups.sales,
            items: [{ to: "/crm", label: dict.nav.crm, icon: Users, end: false }],
          },
        ]
      : []),
  ];

  const showWizard = Boolean(
    !isReadOnly && appSettings && !appSettings.wizard_completed && !wizardDismissedLocally
  );
  const logoSrc = brewery?.logo_data_url || "/brewkeller-logo.jpg";

  const renderNavGroups = (onNavigate?: () => void) => (
    <nav className="flex-1 space-y-4 px-3 py-3.5 overflow-y-auto">
      {navGroups.map((group) => (
        <div key={group.id} className="space-y-1">
          <div className="px-3 pb-0.5 text-[10px] font-bold uppercase tracking-wider text-[var(--bk-sidebar-muted)]">
            {group.label}
          </div>
          {group.items.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={onNavigate}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                    isActive
                      ? "bg-[var(--bk-sidebar-active-bg)] text-[var(--bk-sidebar-active-fg)] shadow-xs"
                      : "text-[var(--bk-sidebar-text)]/80 hover:bg-[var(--bk-sidebar-hover)] hover:text-[var(--bk-sidebar-text)]"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                {item.label}
              </NavLink>
            );
          })}
        </div>
      ))}
    </nav>
  );

  const renderSidebarFooter = (onNavigate?: () => void) => (
    <div className="border-t border-[var(--bk-sidebar-border)] p-3 space-y-1.5">
      <div className="flex items-center gap-1">
        <NavLink
          to="/einstellungen"
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(
              "flex flex-1 items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              isActive
                ? "bg-[var(--bk-sidebar-active-bg)] text-[var(--bk-sidebar-active-fg)] shadow-xs"
                : "text-[var(--bk-sidebar-text)]/80 hover:bg-[var(--bk-sidebar-hover)] hover:text-[var(--bk-sidebar-text)]"
            )
          }
        >
          <Settings className="h-4 w-4 shrink-0" />
          {dict.nav.settings}
        </NavLink>
        <button
          type="button"
          onClick={toggleLang}
          title={tr("Sprache auf Englisch umschalten", "Switch language to German")}
          className="rounded-lg px-2 py-1.5 text-[11px] font-bold tracking-wider text-[var(--bk-sidebar-muted)] hover:bg-[var(--bk-sidebar-hover)] hover:text-[var(--bk-sidebar-text)] cursor-pointer uppercase"
        >
          {lang}
        </button>
        <button
          type="button"
          onClick={toggleDark}
          title={
            resolvedTheme === "dark"
              ? tr("Helles Design aktivieren", "Switch to light mode")
              : tr("Dunkles Design aktivieren", "Switch to dark mode")
          }
          className="rounded-lg p-2 text-[var(--bk-sidebar-muted)] hover:bg-[var(--bk-sidebar-hover)] hover:text-[var(--bk-sidebar-text)] cursor-pointer"
        >
          {resolvedTheme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </button>
      </div>

      {status?.auth_enabled && status.user && (
        <div className="flex items-center justify-between gap-2 rounded-lg bg-[var(--bk-sidebar-card)] border border-[var(--bk-sidebar-border)] px-3 py-1.5 text-xs">
          <div className="min-w-0">
            <div className="truncate font-medium text-[var(--bk-sidebar-text)]">
              {status.user.display_name}
            </div>
            <div className="text-[10px] font-semibold text-[var(--bk-sidebar-muted)] truncate">
              {isReadOnly
                ? tr("Braugeselle · Nur Lesen", "Apprentice · Read-only")
                : tr("Braumeister", "Master Brewer")}
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              onNavigate?.();
              logout();
            }}
            title={dict.common.logout}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md text-[var(--bk-sidebar-muted)] hover:bg-[var(--bk-sidebar-hover)] hover:text-rose-500 cursor-pointer shrink-0"
          >
            <LogOut className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
    </div>
  );

  return (
    <div className="flex min-h-screen overflow-x-clip bg-stone-50 text-stone-900 dark:bg-stone-950 dark:text-stone-100 print:bg-white print:text-stone-900">
      {/* Grouped palette-driven desktop sidebar (lg and wider so landscape phones keep full width) */}
      <aside className="hidden lg:flex lg:w-64 lg:flex-col lg:sticky lg:top-0 lg:h-screen shrink-0 border-r border-[var(--bk-sidebar-border)] bg-[var(--bk-sidebar-bg)] text-[var(--bk-sidebar-text)] transition-colors print:hidden">
        <div className="flex items-center gap-3 border-b border-[var(--bk-sidebar-border)] px-5 py-4">
          <img
            src={logoSrc}
            alt={brewery?.name || dict.appName}
            className="h-11 w-11 rounded-xl object-cover border border-[var(--bk-sidebar-border)] shadow-xs shrink-0 bg-[var(--bk-sidebar-card)]"
          />
          <div className="min-w-0">
            <div className="text-base font-bold tracking-tight text-[var(--bk-sidebar-text)] truncate">
              {brewery?.name || dict.appName}
            </div>
            <div className="text-[11px] font-medium text-[var(--bk-sidebar-muted)] truncate">
              {dict.appSubtitle}
            </div>
          </div>
        </div>

        {renderNavGroups()}
        {renderSidebarFooter()}
      </aside>

      {/* Mobile & Landscape-Phone Slide-Over Navigation Drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden print:hidden">
          <button
            type="button"
            aria-label={tr("Menü schließen", "Close menu")}
            onClick={() => setMobileNavOpen(false)}
            className="fixed inset-0 bg-stone-950/55 backdrop-blur-[1px] cursor-pointer"
          />
          <aside className="relative z-10 flex h-full w-72 max-w-[85vw] flex-col border-r border-[var(--bk-sidebar-border)] bg-[var(--bk-sidebar-bg)] text-[var(--bk-sidebar-text)] shadow-2xl">
            <div className="flex items-center justify-between gap-2 border-b border-[var(--bk-sidebar-border)] px-4 py-3.5">
              <div className="flex items-center gap-2.5 min-w-0">
                <img
                  src={logoSrc}
                  alt={brewery?.name || dict.appName}
                  className="h-9 w-9 rounded-xl object-cover border border-[var(--bk-sidebar-border)] shrink-0 bg-[var(--bk-sidebar-card)]"
                />
                <div className="min-w-0">
                  <div className="text-sm font-bold tracking-tight text-[var(--bk-sidebar-text)] truncate">
                    {brewery?.name || dict.appName}
                  </div>
                  <div className="text-[11px] font-medium text-[var(--bk-sidebar-muted)] truncate">
                    {dict.appSubtitle}
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setMobileNavOpen(false)}
                aria-label={tr("Menü schließen", "Close menu")}
                className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-[var(--bk-sidebar-muted)] hover:bg-[var(--bk-sidebar-hover)] hover:text-[var(--bk-sidebar-text)] cursor-pointer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {renderNavGroups(() => setMobileNavOpen(false))}
            {renderSidebarFooter(() => setMobileNavOpen(false))}
          </aside>
        </div>
      )}

      {/* Mobile Top Bar + Main Content */}
      <div className="flex flex-1 flex-col min-w-0">
        <header className="sticky top-0 z-30 flex lg:hidden items-center justify-between gap-2 border-b border-[var(--bk-sidebar-border)] bg-[var(--bk-sidebar-bg)] text-[var(--bk-sidebar-text)] px-3 sm:px-4 py-2.5 print:hidden">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label={tr("Navigation öffnen", "Open navigation")}
              aria-expanded={mobileNavOpen}
              className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-[var(--bk-sidebar-text)] hover:bg-[var(--bk-sidebar-hover)] cursor-pointer"
            >
              <Menu className="h-5 w-5" />
            </button>
            <NavLink to="/" className="flex items-center gap-2 min-w-0 font-bold">
              <img
                src={logoSrc}
                alt={brewery?.name || dict.appName}
                className="h-7 w-7 rounded-lg object-cover border border-[var(--bk-sidebar-border)] shrink-0"
              />
              <span className="truncate text-sm sm:text-base">{brewery?.name || dict.appName}</span>
            </NavLink>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <button
              type="button"
              onClick={toggleLang}
              className="inline-flex h-9 items-center justify-center rounded-lg px-2 text-xs font-bold uppercase text-[var(--bk-sidebar-muted)] hover:bg-[var(--bk-sidebar-hover)] hover:text-[var(--bk-sidebar-text)] cursor-pointer"
              title={tr("Sprache wechseln", "Switch language")}
            >
              {lang}
            </button>
            <button
              type="button"
              onClick={toggleDark}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[var(--bk-sidebar-muted)] hover:bg-[var(--bk-sidebar-hover)] hover:text-[var(--bk-sidebar-text)] cursor-pointer"
              title={tr("Design wechseln", "Toggle theme")}
            >
              {resolvedTheme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <NavLink
              to="/einstellungen"
              className={({ isActive }) =>
                cn(
                  "inline-flex h-9 w-9 items-center justify-center rounded-lg transition-colors",
                  isActive
                    ? "bg-[var(--bk-sidebar-active-bg)] text-[var(--bk-sidebar-active-fg)]"
                    : "text-[var(--bk-sidebar-muted)] hover:bg-[var(--bk-sidebar-hover)] hover:text-[var(--bk-sidebar-text)]"
                )
              }
              title={dict.nav.settings}
            >
              <Settings className="h-4 w-4" />
            </NavLink>
          </div>
        </header>

        <main className="flex-1 min-w-0 p-3 sm:p-4 lg:p-7 max-w-[1480px] w-full mx-auto print:p-0 print:max-w-none">
          {isReadOnly && (
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200 dark:border-amber-800/80 bg-amber-50/90 dark:bg-amber-950/40 px-4 py-2 text-xs text-amber-950 dark:text-amber-200 print:hidden">
              <span>
                <strong>{tr("Braugesellen-Modus (Lesezugriff):", "Apprentice Mode (Read-Only):")}</strong>{" "}
                {tr(
                  "Du kannst Rezepte, Sude, Kalender, Verkostungen und Braurechner ansehen. Nur der Braumeister kann Daten ändern. Design, Sprache und dein Passwort änderst du in den Einstellungen.",
                  "You can view recipes, brews, calendar, tastings, and calculators. Only the Master Brewer can edit data. Change your theme, language, and password in Settings."
                )}
              </span>
            </div>
          )}
          {children}
        </main>
      </div>

      <SetupWizardModal open={showWizard} onClose={() => setWizardDismissedLocally(true)} />
    </div>
  );
}
