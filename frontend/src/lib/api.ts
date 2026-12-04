// Typed client for the Clash AI backend. Every call reports real backend state; nothing is mocked.

export type Kind = "attack" | "build";

export interface Screenshot {
  filename: string;
  content_type: string;
  width: number;
  height: number;
  bytes: number;
  sha256: string;
  uploaded_at: string;
  url: string;
}

export interface Project {
  id: string;
  kind: Kind;
  created_at: string;
  updated_at: string;
  screenshot: Screenshot | null;
  army: ProjectArmy | null;
  town_hall?: number | null;
  enemy_town_hall?: number | null;
}

/* ---- the player's own army (validated on the server against the Town Hall data) ---- */
export interface Slot {
  id: string;
  count: number;
  level: number;
}
export interface ArmyBuildings {
  barracks: number;
  dark_barracks: number;
  spell_factory: number;
  laboratory: number;
  camp_levels: number[];
  workshop?: number;
  dark_spell_factory?: number | null;
}
export interface Army {
  name: string;
  town_hall: number;
  buildings: ArmyBuildings;
  troops: Slot[];
  spells: Slot[];
  cc_troops: Slot[];
  cc_spells: Slot[];
  sieges?: Slot[];
  king_level: number | null;
  heroes: Record<string, number>;
}
export interface Issue {
  severity: "error" | "warning";
  code: string;
  field: string;
  message: string;
}
export interface ArmyReport {
  valid: boolean;
  issues: Issue[];
  totals: {
    housing_used: number;
    housing_cap: number;
    spell_used: number;
    spell_cap: number;
    cc_used: number;
    cc_cap: number;
    cc_spell_used: number;
    cc_spell_cap: number;
  };
}
export interface SavedArmy {
  id: string;
  created_at: string;
  updated_at: string;
  army: Army;
}
export interface ProjectArmy {
  source_id: string | null;
  attached_at: string;
  army: Army;
}

export interface Capabilities {
  milestone: string;
  upload: boolean;
  army_builder: boolean;
  detection: boolean;
  corrections: boolean;
  analysis: boolean;
  strategy: boolean;
  attack_plan: boolean;
  layout_generation: boolean;
  upcoming: Record<string, string>;
  limits: { max_bytes: number; min_side: number; max_side: number; types: string[] };
}

export type Step = "detect" | "analysis" | "strategy" | "plan" | "layout";

export type StepResult =
  | { status: "ok"; data: unknown }
  | { status: "not_implemented"; detail: string; milestone: string };

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

async function detail(res: Response): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body.detail === "string") return body.detail;
    if (typeof body.detail?.message === "string") return body.detail.message;
    if (Array.isArray(body.detail)) return "The request was not valid.";
  } catch {
    /* not JSON */
  }
  return `The server answered ${res.status}.`;
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError("Cannot reach the Clash AI server. Check that the backend is running.", 0);
  }
  if (!res.ok) throw new ApiError(await detail(res), res.status);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});
export const validateArmy = (a: Army, signal?: AbortSignal) =>
  call<ArmyReport>("/api/armies/validate", { ...json("POST", a), signal });
export const listArmies = () => call<SavedArmy[]>("/api/armies");
export const createArmy = (a: Army) => call<SavedArmy>("/api/armies", json("POST", a));
export const updateArmy = (id: string, a: Army) => call<SavedArmy>(`/api/armies/${id}`, json("PUT", a));
export const duplicateArmy = (id: string) => call<SavedArmy>(`/api/armies/${id}/duplicate`, { method: "POST" });
export const deleteArmy = (id: string) => call<void>(`/api/armies/${id}`, { method: "DELETE" });
export const attachArmy = (pid: string, army: Army, sourceId: string | null) =>
  call<Project>(`/api/projects/${pid}/army`, json("PUT", { army, source_id: sourceId }));

export const getCapabilities = () => call<Capabilities>("/api/capabilities");
export const getProject = (id: string) => call<Project>(`/api/projects/${id}`);
export const deleteProject = (id: string) => call<void>(`/api/projects/${id}`, { method: "DELETE" });

/** Upload with progress (fetch has no upload progress, so XHR). Resolves with the stored project. */
export function sendScreenshot(
  file: File,
  opts: { kind: Kind; projectId?: string; onProgress?: (fraction: number) => void; signal?: AbortSignal },
): Promise<Project> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const form = new FormData();
    form.append("file", file, file.name);
    if (opts.projectId) xhr.open("PUT", `/api/projects/${opts.projectId}/screenshot`);
    else {
      form.append("kind", opts.kind);
      xhr.open("POST", "/api/projects");
    }
    xhr.upload.onprogress = (e) => e.lengthComputable && opts.onProgress?.(e.loaded / e.total);
    xhr.onload = () => {
      let body: { detail?: unknown } = {};
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* keep empty */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as Project);
      else
        reject(
          new ApiError(typeof body.detail === "string" ? body.detail : `Upload failed (${xhr.status}).`, xhr.status),
        );
    };
    xhr.onerror = () => reject(new ApiError("Upload failed: the server could not be reached.", 0));
    xhr.onabort = () => reject(new ApiError("Upload cancelled.", -1));
    opts.signal?.addEventListener("abort", () => xhr.abort());
    xhr.send(form);
  });
}

/* ---- detection (Scout) and attack plan (Battle) ---- */
export interface Detection {
  id: string;
  building_type: string;
  box: [number, number, number, number]; // normalised 0..1 in the original image
  level: number | null;
  confidence: number | null;
  certainty: string;
}
export interface DetectionResult {
  scan_id: string;
  mode: "model" | "fixture";
  image: { width: number; height: number };
  detections: Detection[];
  enemy_town_hall: { level: number | null };
  warnings: string[];
}
export interface PlanIssue {
  code: string;
  step_id: string | null;
  severity: "blocker" | "warning" | "info";
  reason: string;
}
export interface PlanStep {
  id: string;
  trigger: string;
  callout: string;
  marker_ids: string[];
  consumes: { troops: Record<string, number>; spells: Record<string, number>; heroes: string[]; abilities: string[] };
}
export interface PlanResult {
  status: "approved" | "blocked";
  output_source: "model" | "fixture";
  model: string | null;
  plan: {
    army: { troops: Record<string, number>; spells: Record<string, number>; heroes: string[] };
    entry: { side: string; marker_id: string | null; description: string };
    funnel: { description: string; marker_ids: string[] };
    rationale: string;
    steps: PlanStep[];
  };
  issues: PlanIssue[];
  blocker_reason: string | null;
  revision_count: number;
  timing: { total_ms: number; model_calls: number };
}

const optional = async <T>(path: string): Promise<T | null> => {
  try {
    return await call<T>(path);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }
};
export const getDetection = (id: string) => optional<DetectionResult>(`/api/projects/${id}/detect`);
export const detectBuildings = (id: string) => call<DetectionResult>(`/api/projects/${id}/detect`, { method: "POST" });
export const getPlan = (id: string) => optional<PlanResult>(`/api/projects/${id}/plan`);
export const generatePlan = (id: string, enemyTownHall: number | null) =>
  call<PlanResult>(`/api/projects/${id}/plan`, json("POST", { enemy_town_hall: enemyTownHall }));

/** Run a workflow step. Steps the backend has not implemented come back as "not_implemented", never as data. */
export async function runStep(id: string, step: Step): Promise<StepResult> {
  let res: Response;
  try {
    res = await fetch(`/api/projects/${id}/${step}`, { method: "POST" });
  } catch {
    throw new ApiError("Cannot reach the Clash AI server. Check that the backend is running.", 0);
  }
  if (res.status === 501) {
    const body = await res.json();
    return { status: "not_implemented", detail: body.detail, milestone: body.milestone };
  }
  if (!res.ok) throw new ApiError(await detail(res), res.status);
  return { status: "ok", data: await res.json() };
}

/* ---- own-base analysis and generated base ---- */
export interface Metric {
  key: string;
  label: string;
  value: string;
  good: boolean | null;
}
export interface Analysis {
  enough: boolean;
  message: string;
  metrics: Metric[];
  strengths: string[];
  weaknesses: string[];
  counts: Record<string, number>;
  town_hall?: number | null;
  town_hall_note?: string;
  detections?: number;
}
export interface PlacedBuilding {
  id: string;
  name: string;
  group: string;
  x: number;
  y: number;
  w: number;
  h: number;
  level: number;
  sprite: string | null;
}
export interface Layout {
  seed: number;
  grid: number;
  buildings: PlacedBuilding[];
  walls: [number, number][];
  report: { valid: boolean; issues: string[]; counts: Record<string, number>; walls: number; wall_cap: number };
  analysis: Analysis;
  comparison?: { town_hall: number; same_town_hall: boolean; uploaded: Analysis | null; generated: Analysis };
}
export const analyseBase = (id: string, townHall: number | null) =>
  call<Analysis>(`/api/projects/${id}/analysis`, json("POST", { town_hall: townHall }));
export const getAnalysis = (id: string) => optional<Analysis>(`/api/projects/${id}/analysis`);
export const generateLayout = (id: string) => call<Layout>(`/api/projects/${id}/layout`, json("POST", {}));
export const getLayout = (id: string) => optional<Layout>(`/api/projects/${id}/layout`);

/* ---- war room: the enemy Town Hall, the resumable job and the saved callout ---- */
export interface Job {
  id: string;
  status: "queued" | "running" | "waiting_input" | "retrying" | "succeeded" | "failed" | "stale";
  stage: string | null;
  completed: string[];
  attempt: number;
  error?: string | null;
  recoverable?: boolean;
  retry_at?: string | null;
  missing?: string[];
  progress?: string;
}
export interface JobState { job: Job | null; needs: string[]; stages: string[] }
export const getJob = (id: string) => call<JobState>(`/api/projects/${id}/job`);
export const runJob = (id: string) => call<Job>(`/api/projects/${id}/run`, { method: "POST" });
export const retryJob = (id: string) => call<Job>(`/api/projects/${id}/job/retry`, { method: "POST" });
export const setEnemyTownHall = (id: string, th: number) => call<Project>(`/api/projects/${id}/enemy-town-hall`, json("PUT", { town_hall: th }));
export const setOwnTownHall = (id: string, th: number) => call<Project>(`/api/projects/${id}/town-hall`, json("PUT", { town_hall: th }));
export const saveCallout = (id: string, step_id: string | null, done: string[]) =>
  call<{ step_id: string | null; done: string[] }>(`/api/projects/${id}/callout`, json("PUT", { step_id, done }));
export const getCallout = (id: string) => optional<{ step_id: string | null; done: string[] }>(`/api/projects/${id}/callout`);

export interface StrategyOption { id: string; name: string; score: number; idea: string; fits: string[]; concerns: string[]; uses: string[]; core: string[]; housing_share: number }
export interface StrategyResult { recommended: string | null; options: StrategyOption[]; notes: string[]; attacker_town_hall?: number; enemy_town_hall?: number; town_hall_gap?: number }
export const getStrategy = (id: string) => optional<StrategyResult>(`/api/projects/${id}/strategy`);
export const chooseStrategy = (id: string, strategy: string | null) => call<Project>(`/api/projects/${id}/strategy-choice`, json("PUT", { strategy }));

export interface MapState { missing: string[]; needs: string[]; ready: boolean; saved_edits: { edits: Record<string, unknown>[]; acknowledged_missing?: string[] }; warnings: string[] }
export const getMap = (id: string) => optional<MapState>(`/api/projects/${id}/map`);
export const saveMapEdits = (id: string, edits: Record<string, unknown>[], acknowledged_missing: string[]) =>
  call<Project>(`/api/projects/${id}/map`, json("PUT", { edits, acknowledged_missing }));
