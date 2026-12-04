import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import BattleRoom from "./BattleRoom";
import WarMap from "./WarMap";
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
  return <><header className="topbar"><a className="brand" href="#" aria-label="ORION home"><span className="brand-shield" aria-hidden="true">O</span><span><strong>ORION</strong><small>CLASH OF CLANS · AI WAR ROOM</small></span></a><span className="header-note">PLAN SMART. RAID READY.</span><span className="chief-badge">WAR ROOM WIZARDS</span></header><main>
    <nav aria-label="Workspace">{(["battle","village"] as const).map(target => <button key={target} aria-pressed={screen===target} onClick={() => navigate(target)}><span aria-hidden="true">{target==="battle" ? "⚔" : "♜"}</span>{target==="battle" ? "Battle Room" : "Village Planner"}{target === "village" && <small>PREVIEW</small>}</button>)}<span className="nav-caption">YOUR NEXT THREE STARS START HERE</span></nav>
    <section className="hero"><div className="hero-copy"><p className="eyebrow">{battle ? "THE WAR TABLE IS YOURS" : "BUILD A STRONGER TOMORROW"}</p><h1>{battle ? <>Every great raid<br/>starts with a <em>plan.</em></> : <>A stronger village.<br/>One <em>upgrade</em> at a time.</>}</h1><p className="hero-description">{battle ? "Scout the base. Assemble your strategy. Head into battle with an attack plan built for your army." : "Keep your builders busy and your heroes ready. Explore upgrade schedules before your next war."}</p><a className="hero-link" href="#workspace">{battle ? "Prepare your attack" : "Explore village plans"}</a><div className="hero-tags"><span>✦ AI-assisted strategy</span><span>◇ Player-controlled raids</span></div></div><div className="hero-art"><WarMap/><span className="art-caption">ILLUSTRATED VILLAGE · NOT A SCOUT MAP</span></div></section>
    <div className="workspace-heading" id="workspace"><div><p className="eyebrow">{battle ? "PREPARE · REVIEW · ATTACK" : "BUILD · RESEARCH · GROW"}</p><h2>{battle ? "Your battle headquarters" : "Your village workshop"}</h2></div><span className="section-tag">{battle ? "WAR PREPARATION" : "SAMPLE SCENARIOS"}</span></div>
    {battle ? <BattleRoom/> : <div className="village-workspace"><p className="sample-note">Village Planner preview · These schedules use illustrative sample data.</p>
      <label>Sample scenario <select value={outcome} onChange={event => setOutcome(event.target.value as Outcome)}>
        <option value="approved">Available builders and lab</option>
        <option value="rejected">Queen upgrade overlaps war</option>
      </select></label>
      <VillageExample key={outcome} outcome={outcome}/>
    </div>}
    <footer><span><strong>ORION</strong> · War Room Wizards</span><span>Unofficial fan project. Not affiliated with Supercell.</span></footer>
  </main></>;
}
createRoot(document.getElementById("root")!).render(<App/>);
