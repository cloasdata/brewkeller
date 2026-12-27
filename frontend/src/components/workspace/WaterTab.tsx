import { AlertTriangle, Droplets, Plus, ShieldAlert, Trash2 } from "lucide-react";
import { useWaterProfiles } from "../../api/hooks";
import type {
  BrewableEntity,
  WaterAdditionItem,
  WaterAgent,
  WaterTarget,
} from "../../api/types";
import { useI18n } from "../../context/I18nContext";
import {
  WATER_ACID_AGENTS,
  WATER_SALT_AND_MALT_AGENTS,
  formatNum,
  isMineralAcid,
  waterAgentUnit,
} from "../../utils/brewing";
import { Button, Card, CardHeader, Field, Input, KpiTile, ProfileFieldBadge, Select } from "../ui/primitives";

interface Props<T extends BrewableEntity> {
  draft: T;
  onChange: (patch: Partial<T>) => void;
  readOnly?: boolean;
}

export function WaterTab<T extends BrewableEntity>({ draft, onChange, readOnly = false }: Props<T>) {
  const { lang, dict, tr } = useI18n();
  const { data: profiles = [] } = useWaterProfiles();
  const wc = draft.calculations.water_chemistry;
  const wb = draft.calculations.water_balance;
  const effAdds = draft.calculations.water_additions_effective;

  const hasMineralAcid = draft.water_additions.some((w) => isMineralAcid(w.agent));
  const mashSplitItems = effAdds.filter((w) => (w.mash_amount ?? 0) > 0.005);
  const spargeSplitItems = effAdds.filter((w) => (w.sparge_amount ?? 0) > 0.005);

  const addWaterAddition = () => {
    if (readOnly) return;
    const next: WaterAdditionItem = {
      agent: "milchsaeure_80",
      amount: 5.0,
      amount_per_10l: 2.0,
      use_ratio_dosage: true,
      target_water: "gesamt",
      notes: "",
    };
    onChange({ water_additions: [...draft.water_additions, next] } as Partial<T>);
  };

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title={tr("Ausgangswasser & Wassermischung", "Source Water & Water Blending")}
          subtitle={tr(
            "Wähle dein Ausgangswasser und mische es optional mit Osmosewasser oder einem zweiten Wasserprofil",
            "Choose your source water and optionally blend it with RO/distilled water or a second water profile"
          )}
        />
        <div className="p-5 space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-end">
            <Field label={tr("Hauptwasser (Ausgangsprofil)", "Primary Source Water")}>
              <Select
                disabled={readOnly}
                value={draft.water_profile_id ?? ""}
                onChange={(e) =>
                  onChange({
                    water_profile_id: e.target.value ? Number(e.target.value) : null,
                  } as Partial<T>)
                }
              >
                <option value="">{tr("Kein Wasserprofil ausgewählt", "No water profile selected")}</option>
                {profiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} (RA {formatNum(p.residual_alkalinity_dh, 1)} °dH)
                  </option>
                ))}
              </Select>
            </Field>
            {wc && (
              <div className="rounded-lg bg-sky-50 dark:bg-sky-950/60 border border-sky-200 dark:border-sky-800 px-4 py-2.5 text-sm text-sky-900 dark:text-sky-200">
                {tr("Geschmacksprofil", "Flavor Balance")}:{" "}
                <strong>{lang === "en" ? wc.balance_label_en || wc.balance_label : wc.balance_label}</strong> (SO₄:Cl ={" "}
                <span className="tabular-nums">{formatNum(wc.sulfate_to_chloride_ratio, 2)}</span>)
              </div>
            )}
          </div>

          {draft.water_profile_id && (
            <div className="rounded-xl border border-stone-200 dark:border-stone-800 bg-stone-50/70 dark:bg-stone-800/40 p-4 space-y-3">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-end">
                <Field
                  label={tr("2. Mischwasser (Verschnitt)", "Secondary Blend Water")}
                  hint={tr(
                    "Standard: Osmosewasser / Destilliert (0 °dH, 0 mg/L)",
                    "Default: RO / Distilled Water (0 °dH, 0 mg/L)"
                  )}
                >
                  <Select
                    disabled={readOnly}
                    value={draft.secondary_water_profile_id ?? ""}
                    onChange={(e) =>
                      onChange({
                        secondary_water_profile_id: e.target.value ? Number(e.target.value) : null,
                      } as Partial<T>)
                    }
                  >
                    <option value="">
                      {tr("Osmosewasser / Destilliert (0 mg/L)", "RO / Distilled Water (0 mg/L)")}
                    </option>
                    {profiles
                      .filter((p) => p.id !== draft.water_profile_id)
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} (RA {formatNum(p.residual_alkalinity_dh, 1)} °dH)
                        </option>
                      ))}
                  </Select>
                </Field>
                <Field
                  label={`${tr("Anteil 2. Wasser", "Secondary Water Share")}: ${formatNum(
                    draft.water_blend_ratio_pct ?? 0,
                    0
                  )} %`}
                  hint={tr(
                    `Hauptwasser ${formatNum(100 - (draft.water_blend_ratio_pct ?? 0), 0)} % · Mischwasser ${formatNum(
                      draft.water_blend_ratio_pct ?? 0,
                      0
                    )} %`,
                    `Primary ${formatNum(100 - (draft.water_blend_ratio_pct ?? 0), 0)}% · Secondary ${formatNum(
                      draft.water_blend_ratio_pct ?? 0,
                      0
                    )}%`
                  )}
                >
                  <div className="flex items-center gap-3">
                    <input
                      type="range"
                      min={0}
                      max={100}
                      step={5}
                      disabled={readOnly}
                      value={draft.water_blend_ratio_pct ?? 0}
                      onChange={(e) =>
                        onChange({ water_blend_ratio_pct: Number(e.target.value) } as Partial<T>)
                      }
                      className="flex-1 accent-sky-600 cursor-pointer disabled:cursor-not-allowed"
                    />
                    <Input
                      type="number"
                      min={0}
                      max={100}
                      step={1}
                      disabled={readOnly}
                      className="w-20 tabular-nums"
                      value={draft.water_blend_ratio_pct ?? 0}
                      onChange={(e) =>
                        onChange({
                          water_blend_ratio_pct: Math.max(
                            0,
                            Math.min(100, Number(e.target.value) || 0)
                          ),
                        } as Partial<T>)
                      }
                    />
                  </div>
                </Field>
              </div>

              {wc && wc.blend_ratio_pct > 0 && (
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 pt-1 text-xs">
                  <div className="rounded-lg border border-sky-200/80 dark:border-sky-900 bg-white dark:bg-stone-900 px-3 py-2">
                    <div className="text-[10px] uppercase tracking-wider text-stone-400">
                      {tr("Gesamtwasser", "Total Water")}
                    </div>
                    <div className="font-semibold tabular-nums text-stone-900 dark:text-stone-100 mt-0.5">
                      {formatNum(wc.primary_water_l, 1)} L +{" "}
                      <span className="text-sky-700 dark:text-sky-400">
                        {formatNum(wc.secondary_water_l, 1)} L
                      </span>
                    </div>
                  </div>
                  <div className="rounded-lg border border-sky-200/80 dark:border-sky-900 bg-white dark:bg-stone-900 px-3 py-2">
                    <div className="text-[10px] uppercase tracking-wider text-stone-400">
                      {tr("Hauptguss", "Mash Water")}
                    </div>
                    <div className="font-semibold tabular-nums text-stone-900 dark:text-stone-100 mt-0.5">
                      {formatNum(wc.primary_mash_water_l, 1)} L +{" "}
                      <span className="text-sky-700 dark:text-sky-400">
                        {formatNum(wc.secondary_mash_water_l, 1)} L
                      </span>
                    </div>
                  </div>
                  <div className="rounded-lg border border-sky-200/80 dark:border-sky-900 bg-white dark:bg-stone-900 px-3 py-2">
                    <div className="text-[10px] uppercase tracking-wider text-stone-400">
                      {tr("Nachguss", "Sparge Water")}
                    </div>
                    <div className="font-semibold tabular-nums text-stone-900 dark:text-stone-100 mt-0.5">
                      {formatNum(wc.primary_sparge_water_l, 1)} L +{" "}
                      <span className="text-sky-700 dark:text-sky-400">
                        {formatNum(wc.secondary_sparge_water_l, 1)} L
                      </span>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </Card>

      {/* Brewer's Custom Water Description for Beer Profile */}
      <Card>
        <CardHeader
          title={tr("Wasserbeschreibung für den Bier-Steckbrief", "Water Description for Beer Profile")}
          subtitle={tr(
            "Beschreibe dein Brauwasser in eigenen Worten für den Steckbrief. Das technische SO₄:Cl-Profil wird dort nicht automatisch übernommen.",
            "Describe your brewing water in your own words for the Beer Profile. The technical SO₄:Cl label is not copied automatically."
          )}
          action={<ProfileFieldBadge label={tr("Steckbrief", "Profile")} />}
        />
        <div className="p-5 space-y-3">
          <Field
            label={tr("Eigene Wasserbeschreibung (optional)", "Custom Water Description (optional)")}
            hint={tr(
              "Leer lassen, wenn kein Wasserhinweis im Steckbrief erscheinen soll",
              "Leave blank to omit water info on the Beer Profile"
            )}
          >
            <Input
              maxLength={240}
              disabled={readOnly}
              placeholder={tr(
                "z. B. Weiches, fein mineralisiertes Brauwasser oder Osmose-Verschnitt aus regionalem Quellwasser…",
                "e.g. Soft, lightly mineralized brewing water or RO-blended local spring water…"
              )}
              value={draft.water_description ?? ""}
              onChange={(e) =>
                onChange({ water_description: e.target.value } as Partial<T>)
              }
            />
          </Field>
          {!readOnly && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-stone-400 mr-1">{tr("Vorschläge:", "Suggestions:")}</span>
              {[
                tr("Weiches, fein aufbereitetes Brauwasser", "Soft, gently adjusted brewing water"),
                tr("Mineralisch-ausgewogenes Brauwasser", "Balanced mineral brewing water"),
                tr("Mit Osmosewasser weich verschnittenes Brauwasser", "Soft RO-blended brewing water"),
                tr("Regionales Quell- & Leitungswasser", "Regional spring & tap water"),
              ].map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => onChange({ water_description: preset } as Partial<T>)}
                  className="rounded-full border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800 px-2.5 py-0.5 text-stone-600 dark:text-stone-300 hover:border-sky-400 hover:text-sky-700 dark:hover:text-sky-300 transition-colors cursor-pointer"
                >
                  + {preset}
                </button>
              ))}
            </div>
          )}
        </div>
      </Card>

      {wc && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <KpiTile
            label={tr("Restalkalität (Maische)", "Residual Alkalinity (Mash)")}
            value={`${formatNum(wc.residual_alkalinity_dh, 1)} °dH`}
            sub={
              wc.sparge_residual_alkalinity_dh != null
                ? `${tr("Ausgang", "Base")}: ${formatNum(wc.base_residual_alkalinity_dh, 1)} · ${tr(
                    "NG",
                    "Sparge"
                  )}: ${formatNum(wc.sparge_residual_alkalinity_dh, 1)} °dH`
                : `${tr("Ausgangswasser", "Source water")}: ${formatNum(wc.base_residual_alkalinity_dh, 1)} °dH`
            }
          />
          <KpiTile
            label={tr("Geschätzter Maische-pH", "Estimated Mash pH")}
            value={formatNum(wc.estimated_mash_ph, 2)}
            sub={tr("Optimalbereich: 5,2 – 5,6", "Optimal range: 5.2 – 5.6")}
          />
          <KpiTile
            label={tr("Calcium / Magnesium", "Calcium / Magnesium")}
            value={`${formatNum(wc.calcium_mg_l, 0)} / ${formatNum(wc.magnesium_mg_l, 0)} mg/L`}
            sub={`${tr("Natrium", "Sodium")}: ${formatNum(wc.sodium_mg_l, 0)} mg/L`}
          />
          <KpiTile
            label={tr("Sulfat / Chlorid", "Sulfate / Chloride")}
            value={`${formatNum(wc.sulfate_mg_l, 0)} / ${formatNum(wc.chloride_mg_l, 0)} mg/L`}
            sub={`HCO₃: ${formatNum(wc.bicarbonate_mg_l, 0)} mg/L`}
          />
        </div>
      )}

      <Card>
        <CardHeader
          title={tr("Wasseraufbereitung (Säuren & Brausalze)", "Water Treatment (Acids & Brewing Salts)")}
          subtitle={tr(
            "Milch-, Salz-, Phosphor- und Schwefelsäure sowie Brausalze und CaCl₂-Lösung 33 % mit automatischer Aufteilung auf Haupt- und Nachguss",
            "Lactic, hydrochloric, phosphoric, and sulfuric acids plus brewing salts and 33% CaCl₂ solution, split into mash and sparge water"
          )}
          action={
            !readOnly ? (
              <Button size="sm" onClick={addWaterAddition}>
                <Plus className="h-3.5 w-3.5" /> {tr("Zugabe hinzufügen", "Add Treatment")}
              </Button>
            ) : undefined
          }
        />
        <div className="p-4 space-y-3">
          {draft.water_additions.length === 0 ? (
            <p className="py-5 text-center text-sm text-stone-400">
              {tr("Keine Wasseraufbereitung konfiguriert.", "No water treatment configured.")}
            </p>
          ) : (
            draft.water_additions.map((w, idx) => {
              const eff = effAdds[idx];
              const unit = waterAgentUnit(w.agent);
              const isAcidMalt = w.agent === "sauermalz";
              const mashAmt = eff?.mash_amount ?? 0;
              const spargeAmt = eff?.sparge_amount ?? 0;
              return (
                <div
                  key={idx}
                  className="grid grid-cols-12 gap-2.5 items-center rounded-xl border border-stone-200/80 dark:border-stone-800 bg-stone-50/70 dark:bg-stone-800/50 p-3"
                >
                  <div className="col-span-12 lg:col-span-3">
                    <Select
                      disabled={readOnly}
                      value={w.agent}
                      onChange={(e) => {
                        const nextAgent = e.target.value as WaterAgent;
                        const upd = [...draft.water_additions];
                        upd[idx] = {
                          ...w,
                          agent: nextAgent,
                          target_water: nextAgent === "sauermalz" ? "hauptguss" : w.target_water,
                        };
                        onChange({ water_additions: upd } as Partial<T>);
                      }}
                    >
                      <optgroup label={tr("Säuren", "Acids")}>
                        {WATER_ACID_AGENTS.map((k) => (
                          <option key={k} value={k}>
                            {dict.waterAgent[k]}
                          </option>
                        ))}
                      </optgroup>
                      <optgroup label={tr("Brausalze & Sauermalz", "Brewing Salts & Acidulated Malt")}>
                        {WATER_SALT_AND_MALT_AGENTS.map((k) => (
                          <option key={k} value={k}>
                            {dict.waterAgent[k]}
                          </option>
                        ))}
                      </optgroup>
                    </Select>
                  </div>
                  <div className="col-span-12 sm:col-span-6 lg:col-span-3 flex items-center gap-1.5">
                    <Input
                      type="number"
                      inputMode="decimal"
                      step="0.2"
                      disabled={readOnly}
                      value={w.use_ratio_dosage ? w.amount_per_10l : w.amount}
                      onChange={(e) => {
                        const val = Number(e.target.value);
                        const upd = [...draft.water_additions];
                        upd[idx] = w.use_ratio_dosage
                          ? { ...w, amount_per_10l: val }
                          : { ...w, amount: val };
                        onChange({ water_additions: upd } as Partial<T>);
                      }}
                    />
                    <button
                      type="button"
                      disabled={readOnly}
                      onClick={() => {
                        const upd = [...draft.water_additions];
                        upd[idx] = { ...w, use_ratio_dosage: !w.use_ratio_dosage };
                        onChange({ water_additions: upd } as Partial<T>);
                      }}
                      className="shrink-0 rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-900 px-2.5 py-2 text-xs font-semibold text-stone-700 dark:text-stone-200 hover:bg-stone-100 dark:hover:bg-stone-800 whitespace-nowrap cursor-pointer disabled:cursor-not-allowed"
                    >
                      {w.use_ratio_dosage ? `${unit}/10L` : `${unit} ${tr("fix", "fixed")}`}
                    </button>
                  </div>
                  <div className="col-span-12 sm:col-span-6 lg:col-span-2">
                    <Select
                      disabled={readOnly || isAcidMalt}
                      value={isAcidMalt ? "hauptguss" : w.target_water}
                      onChange={(e) => {
                        const upd = [...draft.water_additions];
                        upd[idx] = { ...w, target_water: e.target.value as WaterTarget };
                        onChange({ water_additions: upd } as Partial<T>);
                      }}
                    >
                      {Object.entries(dict.waterTarget)
                        .filter(([k]) => !isAcidMalt || k === "hauptguss")
                        .map(([k, lbl]) => (
                          <option key={k} value={k}>
                            {lbl}
                          </option>
                        ))}
                    </Select>
                  </div>
                  <div className="col-span-12 lg:col-span-2">
                    <Input
                      disabled={readOnly}
                      placeholder={tr("Notiz", "Note")}
                      className="text-xs"
                      value={w.notes}
                      onChange={(e) => {
                        const upd = [...draft.water_additions];
                        upd[idx] = { ...w, notes: e.target.value };
                        onChange({ water_additions: upd } as Partial<T>);
                      }}
                    />
                  </div>
                  <div className="col-span-12 lg:col-span-2 flex items-center justify-between lg:justify-end gap-2 pt-1 lg:pt-0 border-t border-stone-200/70 dark:border-stone-700/70 lg:border-t-0">
                    <div className="text-left lg:text-right tabular-nums">
                      <div className="text-xs font-semibold text-sky-800 dark:text-sky-300">
                        {eff ? `${formatNum(eff.effective_amount, 1)} ${unit}` : "–"}
                      </div>
                      {eff && (mashAmt > 0 || spargeAmt > 0) && (
                        <div className="text-[10px] text-stone-500 dark:text-stone-400">
                          {tr("HG", "Mash")} {formatNum(mashAmt, 1)} · {tr("NG", "Sparge")}{" "}
                          {formatNum(spargeAmt, 1)} {unit}
                        </div>
                      )}
                    </div>
                    {!readOnly && (
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={tr("Zugabe entfernen", "Remove treatment")}
                        onClick={() =>
                          onChange({
                            water_additions: draft.water_additions.filter((_, i) => i !== idx),
                          } as Partial<T>)
                        }
                      >
                        <Trash2 className="h-4 w-4 text-rose-600" />
                      </Button>
                    )}
                  </div>
                </div>
              );
            })
          )}

          {/* Mineral acid safety notice */}
          {hasMineralAcid && (
            <div className="flex items-start gap-2 rounded-lg border border-amber-200 dark:border-amber-800/80 bg-amber-50/75 dark:bg-amber-950/35 px-3.5 py-2.5 text-xs text-amber-950 dark:text-amber-200">
              <ShieldAlert className="h-4 w-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
              <span>
                <strong>{tr("Hinweis zu Mineralsäuren:", "Mineral Acid Safety:")}</strong>{" "}
                {tr(
                  "Verwende nur Säuren in Lebensmittelqualität (E 507 HCl, E 338 H₃PO₄, E 513 H₂SO₄). Trage Schutzbrille und Handschuhe. Gib immer Säure ins Wasser. Gib niemals Wasser in die Säure.",
                  "Use food-grade acids only (E 507 HCl, E 338 H₃PO₄, E 513 H₂SO₄). Wear goggles and gloves. Always add acid to water. Never add water to acid."
                )}
              </span>
            </div>
          )}

          {/* Practical Brew-Day Split Summary: Hauptguss vs. Nachguss */}
          {effAdds.length > 0 && (
            <div className="pt-2 border-t border-stone-100 dark:border-stone-800 space-y-2.5">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-stone-700 dark:text-stone-300">
                <Droplets className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
                {tr(
                  "Aufteilung für den Brautag (Hauptguss & Nachguss)",
                  "Brew-Day Split (Mash Water & Sparge Water)"
                )}
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {/* Hauptguss */}
                <div className="rounded-xl border border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900 p-3.5 space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-bold text-stone-800 dark:text-stone-100">
                      {tr("Hauptguss", "Mash Water")} ({formatNum(wb.mash_water_l, 1)} L)
                    </span>
                    {wc && (
                      <span className="text-[11px] tabular-nums text-stone-500 dark:text-stone-400">
                        RA {formatNum(wc.residual_alkalinity_dh, 1)} °dH · pH{" "}
                        {formatNum(wc.estimated_mash_ph, 2)}
                      </span>
                    )}
                  </div>
                  {mashSplitItems.length === 0 ? (
                    <p className="text-xs text-stone-400">
                      {tr("Keine Zusätze im Hauptguss", "No mash water additions")}
                    </p>
                  ) : (
                    <ul className="space-y-1 text-xs">
                      {mashSplitItems.map((item, i) => {
                        const u = item.unit || waterAgentUnit(item.agent);
                        return (
                          <li
                            key={`${item.agent}-${i}`}
                            className="flex items-center justify-between border-b border-stone-100 dark:border-stone-800/80 last:border-0 pb-1 last:pb-0"
                          >
                            <span className="text-stone-700 dark:text-stone-300">
                              {dict.waterAgent[item.agent].split(" (")[0]}
                            </span>
                            <span className="font-bold tabular-nums text-stone-900 dark:text-stone-100">
                              {formatNum(item.mash_amount ?? 0, 1)} {u}
                            </span>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>

                {/* Nachguss */}
                <div className="rounded-xl border border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900 p-3.5 space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-bold text-stone-800 dark:text-stone-100">
                      {tr("Nachguss", "Sparge Water")} ({formatNum(wb.sparge_water_l, 1)} L
                      {wb.underlet_water_l > 0
                        ? ` + ${formatNum(wb.underlet_water_l, 1)} L ${tr("Vorl.", "Und.")}`
                        : ""}
                      )
                    </span>
                    {wc?.sparge_residual_alkalinity_dh != null && (
                      <span
                        className={`text-[11px] font-medium tabular-nums ${
                          wc.sparge_residual_alkalinity_dh > 4.0
                            ? "text-amber-700 dark:text-amber-400"
                            : "text-stone-500 dark:text-stone-400"
                        }`}
                      >
                        RA {formatNum(wc.sparge_residual_alkalinity_dh, 1)} °dH
                      </span>
                    )}
                  </div>
                  {spargeSplitItems.length === 0 ? (
                    <p className="text-xs text-stone-400">
                      {tr("Keine Zusätze im Nachguss", "No sparge water additions")}
                    </p>
                  ) : (
                    <ul className="space-y-1 text-xs">
                      {spargeSplitItems.map((item, i) => {
                        const u = item.unit || waterAgentUnit(item.agent);
                        return (
                          <li
                            key={`${item.agent}-${i}`}
                            className="flex items-center justify-between border-b border-stone-100 dark:border-stone-800/80 last:border-0 pb-1 last:pb-0"
                          >
                            <span className="text-stone-700 dark:text-stone-300">
                              {dict.waterAgent[item.agent].split(" (")[0]}
                            </span>
                            <span className="font-bold tabular-nums text-stone-900 dark:text-stone-100">
                              {formatNum(item.sparge_amount ?? 0, 1)} {u}
                            </span>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                  {wc?.sparge_residual_alkalinity_dh != null &&
                    wc.sparge_residual_alkalinity_dh > 4.0 &&
                    wb.sparge_water_l > 0.5 && (
                      <div className="flex items-start gap-1.5 rounded-lg bg-amber-50 dark:bg-amber-950/40 px-2.5 py-1.5 text-[11px] text-amber-800 dark:text-amber-300">
                        <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                        <span>
                          {tr(
                            "Nachguss-Restalkalität ist erhöht (> 4 °dH). Leichtes Ansäuern verhindert Gerbstoff-Auslaugung beim Läutern.",
                            "Sparge residual alkalinity is high (> 4 °dH). Light acidification prevents tannin extraction during lautering."
                          )}
                        </span>
                      </div>
                    )}
                </div>
              </div>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}
