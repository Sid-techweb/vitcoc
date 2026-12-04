import React, { useEffect, useRef, useState } from "react";

type War = { start: string; end: string };
type Job = {
  id: string; name: string; kind: string; worker: string | null; resource: string; cost: number;
  start: string | null; finish: string | null; status: "scheduled" | "waiting"; reason: string; preview: boolean;
};
type Schedule = { created_at: string; jobs: Job[]; remaining: Record<string, number>; assumptions: string[] };
type Issue = { job_id: string; code: string; reason: string; severity: "blocking" | "warning" };
type Review = { status: "approved" | "rejected"; issues: Issue[]; checks: string[] };
type Hero = { item: string; available_for_war: boolean; reason: string };
type PlanResult = {
  mode: "live" | "fixture"; status: "approved" | "rejected"; schedule: Schedule | null; proposal: Schedule;
  review: Review; revision: Schedule | null; revision_review: Review | null; hero_availability: Hero[];
  timings_ms: Record<string, number>;
};
type Unmapped = { section: string; data: number; lvl: number };
type SnapshotInfo = { sample: boolean; source: string; taken_at: string; town_hall?: number };
type Sample = { export: unknown;  snapshot: SnapshotInfo; war: War; war_earlier: War };

const when = (value: string | null) => value
  ? new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "long" })
  : "waiting for funds";

function Issues({ title, review }: { title: string; review: Review }) {
  return <article>
    <h3>{title}: {review.status === "approved" ? "approved" : "blocked"}</h3>
    {review.issues.length === 0 ? <p>No issues found.</p> : <ul>
      {review.issues.map((issue, index) => <li key={index}>
        <strong>{issue.severity === "blocking" ? "Blocking" : "Warning"}</strong> · {issue.job_id} · {issue.reason}
      </li>)}
    </ul>}
  </article>;
}

function Jobs({ schedule }: { schedule: Schedule }) {
  return <div className="village-jobs">
    {schedule.jobs.map(job => <article key={job.id}>
      <small>{job.worker ?? "No worker yet"} · {job.status === "scheduled" ? "Scheduled" : "Waiting"} · Preview only</small>
      <h3>{job.name}</h3>
      <p>{job.reason}</p>
      <p>{job.cost.toLocaleString()} {job.resource} · starts {when(job.start)}{job.finish ? ` · finishes ${when(job.finish)}` : ""}</p>
    </article>)}
    <small>Left after every job (no future income assumed): {Object.entries(schedule.remaining).map(([k, v]) => `${v.toLocaleString()} ${k}`).join(" · ")}</small>
  </div>;
}

export default function VillagePlanner() {
  const [sample, setSample] = useState<Sample>();
  const [result, setResult] = useState<PlanResult>();
  const [warLabel, setWarLabel] = useState("");
  const [activeWar, setActiveWar] = useState<War>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const request = useRef(0);
  const snapshot = useRef<unknown>(null);
  const [info, setInfo] = useState<SnapshotInfo>();
  const [exportText, setExportText] = useState("");
  const [resources, setResources] = useState({ gold: "", elixir: "", dark_elixir: "" });
  const [imported, setImported] = useState<{ unmapped: Unmapped[]; notes: string[] }>();
  const [importError, setImportError] = useState("");
  const [importing, setImporting] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    (async () => {
      try {
        const response = await fetch("/api/village/sample", { signal: controller.signal });
        if (!response.ok) throw new Error("sample unavailable");
        const value = await response.json();
        snapshot.current = value.snapshot;
        setInfo(value.snapshot);
        setSample(value);
        setResources({ gold: String(value.snapshot.resources?.gold ?? ""), elixir: String(value.snapshot.resources?.elixir ?? ""), dark_elixir: String(value.snapshot.resources?.dark_elixir ?? "") });
      } catch {
        if (!controller.signal.aborted) setError("Could not load the sample village. Check the API connection.");
      }
    })();
    return () => controller.abort();
  }, []);

  async function plan(war: War, label: string, previous?: Schedule | null) {
    const id = ++request.current;
    setBusy(true); setError("");
    try {
      const response = await fetch("/api/village/plan", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ snapshot: snapshot.current, war, ...(previous ? { previous } : {}) }),
      });
      if (!response.ok) throw new Error("Planner returned " + response.status);
      const value: PlanResult = await response.json();
      if (id !== request.current) return; // a newer request superseded this one
      setResult(value); setWarLabel(label); setActiveWar(war);
    } catch (problem) {
      if (id === request.current) setError(problem instanceof Error ? problem.message : "Planner unavailable");
    } finally {
      if (id === request.current) setBusy(false);
    }
  }

  async function importVillage() {
    setImportError(""); setImported(undefined);
    let exportJson: unknown;
    try { exportJson = JSON.parse(exportText); } catch { setImportError("That is not valid JSON. Paste the full Data Export from the game."); return; }
    const numbers = { gold: Number(resources.gold), elixir: Number(resources.elixir), dark_elixir: Number(resources.dark_elixir) };
    if (Object.values(numbers).some(n => !Number.isFinite(n) || n < 0)) { setImportError("Enter your Gold, Elixir and Dark Elixir as numbers. The game export does not include them."); return; }
    setImporting(true);
    try {
      const response = await fetch("/api/village/import", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ export: exportJson, resources: numbers, source: "export" }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Import failed (" + response.status + ")");
      request.current++; // any plan still in flight belongs to the old village
      snapshot.current = body.snapshot; setInfo(body.snapshot);
      setResult(undefined); setActiveWar(undefined); setWarLabel("");
      setImported({ unmapped: body.unmapped, notes: body.notes });
    } catch (problem) {
      setImportError(problem instanceof Error ? problem.message : "Import failed");
    } finally { setImporting(false); }
  }

  if (!sample) return <p role="status">{error || "Loading the sample village…"}</p>;
  const final = result?.schedule ?? null;
  const moved = Boolean(result?.revision);
  return <div className="village-workspace">
    <p className="sample-note">
      {info?.sample ? "Sample village (labeled sample data, not your account)" : "Your imported village"} · taken {when(info?.taken_at ?? sample.snapshot.taken_at)} · source {info?.source ?? sample.snapshot.source}{info?.town_hall ? ` · Town Hall ${info.town_hall}` : ""}
    </p>
    <p>War window ({warLabel || "original war date"}): {when((activeWar ?? sample.war).start)} to {when((activeWar ?? sample.war).end)}. ORION only suggests upgrades. You start every one yourself.</p>
    <details>
      <summary>Import your own village (in-game Data Export)</summary>
      <p>In the game: Settings, More Settings, Data Export, then paste the JSON below. The export has no resource balances, so enter them yourself.</p>
      <label>Data Export JSON <textarea rows={6} value={exportText} onChange={event => setExportText(event.target.value)} /></label>
      <label>Gold <input inputMode="numeric" value={resources.gold} onChange={event => setResources({ ...resources, gold: event.target.value })} /></label>
      <label>Elixir <input inputMode="numeric" value={resources.elixir} onChange={event => setResources({ ...resources, elixir: event.target.value })} /></label>
      <label>Dark Elixir <input inputMode="numeric" value={resources.dark_elixir} onChange={event => setResources({ ...resources, dark_elixir: event.target.value })} /></label>
      <div className="actions">
        <button type="button" onClick={() => setExportText(JSON.stringify(sample.export, null, 1))}>Load sample export</button>
        <button type="button" className="primary-action" disabled={importing || !exportText.trim()} onClick={() => void importVillage()}>{importing ? "Importing…" : "Import village"}</button>
      </div>
      {importError && <p role="alert">{importError}</p>}
      {imported && <div role="status">
        <p>Imported. Town Hall {info?.town_hall ?? "?"}. Resources were typed by you.</p>
        {imported.notes.map((note, index) => <p key={index}>{note}</p>)}
        {imported.unmapped.length > 0 && <p>Not recognized and ignored: {imported.unmapped.map(item => `${item.section} #${item.data} (level ${item.lvl})`).join(", ")}.</p>}
      </div>}
    </details>
    <div className="actions">
      <button className="primary-action" disabled={busy} onClick={() => void plan(sample.war, "original war date")}>
        {busy ? "Planning…" : "Plan upgrades for this war"}
      </button>
      <button disabled={busy || !final} onClick={() => void plan(sample.war_earlier, "earlier war date", final)}>
        Move war date earlier
      </button>
    </div>
    {error && <p role="alert">{error}</p>}
    {result && <section aria-live="polite" aria-label="Village review">
      <p className="verdict">{result.status === "approved" ? "✓ Approved" : "Plan blocked"} · {result.mode === "fixture" ? "Fixture output" : "Computed by the Python planner"} · {warLabel}</p>
      {result.review.issues.length > 0 || moved ? <Issues title={moved ? "Chief Reviewer, first check" : "Chief Reviewer"} review={result.review} /> : <Issues title="Chief Reviewer" review={result.review} />}
      {result.revision_review && <Issues title="After revision" review={result.revision_review} />}
      {final ? <Jobs schedule={final} /> : <p role="alert">No schedule was approved. See the blocking issues above.</p>}
      <article>
        <h3>Hero availability for the war</h3>
        <ul>{result.hero_availability.map(hero => <li key={hero.item}>{hero.item}: {hero.available_for_war ? "available" : "unavailable"} · {hero.reason}</li>)}</ul>
      </article>
      <small>Plan and review took {Object.values(result.timings_ms).reduce((a, b) => a + b, 0).toFixed(1)} ms.</small>
    </section>}
  </div>;
}
