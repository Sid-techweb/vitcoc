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
type Sample = { snapshot: { sample: boolean; source: string; taken_at: string }; war: War; war_earlier: War };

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

  useEffect(() => {
    const controller = new AbortController();
    (async () => {
      try {
        const response = await fetch("/api/village/sample", { signal: controller.signal });
        if (!response.ok) throw new Error("sample unavailable");
        const value = await response.json();
        snapshot.current = value.snapshot;
        setSample(value);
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

  if (!sample) return <p role="status">{error || "Loading the sample village…"}</p>;
  const final = result?.schedule ?? null;
  const moved = Boolean(result?.revision);
  return <div className="village-workspace">
    <p className="sample-note">
      {sample.snapshot.sample ? "Sample village (labeled sample data, not your account)" : "Village snapshot"} · taken {when(sample.snapshot.taken_at)} · source {sample.snapshot.source}
    </p>
    <p>War window ({warLabel || "original war date"}): {when((activeWar ?? sample.war).start)} to {when((activeWar ?? sample.war).end)}. ORION only suggests upgrades. You start every one yourself.</p>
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
