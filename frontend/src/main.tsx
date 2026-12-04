import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import BattleRoom from "./BattleRoom";
import "./style.css";

type Screen = "battle" | "village";
type Outcome = "approved" | "rejected";
type Job = { id: string; name: string; worker: string; start: string; finish: string; cost: number; currency: string; reason: string };
type Review = { status: Outcome; issues: { target_id: string; reason: string }[]; jobs?: Job[] };

function VillageExample({outcome}: {outcome: Outcome}) {
  const [review, setReview] = useState<Review>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch("/api/examples/village/" + outcome, {signal: controller.signal});
        if (!response.ok) throw new Error("Example unavailable");
        const value = await response.json();
        if (!controller.signal.aborted) setReview(value);
      } catch {
        if (!controller.signal.aborted) setError("Could not load this example. Check the API connection.");
      }
    }
    void load();
    return () => controller.abort();
  }, [outcome]);
  if (!review) return <p role="status">{error || "Loading example…"}</p>;
  return <section aria-live="polite"><p className="verdict">{review.status === "approved" ? "✓ Approved" : "Review required"}</p>
    {review.issues.map(issue => <article key={issue.target_id}><h2>Blocking issue</h2><p>{issue.reason}</p><small>Affected step · {issue.target_id}</small></article>)}
    {review.jobs?.map(job => <article key={job.id}><small>{job.worker}</small><h2>{job.name}</h2><p>{job.reason}</p><p>{job.cost.toLocaleString()} {job.currency} · {job.start.slice(11,16)}–{job.finish.slice(11,16)} UTC</p></article>)}
  </section>;
}

function App() {
  const [screen,setScreen] = useState<Screen>("battle");
  const [outcome,setOutcome] = useState<Outcome>("approved");
  function navigate(target: Screen) { setScreen(target); setOutcome("approved"); }
  const battle = screen === "battle";
  return <><header><strong>ORION</strong><span>Clash of Clans AI War Room</span></header><main>
    <nav aria-label="Workspace">{(["battle","village"] as const).map(target => <button key={target} aria-pressed={screen===target} onClick={() => navigate(target)}>{target==="battle" ? "Battle Room" : "Village Planner"}</button>)}</nav>
    <h1>{battle ? "Battle Room" : "Village Planner"}</h1>
    {battle ? <BattleRoom/> : <>
      <label>Sample scenario <select value={outcome} onChange={event => setOutcome(event.target.value as Outcome)}>
        <option value="approved">Available builders and lab</option>
        <option value="rejected">Queen upgrade overlaps war</option>
      </select></label>
      <VillageExample key={outcome} outcome={outcome}/>
    </>}
  </main></>;
}
createRoot(document.getElementById("root")!).render(<App/>);
