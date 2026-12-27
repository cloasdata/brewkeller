import { useState } from "react";
import {
  ExternalLink,
  Globe,
  Mail,
  Pencil,
  Plus,
  Search,
  Star,
  Trash2,
  Truck,
} from "lucide-react";
import { useSupplierMutations, useSuppliers } from "../api/hooks";
import type { Supplier } from "../api/types";
import { useAuth } from "../context/AuthContext";
import { useI18n } from "../context/I18nContext";
import { Button, Card, Field, Input, Modal, Select } from "../components/ui/primitives";

interface SupplierPreset {
  key: string;
  name: string;
  country: string;
  website_url: string;
  catalog_url: string;
  search_url_template: string;
  email: string;
  notes_de: string;
  notes_en: string;
}

const SUPPLIER_PRESETS: readonly SupplierPreset[] = [
  {
    key: "braupartner",
    name: "Braupartner",
    country: "Deutschland",
    website_url: "https://www.braupartner.de",
    catalog_url: "https://www.braupartner.de/rohstoffe",
    search_url_template: "https://www.braupartner.de/search?search={query}",
    email: "info@braupartner.de",
    notes_de: "Braurohstoffe, Malz in freier Mengenwahl, Hopfenpellets, Hefen und Brauhardware.",
    notes_en: "Brewing ingredients, custom malt quantities, hop pellets, yeasts, and hardware.",
  },
  {
    key: "hobbybrauerversand",
    name: "Hobbybrauerversand",
    country: "Deutschland",
    website_url: "https://www.hobbybrauerversand.de",
    catalog_url: "https://www.hobbybrauerversand.de/Rohstoffe",
    search_url_template: "https://www.hobbybrauerversand.de/navi.php?qs={query}",
    email: "",
    notes_de: "Vollsortiment für Malz, Hopfen, Hefen und Brauzubehör.",
    notes_en: "Full range of malts, hops, yeasts, and homebrewing gear.",
  },
  {
    key: "braumarkt",
    name: "Braumarkt",
    country: "Deutschland",
    website_url: "https://www.braumarkt.com",
    catalog_url: "https://www.braumarkt.com/zutaten",
    search_url_template: "https://www.braumarkt.com/catalogsearch/result/?q={query}",
    email: "",
    notes_de: "Großes Sortiment an Brauzutaten und Equipment.",
    notes_en: "Broad range of brewing ingredients and equipment.",
  },
  {
    key: "brouwland",
    name: "Brouwland",
    country: "Belgien",
    website_url: "https://www.brouwland.com",
    catalog_url: "https://www.brouwland.com/de/produkte/bierbrauen/zutaten",
    search_url_template: "https://www.brouwland.com/de/suche?q={query}",
    email: "",
    notes_de: "Europäischer Vollsortimenter für Brau- und Gärbedarf.",
    notes_en: "European full-range supplier for brewing and fermentation.",
  },
  {
    key: "brauen_de",
    name: "brauen.de",
    country: "Deutschland",
    website_url: "https://www.brauen.de",
    catalog_url: "https://www.brauen.de/brauzutaten/",
    search_url_template: "https://www.brauen.de/search?sSearch={query}",
    email: "",
    notes_de: "Brauzutaten, flexible Malzmengen und Braumischungen.",
    notes_en: "Brewing ingredients, flexible malt weights, and recipe kits.",
  },
  {
    key: "mashcamp",
    name: "MashCamp",
    country: "Österreich",
    website_url: "https://mashcamp.shop",
    catalog_url: "https://mashcamp.shop/shop/rohstoffe/",
    search_url_template: "https://mashcamp.shop/?s={query}&post_type=product",
    email: "",
    notes_de: "Rohstoffe, Malz, Hopfen, Hefen und Rezeptpakete (AT/DE).",
    notes_en: "Ingredients, malts, hops, yeasts, and recipe kits (AT/DE).",
  },
  {
    key: "hopfen_der_welt",
    name: "Hopfen der Welt",
    country: "Deutschland",
    website_url: "https://www.hopfen-der-welt.de",
    catalog_url: "https://www.hopfen-der-welt.de/pellets-typ-90/",
    search_url_template: "https://www.hopfen-der-welt.de/search?sSearch={query}",
    email: "",
    notes_de: "Große Auswahl an Aromahopfen und aktuellen Ernten.",
    notes_en: "Wide selection of aroma hops and recent harvests.",
  },
  {
    key: "hopfenhandel_resch",
    name: "Hopfenhandel Resch",
    country: "Deutschland",
    website_url: "https://www.hopfenhandel-resch.de",
    catalog_url: "https://www.hopfenhandel-resch.de/hopfen/",
    search_url_template: "https://www.hopfenhandel-resch.de/search?sSearch={query}",
    email: "",
    notes_de: "Spezialist für frische Hopfenernten und Braumalze.",
    notes_en: "Specialist for fresh hop harvests and brewing malts.",
  },
  {
    key: "brauundrauchshop",
    name: "Brau- und Rauchshop",
    country: "Schweiz",
    website_url: "https://www.brauundrauchshop.ch",
    catalog_url: "https://www.brauundrauchshop.ch/bier-brauen/rohstoffe",
    search_url_template: "https://www.brauundrauchshop.ch/search?search={query}",
    email: "",
    notes_de: "Schweizer Fachshop für Braurohstoffe und Zubehör.",
    notes_en: "Swiss specialist shop for brewing ingredients and gear.",
  },
];

const EMPTY_SUPPLIER = {
  name: "",
  website_url: "",
  catalog_url: "",
  search_url_template: "",
  is_default: false,
  country: "Deutschland",
  email: "",
  notes: "",
};

export function SuppliersPage() {
  const { lang, dict, tr } = useI18n();
  const { isReadOnly } = useAuth();
  const { data: suppliers = [], isLoading } = useSuppliers();
  const supplierMut = useSupplierMutations();

  const [search, setSearch] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [editId, setEditId] = useState<number | null>(null);
  const [selectedPreset, setSelectedPreset] = useState("");
  const [form, setForm] = useState(EMPTY_SUPPLIER);

  const filtered = suppliers.filter((s) => {
    if (!search.trim()) return true;
    const q = search.trim().toLowerCase();
    return (
      s.name.toLowerCase().includes(q) ||
      s.country.toLowerCase().includes(q) ||
      s.notes.toLowerCase().includes(q)
    );
  });

  const openNew = () => {
    setEditId(null);
    setSelectedPreset("");
    setForm({ ...EMPTY_SUPPLIER, country: tr("Deutschland", "Germany") });
    setModalOpen(true);
  };

  const openEdit = (s: Supplier) => {
    setEditId(s.id);
    setSelectedPreset("");
    setForm({
      name: s.name,
      website_url: s.website_url,
      catalog_url: s.catalog_url,
      search_url_template: s.search_url_template || "",
      is_default: Boolean(s.is_default),
      country: s.country,
      email: s.email,
      notes: s.notes,
    });
    setModalOpen(true);
  };

  const applyPreset = (key: string) => {
    setSelectedPreset(key);
    const preset = SUPPLIER_PRESETS.find((p) => p.key === key);
    if (!preset) return;
    setForm((prev) => ({
      ...prev,
      name: preset.name,
      country: preset.country,
      website_url: preset.website_url,
      catalog_url: preset.catalog_url,
      search_url_template: preset.search_url_template,
      email: preset.email,
      notes: lang === "en" ? preset.notes_en : preset.notes_de,
    }));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (editId) {
      await supplierMut.update.mutateAsync({ id: editId, payload: form });
    } else {
      await supplierMut.create.mutateAsync(form);
    }
    setModalOpen(false);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-bold tracking-tight text-stone-900 dark:text-stone-100">
            {dict.nav.suppliers}
          </h1>
          <p className="text-sm text-stone-500 dark:text-stone-400 mt-1">
            {tr(
              "Mälzereien, Hopfenhändler und Braushops verwalten, inklusive Such-URL-Vorlagen für die Einkaufsliste.",
              "Manage maltsters, hop merchants, and homebrew shops, including search URL templates for the shopping list."
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 w-full sm:w-auto">
          <div className="relative flex-1 sm:w-60 sm:flex-none">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-stone-400" />
            <Input
              placeholder={tr("Lieferant suchen…", "Search suppliers…")}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="pl-9"
            />
          </div>
          {!isReadOnly && (
            <Button onClick={openNew}>
              <Plus className="h-4 w-4" /> {tr("Neuer Lieferant", "New Supplier")}
            </Button>
          )}
        </div>
      </div>

      {isLoading ? (
        <div className="py-10 text-center text-sm text-stone-500">
          {tr("Lade Lieferanten…", "Loading suppliers…")}
        </div>
      ) : filtered.length === 0 ? (
        <Card className="p-10 text-center space-y-2">
          <Truck className="h-8 w-8 text-stone-300 dark:text-stone-600 mx-auto" />
          <div className="text-sm font-medium text-stone-600 dark:text-stone-300">
            {tr("Noch keine Lieferanten vorhanden", "No suppliers yet")}
          </div>
          <p className="text-xs text-stone-400">
            {tr(
              "Lege deine bevorzugten Braushops an und ordne sie im Rohstofflager zu.",
              "Add your preferred brewing shops and link them in the ingredient inventory."
            )}
          </p>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {filtered.map((s) => (
            <Card key={s.id} className="p-5 flex flex-col justify-between gap-4">
              <div className="space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base font-bold text-stone-900 dark:text-stone-100">
                        {s.name}
                      </h2>
                      {s.is_default && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 dark:bg-amber-950 px-2 py-0.5 text-[10px] font-semibold text-amber-800 dark:text-amber-300">
                          <Star className="h-2.5 w-2.5 fill-current" />
                          {tr("Standard-Shop", "Default Shop")}
                        </span>
                      )}
                    </div>
                    {s.country && (
                      <div className="text-xs text-stone-500 dark:text-stone-400">{s.country}</div>
                    )}
                  </div>
                  {!isReadOnly && (
                    <div className="flex items-center gap-1 shrink-0">
                      <Button size="sm" variant="ghost" onClick={() => openEdit(s)}>
                        <Pencil className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                          if (
                            window.confirm(
                              tr(
                                `Lieferant „${s.name}“ löschen?`,
                                `Delete supplier "${s.name}"?`
                              )
                            )
                          ) {
                            supplierMut.remove.mutate(s.id);
                          }
                        }}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-rose-600" />
                      </Button>
                    </div>
                  )}
                </div>

                {s.notes && (
                  <p className="text-xs text-stone-600 dark:text-stone-400 leading-relaxed">
                    {s.notes}
                  </p>
                )}

                {s.search_url_template && (
                  <div className="rounded-lg bg-stone-50 dark:bg-stone-800/60 px-2.5 py-1.5 text-[11px] text-stone-600 dark:text-stone-300 break-all">
                    <span className="font-semibold">{tr("Shop-Suche:", "Shop search:")}</span>{" "}
                    {s.search_url_template}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-3 border-t border-stone-100 dark:border-stone-800 pt-3 text-xs">
                {s.website_url && (
                  <a
                    href={s.website_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 font-medium text-amber-700 dark:text-amber-400 hover:underline"
                  >
                    <Globe className="h-3.5 w-3.5" /> {tr("Shop", "Shop")}{" "}
                    <ExternalLink className="h-3 w-3" />
                  </a>
                )}
                {s.catalog_url && (
                  <a
                    href={s.catalog_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 font-medium text-sky-700 dark:text-sky-400 hover:underline"
                  >
                    {tr("Katalog / Produktliste", "Catalog / Product List")}{" "}
                    <ExternalLink className="h-3 w-3" />
                  </a>
                )}
                {s.email && (
                  <a
                    href={`mailto:${s.email}`}
                    className="inline-flex items-center gap-1 text-stone-500 hover:text-stone-800 dark:text-stone-400"
                  >
                    <Mail className="h-3.5 w-3.5" /> {s.email}
                  </a>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal
        open={modalOpen}
        title={
          editId
            ? tr("Lieferant bearbeiten", "Edit Supplier")
            : tr("Neuer Lieferant", "New Supplier")
        }
        onClose={() => setModalOpen(false)}
      >
        <form onSubmit={handleSubmit} className="space-y-3.5">
          {!editId && (
            <Field
              label={tr("Shop-Vorlage übernehmen (optional)", "Use shop preset (optional)")}
              hint={tr(
                "Füllt Website, Katalog und Such-URL automatisch vor.",
                "Prefills website, catalog, and search URL template."
              )}
            >
              <Select
                value={selectedPreset}
                onChange={(e) => applyPreset(e.target.value)}
              >
                <option value="">{tr("Vorlage wählen…", "Select a preset…")}</option>
                {SUPPLIER_PRESETS.map((p) => (
                  <option key={p.key} value={p.key}>
                    {p.name} ({p.country})
                  </option>
                ))}
              </Select>
            </Field>
          )}

          <Field label={tr("Name *", "Name *")}>
            <Input
              required
              placeholder={tr("z. B. Braupartner", "e.g. Braupartner")}
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
            />
          </Field>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={tr("Land", "Country")}>
              <Input
                value={form.country}
                onChange={(e) => setForm({ ...form, country: e.target.value })}
              />
            </Field>
            <Field label={tr("E-Mail", "Email")}>
              <Input
                type="email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
              />
            </Field>
          </div>
          <Field label={tr("Shop / Website-URL", "Shop / Website URL")}>
            <Input
              type="url"
              placeholder="https://www.braupartner.de"
              value={form.website_url}
              onChange={(e) => setForm({ ...form, website_url: e.target.value })}
            />
          </Field>
          <Field label={tr("Katalog- / Produkt-URL", "Catalog / Product URL")}>
            <Input
              type="url"
              placeholder="https://www.braupartner.de/rohstoffe"
              value={form.catalog_url}
              onChange={(e) => setForm({ ...form, catalog_url: e.target.value })}
            />
          </Field>
          <Field
            label={tr("Such-URL-Vorlage", "Search URL Template")}
            hint={tr(
              "Nutze {query} als Platzhalter für den Suchbegriff, z. B. https://www.braupartner.de/search?search={query}",
              "Use {query} as placeholder for the search term, e.g. https://www.braupartner.de/search?search={query}"
            )}
          >
            <Input
              type="url"
              placeholder="https://www.braupartner.de/search?search={query}"
              value={form.search_url_template}
              onChange={(e) => setForm({ ...form, search_url_template: e.target.value })}
            />
          </Field>
          <label className="flex items-center gap-2 text-sm text-stone-700 dark:text-stone-300 cursor-pointer">
            <input
              type="checkbox"
              checked={form.is_default}
              onChange={(e) => setForm({ ...form, is_default: e.target.checked })}
            />
            {tr(
              "Als Standard-Lieferant für Rohstoffe ohne Zuordnung setzen",
              "Set as default supplier for unassigned ingredients"
            )}
          </label>
          <Field label={tr("Notizen", "Notes")}>
            <Input
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setModalOpen(false)}>
              {dict.common.cancel}
            </Button>
            <Button type="submit">{dict.common.save}</Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
