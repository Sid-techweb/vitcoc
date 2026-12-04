import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

type Screen = "battle" | "village";
type Outcome = "approved" | "rejected";
type Step = { id: string; trigger: string; callout: string };
type Job = { id: string; name: string; worker: string; start: string; finish: string; cost: number; currency: string; reason: string };
type Review = { status: Outcome; issues: { target_id: string; reason: string }[]; steps?: Step[]; jobs?: Job[] };

function Example({screen, outcome}: {screen: Screen; outcome: Outcome}) {
  const [review, setReview] = useState<Review>();
  const [error, setError] = useState("");
  const [step, setStep] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch("/api/examples/" + screen + "/" + outcome, {signal: controller.signal});
        if (!response.ok) throw new Error("Example unavailable");
        const value = await response.json();
        if (!controller.signal.aborted) setReview(value);
      } catch {
        if (!controller.signal.aborted) setError("Could not load this example. Check the API connection.");
      }
    }
    void load();
    return () => controller.abort();
  }, [screen, outcome]);
  if (!review) return <p role="status">{error || "Loading example…"}</p>;
  const steps = review.steps || [];
  const next = steps[step];
  return <section aria-live="polite"><p className="verdict">{review.status === "approved" ? "✓ Approved" : "Review required"}</p>
    {review.issues.map(issue => <article key={issue.target_id}><h2>Blocking issue</h2><p>{issue.reason}</p><small>Affected step · {issue.target_id}</small></article>)}
    {review.status === "approved" && screen === "battle" && <article><small>Player-triggered callouts</small>
      <h2>{step ? steps[step-1].callout : "Ready for the raid"}</h2>
      {next && <button onClick={() => setStep(step+1)}>{next.trigger}</button>}
    </article>}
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
    <label>Sample scenario <select value={outcome} onChange={event => setOutcome(event.target.value as Outcome)}>
      <option value="approved">{battle ? "Queen available" : "Available builders and lab"}</option>
      <option value="rejected">{battle ? "Queen unavailable" : "Queen upgrade overlaps war"}</option>
    </select></label>
    <Example key={screen+outcome} screen={screen} outcome={outcome}/>
  </main></>;
}
createRoot(document.getElementById("root")!).render(<App/>);
