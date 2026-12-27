import type { BrewStatus, Severity, WaterAgent } from "../api/types";

const LIQUID_WATER_AGENTS: ReadonlySet<string> = new Set<WaterAgent>([
  "milchsaeure_80",
  "salzsaeure_9",
  "salzsaeure_10",
  "phosphorsaeure_10",
  "phosphorsaeure_75",
  "phosphorsaeure_85",
  "schwefelsaeure_10",
  "calciumchlorid_33",
]);

const MINERAL_ACID_AGENTS: ReadonlySet<string> = new Set<WaterAgent>([
  "salzsaeure_9",
  "salzsaeure_10",
  "phosphorsaeure_10",
  "phosphorsaeure_75",
  "phosphorsaeure_85",
  "schwefelsaeure_10",
]);

export const WATER_ACID_AGENTS: readonly WaterAgent[] = [
  "milchsaeure_80",
  "salzsaeure_9",
  "salzsaeure_10",
  "phosphorsaeure_10",
  "phosphorsaeure_75",
  "phosphorsaeure_85",
  "schwefelsaeure_10",
];

export const WATER_SALT_AND_MALT_AGENTS: readonly WaterAgent[] = [
  "braugips",
  "calciumchlorid",
  "calciumchlorid_33",
  "bittersalz",
  "natron",
  "kochsalz",
  "sauermalz",
];

export function waterAgentUnit(agent: WaterAgent | string): "ml" | "g" {
  return LIQUID_WATER_AGENTS.has(agent) ? "ml" : "g";
}

export function isMineralAcid(agent: WaterAgent | string): boolean {
  return MINERAL_ACID_AGENTS.has(agent);
}

export function ebcToHex(ebc: number): string {
  const srm = Math.max(0, ebc / 1.97);
  const stops: Array<[number, string]> = [
    [1, "#FFE699"],
    [2, "#FFD878"],
    [3, "#FFCA5A"],
    [4, "#FFBF42"],
    [6, "#FBB123"],
    [8, "#F8A600"],
    [10, "#E58500"],
    [13, "#CF6900"],
    [17, "#BB5100"],
    [20, "#A63E00"],
    [24, "#8D2A00"],
    [29, "#6E1D00"],
    [35, "#4E1200"],
    [40, "#330B00"],
    [55, "#1A0602"],
  ];

  for (const [limit, hex] of stops) {
    if (srm <= limit) return hex;
  }
  return "#120402";
}

export function isLightEbc(ebc: number): boolean {
  return ebc < 22;
}

function activeLocale(): string {
  if (typeof document !== "undefined" && document.documentElement.lang === "en") {
    return "en-US";
  }
  return "de-DE";
}

export function formatNum(val: number | null | undefined, digits = 1): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "–";
  return val.toLocaleString(activeLocale(), {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "–";
  return d.toLocaleDateString(activeLocale(), {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
}

export function statusBadgeStyle(status: BrewStatus): string {
  switch (status) {
    case "geplant":
      return "bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-950/70 dark:text-sky-300 dark:border-sky-800";
    case "brautag":
      return "bg-orange-50 text-orange-800 border-orange-200 dark:bg-orange-950/70 dark:text-orange-300 dark:border-orange-800";
    case "gaerung":
      return "bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/70 dark:text-amber-300 dark:border-amber-800";
    case "reifung":
      return "bg-violet-50 text-violet-700 border-violet-200 dark:bg-violet-950/70 dark:text-violet-300 dark:border-violet-800";
    case "abgefuellt":
      return "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-300 dark:border-emerald-800";
    case "verbraucht":
      return "bg-stone-100 text-stone-600 border-stone-200 dark:bg-stone-800 dark:text-stone-300 dark:border-stone-700";
  }
}

export function reviewBadgeStyle(status: Severity): string {
  switch (status) {
    case "ok":
      return "bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-300 dark:border-emerald-800";
    case "hinweis":
      return "bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/70 dark:text-amber-300 dark:border-amber-800";
    case "warnung":
      return "bg-rose-50 text-rose-800 border-rose-200 dark:bg-rose-950/70 dark:text-rose-300 dark:border-rose-800";
  }
}

const STORED_LABEL_EN: Record<string, string> = {
  basismalz: "Base Malt",
  karamellmalz: "Caramel Malt",
  röstmalz: "Roasted Malt",
  roestmalz: "Roasted Malt",
  spezialmalz: "Specialty Malt",
  weizenmalz: "Wheat Malt",
  rohfrucht: "Adjunct Grain",
  sonstiges: "Other",
  pellets: "Pellets",
  dolden: "Whole Cones",
  extrakt: "Extract",
  aroma: "Aroma",
  bitter: "Bittering",
  universal: "Dual Purpose",
  obergärig: "Ale (Top-Fermenting)",
  untergärig: "Lager (Bottom-Fermenting)",
  weizen: "Wheat",
  sauer: "Sour / Wild",
  trocken: "Dry",
  flüssig: "Liquid",
  hoch: "High",
  mittel: "Medium",
  niedrig: "Low",
  klärmittel: "Fining",
  "zucker/honig": "Sugar / Honey",
  gewürz: "Spice",
  frucht: "Fruit",
  wasser: "Water",
  ungeschrotet: "Uncrushed",
  geschrotet: "Crushed",
  ok: "OK",
  hinweis: "Note",
  reklamation: "Issue / Claim",
};

/** Resolve an external shop link from a direct product URL or supplier search URL template. */
export function resolveShopUrl(
  productUrl: string | null | undefined,
  searchUrlTemplate: string | null | undefined,
  query: string
): string {
  const direct = (productUrl ?? "").trim();
  if (direct) return direct;
  const tpl = (searchUrlTemplate ?? "").trim();
  if (!tpl) return "";
  if (tpl.includes("{query}")) {
    return tpl.replace("{query}", encodeURIComponent(query.trim()));
  }
  return tpl;
}

export type BestBeforeState = "none" | "ok" | "soon" | "expired";

/** Classify a best-before ISO date relative to today (default warning window: 30 days). */
export function getBestBeforeState(
  isoDate: string | null | undefined,
  soonDays = 30
): BestBeforeState {
  if (!isoDate) return "none";
  const target = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(target.getTime())) return "none";
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const diffDays = Math.floor((target.getTime() - today.getTime()) / 86_400_000);
  if (diffDays < 0) return "expired";
  if (diffDays <= soonDays) return "soon";
  return "ok";
}

/** Translate stored German ingredient categories, types, and forms when UI language is English. */
export function translateStoredLabel(value: string | null | undefined, lang: "de" | "en"): string {
  const raw = (value ?? "").trim();
  if (!raw || lang === "de") return raw;
  return STORED_LABEL_EN[raw.toLowerCase()] ?? raw;
}

/** Derive general ingredient and allergen categories from a brew without exposing recipe amounts. */
export function buildBrewIngredientsSummary(
  brew: {
    malts: Array<{ name: string; category?: string }>;
    hops: Array<unknown>;
    yeasts: Array<unknown>;
    miscs: Array<unknown>;
  },
  lang: "de" | "en"
): string {
  const items: string[] = [lang === "en" ? "Brewing water" : "Brauwasser"];
  let hasBarley = false;
  let hasWheat = false;
  let hasRye = false;
  let hasSpelt = false;
  let hasOats = false;
  let hasCorn = false;
  let hasRice = false;
  let hasBuckwheat = false;
  let hasOtherMalt = false;

  for (const m of brew.malts) {
    const text = `${m.name} ${m.category ?? ""}`.toLowerCase();
    let matchedNonBarley = false;
    if (text.includes("weizen") || text.includes("wheat")) {
      hasWheat = true;
      matchedNonBarley = true;
    }
    if (text.includes("roggen") || text.includes("rye")) {
      hasRye = true;
      matchedNonBarley = true;
    }
    if (text.includes("dinkel") || text.includes("spelt")) {
      hasSpelt = true;
      matchedNonBarley = true;
    }
    if (text.includes("hafer") || text.includes("oat")) {
      hasOats = true;
      matchedNonBarley = true;
    }
    if (text.includes("mais") || text.includes("corn") || text.includes("maize")) {
      hasCorn = true;
      matchedNonBarley = true;
    }
    if (text.includes("reis") || text.includes("rice")) {
      hasRice = true;
      matchedNonBarley = true;
    }
    if (text.includes("buchweizen") || text.includes("buckwheat")) {
      hasBuckwheat = true;
      matchedNonBarley = true;
    }

    if (text.includes("gerste") || text.includes("barley")) {
      hasBarley = true;
    } else if (!matchedNonBarley) {
      if (
        [
          "pils",
          "münch",
          "munich",
          "wiener",
          "vienna",
          "pale",
          "maris",
          "cara",
          "crystal",
          "röst",
          "roast",
          "black",
          "chocolate",
          "melanoid",
          "sauer",
          "acidulated",
          "amber",
          "biscuit",
          "abbey",
          "malz",
          "malt",
        ].some((k) => text.includes(k))
      ) {
        hasBarley = true;
      } else {
        hasOtherMalt = true;
      }
    }
  }

  const grains: Array<[boolean, string, string]> = [
    [hasBarley, "Gerstenmalz", "barley malt"],
    [hasWheat, "Weizenmalz", "wheat malt"],
    [hasRye, "Roggenmalz", "rye malt"],
    [hasSpelt, "Dinkelmalz", "spelt malt"],
    [hasOats, "Hafer", "oats"],
    [hasCorn, "Mais", "corn"],
    [hasRice, "Reis", "rice"],
    [hasBuckwheat, "Buchweizen", "buckwheat"],
    [hasOtherMalt, "Malz", "malt"],
  ];
  for (const [present, deName, enName] of grains) {
    if (present) items.push(lang === "en" ? enName : deName);
  }
  if (brew.hops.length > 0) items.push(lang === "en" ? "hops" : "Hopfen");
  if (brew.yeasts.length > 0) items.push(lang === "en" ? "yeast" : "Hefe");
  if (brew.miscs.length > 0) items.push(lang === "en" ? "other ingredients" : "weitere Zutaten");
  return items.join(", ");
}
