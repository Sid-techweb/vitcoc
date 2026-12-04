// Village Planner client: types for the /api/village endpoints plus the pure input rules the screen relies on.

export type War = { start: string; end: string };
export type Resources = { gold: number; elixir: number; dark_elixir: number };
export type Job = {
  id: string;
  name: string;
  kind: string;
  worker: string | null;
  resource: string;
  cost: number;
  start: string | null;
  finish: string | null;
  status: "scheduled" | "waiting";
  reason: string;
  preview: boolean;
};
export type Ore = { shiny: number; glowy: number; starry: number };
export type EquipmentUpgrade = { id: string; equipment: string; name: string; hero: string | null; from_level: number; to_level: number; shiny: number; glowy: number; starry: number; reason: string };
export type MagicItemUse = { id: string; item: string; name: string; target: string; use_by: string; effect: string; reason: string };
export type Schedule = {
  created_at: string; jobs: Job[]; remaining: Resources; assumptions: string[];
  equipment?: EquipmentUpgrade[]; ore_remaining?: Ore | null; magic_items?: MagicItemUse[];
};

/** The magic items the planner can use, with the label shown next to the count box. Everything else is ignored, not guessed. */
export const MAGIC_ITEMS = [
  ["book-of-heroes", "Book of Heroes"],
  ["book-of-everything", "Book of Everything"],
  ["hammer-of-heroes", "Hammer of Heroes"],
] as const;

/** Blank ore boxes mean "not entered" (no equipment is planned); if any is typed, all three must be whole numbers. */
export function parseOre(raw: { shiny: string; glowy: string; starry: string }): { ok: true; value: Ore | null } | { ok: false; error: string } {
  const vals = [raw.shiny, raw.glowy, raw.starry].map((v) => v.trim().replace(/[,\s_]/g, ""));
  if (vals.every((v) => v === "")) return { ok: true, value: null };
  if (vals.some((v) => !/^\d{1,8}$/.test(v))) return { ok: false, error: "Enter shiny, glowy and starry ore as whole numbers (0 if none), or leave all three blank." };
  return { ok: true, value: { shiny: Number(vals[0]), glowy: Number(vals[1]), starry: Number(vals[2]) } };
}

/** Counts of the magic items the player really holds; blank or 0 means none. */
export function parseMagic(raw: Record<string, string>): { ok: true; value: Record<string, number> } | { ok: false; error: string } {
  const out: Record<string, number> = {};
  for (const [id, text] of Object.entries(raw)) {
    const t = text.trim();
    if (t === "" || t === "0") continue;
    if (!/^\d{1,3}$/.test(t)) return { ok: false, error: "Magic item counts must be whole numbers." };
    out[id] = Number(t);
  }
  return { ok: true, value: out };
}
export type Issue = { job_id: string; code: string; reason: string; severity: "blocking" | "warning" };
export type Review = { status: "approved" | "rejected"; issues: Issue[]; checks: string[] };
export type Hero = { item: string; available_for_war: boolean; reason: string };
export type PlanResult = {
  mode: "live" | "fixture";
  status: "approved" | "rejected";
  schedule: Schedule | null;
  proposal: Schedule;
  review: Review;
  revision: Schedule | null;
  revision_review: Review | null;
  hero_availability: Hero[];
  timings_ms: Record<string, number>;
};
export type Snapshot = {
  sample: boolean;
  source: string;
  taken_at: string;
  town_hall?: number;
  resources?: Resources;
};
export type Unmapped = { section: string; data: number; lvl: number };
export type Sample = { export: unknown; snapshot: Snapshot; war: War; war_earlier: War };
export type ImportResult = { snapshot: Snapshot; unmapped: Unmapped[]; notes: string[] };

/* ---------------------------------------------------------------- input rules */

export type Balance = { ok: true; value: number } | { ok: false; error: string };

/** A blank field is a missing balance. An explicitly typed 0 is a real balance. */
export function parseBalance(label: string, text: string): Balance {
  const t = text.trim().replace(/[,\s]/g, "");
  if (t === "") return { ok: false, error: `${label} is empty. Enter your balance, or 0 if you have none.` };
  if (!/^\d+$/.test(t)) return { ok: false, error: `${label} must be a whole number, with no minus sign or decimals.` };
  const value = Number(t);
  if (!Number.isSafeInteger(value)) return { ok: false, error: `${label} is too large.` };
  return { ok: true, value };
}

export function parseBalances(raw: { gold: string; elixir: string; dark_elixir: string }):
  | { ok: true; value: Resources }
  | { ok: false; errors: Record<keyof Resources, string | null> } {
  const g = parseBalance("Gold", raw.gold);
  const e = parseBalance("Elixir", raw.elixir);
  const d = parseBalance("Dark Elixir", raw.dark_elixir);
  if (g.ok && e.ok && d.ok) return { ok: true, value: { gold: g.value, elixir: e.value, dark_elixir: d.value } };
  return { ok: false, errors: { gold: g.ok ? null : g.error, elixir: e.ok ? null : e.error, dark_elixir: d.ok ? null : d.error } };
}

/** Both times are required and the end must be after the start. Returns a message, or null when valid. */
export function warWindowError(startLocal: string, endLocal: string): string | null {
  if (!startLocal || !endLocal) return "Enter both the war start and the war end.";
  const start = new Date(startLocal).getTime();
  const end = new Date(endLocal).getTime();
  if (Number.isNaN(start) || Number.isNaN(end)) return "The war start or end is not a valid date and time.";
  if (end <= start) return "The war end must be after the war start.";
  return null;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** ISO instant -> the `YYYY-MM-DDTHH:mm` string a datetime-local input wants, in the browser's time zone. */
export function toLocalInput(iso: string): string {
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** datetime-local value (browser time zone) -> timezone-aware ISO instant, which the API requires. */
export function fromLocalInput(local: string): string {
  return new Date(local).toISOString();
}

export function timeZoneLabel(at: Date = new Date()): string {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "local time";
  const offset = new Intl.DateTimeFormat(undefined, { timeZoneName: "shortOffset" })
    .formatToParts(at)
    .find((p) => p.type === "timeZoneName")?.value;
  return offset ? `${zone} (${offset})` : zone;
}

/** Local date and time including the zone name. (`timeStyle` cannot be combined with `timeZoneName`.) */
export const when = (value: string | null): string =>
  value ? new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "long" }) : "waiting for funds";

/* ---------------------------------------------------------------- API */

async function send<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new Error("The server is not responding. Check that the backend is running and try again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(describeError(data, res.status));
  return data as T;
}

/** FastAPI errors are either a string or a list of {loc,msg}; turn both into one readable sentence. */
export function describeError(data: unknown, status: number): string {
  const detail = (data as { detail?: unknown })?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).filter((x) => x !== "body").join(".")}: ${d.msg ?? "invalid"}`)
      .join("; ");
  }
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  return status === 429 ? "Too many requests. Wait a moment and try again." : `The request failed (HTTP ${status}).`;
}

export const getSample = (signal?: AbortSignal) => send<Sample>("/api/village/sample", undefined, signal);

export const importVillage = (
  exportJson: unknown, resources: Resources, source: "export" | "sample",
  extra: { ore?: Ore | null; magic_items?: Record<string, number> } = {},
) =>
  send<ImportResult>("/api/village/import", {
    export: exportJson, resources, source,
    ...(extra.ore ? { ore: extra.ore } : {}),
    ...(extra.magic_items && Object.keys(extra.magic_items).length ? { magic_items: extra.magic_items } : {}),
  });

export const planVillage = (snapshot: unknown, war: War, previous?: Schedule | null) =>
  send<PlanResult>("/api/village/plan", { snapshot, war, ...(previous ? { previous } : {}) });

/* ---------------------------------------------------------------- remembered village (survives a refresh) */

const SAVED_KEY = "orion:village:v1";
export type Saved = {
  snapshot: Snapshot;
  startLocal: string;
  endLocal: string;
  imported: Pick<ImportResult, "notes" | "unmapped"> | null;
  result: PlanResult | null;
  resultWar: War | null;
};

/** The player's last snapshot, war window and result, or null if nothing (or something unreadable) is stored. */
export function loadSaved(storage: Pick<Storage, "getItem"> = localStorage): Saved | null {
  try {
    const raw = storage.getItem(SAVED_KEY);
    if (!raw) return null;
    const s = JSON.parse(raw) as Saved;
    return s && typeof s === "object" && s.snapshot && typeof s.snapshot.taken_at === "string" ? s : null;
  } catch {
    return null;
  }
}

export function saveVillage(s: Saved, storage: Pick<Storage, "setItem"> = localStorage): void {
  try {
    storage.setItem(SAVED_KEY, JSON.stringify(s));
  } catch {
    /* storage full or blocked: the screen still works, it just will not be remembered */
  }
}

export function clearSaved(storage: Pick<Storage, "removeItem"> = localStorage): void {
  try {
    storage.removeItem(SAVED_KEY);
  } catch {
    /* nothing to clear */
  }
}

/* ---------------------------------------------------- hero availability to Attack */
const slug = (name: string) => name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

/** The heroes the Village plan says cannot fight, keyed by hero id, with the planner's own reason. */
export const unavailableHeroes = (heroes: Hero[]): Record<string, string> =>
  Object.fromEntries(heroes.filter((h) => !h.available_for_war).map((h) => [slug(h.item), h.reason || "upgrading"]));

/** Tell the current Attack project which heroes are busy, so its plan is re-reviewed. Best effort: the Village screen never waits on it. */
export async function syncHeroesToAttack(heroes: Hero[], war: War, projectId: string | null): Promise<boolean> {
  if (!projectId) return false;
  try {
    const res = await fetch(`/api/projects/${projectId}/war`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ unavailable_heroes: unavailableHeroes(heroes), source: "village", war_start: war.start, war_end: war.end }),
    });
    return res.ok;
  } catch {
    return false;
  }
}
