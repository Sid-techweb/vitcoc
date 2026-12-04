import { useEffect, useRef, useState } from "react";
import ScoutPanel from "./ScoutPanel";
import sample from "../../backend/battle/fixtures/request_plan.json";

type Issue = { code: string; step_id: string | null; reason: string; severity: string };
type BattleResult = {
  plan_version: number;
  status: "approved" | "blocked";
  output_source: "model" | "fixture";
  plan: {
    entry: { description: string };
    funnel: { description: string };
    rationale: string;
    army: { troops: Record<string, number>; spells: Record<string, number>; heroes: string[] };
  };
  issues: Issue[];
  attempts: { label: string; critic_summary: string; issues: Issue[] }[];
  live_script: { plan_version: number; label: string; events: { step_id: string; label: string; callout: string }[] } | null;
  timing: { total_ms: number; tactician_ms: number; critic_ms: number; revision_ms: number; model_calls: number };
  blocker_reason: string | null;
};

const format = (value: unknown) => JSON.stringify(value, null, 2);
const milliseconds = (value: number) => value.toFixed(1) + " ms";

function Issues({ items }: { items: Issue[] }) {
  return <ul>{items.map((issue, index) => <li key={issue.code + index}>
    <strong>{issue.severity}</strong>{issue.step_id ? " · Step " + issue.step_id : ""} · {issue.reason}
  </li>)}</ul>;
}

export default function BattleRoom() {
  const [map, setMap] = useState(() => format(sample.confirmed_map));
  const [player, setPlayer] = useState(() => format(sample.player));
  const [mode, setMode] = useState("prep");
  const [townHall, setTownHall] = useState("sample");
  const [armyNotes, setArmyNotes] = useState<string[]>([]);
  const [result, setResult] = useState<BattleResult>();
  // Retain the candidate for re-review without carrying forward its approval.
  const candidate = useRef<BattleResult["plan"] | undefined>(undefined);
  const version = useRef(0);
  const pending = useRef<AbortController | undefined>(undefined);
  const resultsRef = useRef<HTMLElement>(null);
  const [canReview, setCanReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [step, setStep] = useState(0);
  const [scoutPending, setScoutPending] = useState(false);

  useEffect(() => () => pending.current?.abort(), []);
  useEffect(() => { if (result) resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }); }, [result]);

  function invalidate() {
    pending.current?.abort();
    version.current += 1;
    setResult(undefined);
    setStep(0);
    setError("");
    setBusy(false);
    return version.current;
  }

  async function chooseTownHall(value: string) {
    invalidate();
    setTownHall(value);
    if (value === "sample") { setPlayer(format(sample.player)); setArmyNotes([]); return; }
    try {
      const response = await fetch("/api/battle/player-for-town-hall/" + value);
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Could not load Town Hall " + value + ".");
      setPlayer(format(data.player));
      setArmyNotes(data.notes);
    } catch (cause) {
      setError((cause as Error).message);
    }
  }

  function removeQueen() {
    invalidate();
    try {
      const state = JSON.parse(player);
      const queen = state.heroes?.["Archer Queen"];
      if (!queen) throw new Error("The selected player has no Archer Queen entry.");
      queen.available = false;
      queen.unavailable_reason = "Player marked unavailable";
      setPlayer(format(state));
    } catch (cause) {
      setError(cause instanceof SyntaxError ? "Fix the player JSON first." : (cause as Error).message);
    }
  }

  async function run(action: "plan" | "review") {
    const planVersion = invalidate();
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    try {
      let confirmedMap: unknown, playerState: unknown;
      try {
        confirmedMap = JSON.parse(map);
        playerState = JSON.parse(player);
      } catch {
        throw new Error("Check the map and player fields for invalid JSON.");
      }
      const response = await fetch("/api/battle/" + action, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          mode, confirmed_map: confirmedMap, player: playerState, plan_version: planVersion,
          ...(action === "review" ? { plan: candidate.current } : {}),
        }),
      });
      const data = await response.json();
      if (controller.signal.aborted || version.current !== planVersion) return;
      if (!response.ok) {
        const detail = data.detail;
        const validation = Array.isArray(detail) ? detail.map(({loc, msg}) => loc.join(".") + " · " + msg).join(" · ") : undefined;
        throw new Error(detail?.message || validation || "Battle request failed (" + response.status + ").");
      }
      const battle: BattleResult = data;
      if (battle.plan_version !== planVersion) return;
      candidate.current = battle.plan;
      setCanReview(true);
      setResult(battle);
    } catch (cause) {
      if (!controller.signal.aborted && version.current === planVersion) setError((cause as Error).message);
    } finally {
      if (version.current === planVersion) setBusy(false);
    }
  }

  const script = result?.status === "approved" && result.live_script?.plan_version === result.plan_version
    ? result.live_script : null;
  const events = script?.events ?? [];
  const next = events[step];

  return <div className="battle-workspace">
    <div className="scout-column">
    <ScoutPanel invalidate={() => { invalidate(); setScoutPending(true); }}
      onMap={confirmedMap => {
        invalidate();
        setMap(format(confirmedMap));
        setScoutPending(false);
      }}
      onSample={() => { invalidate(); setMap(format(sample.confirmed_map)); setScoutPending(false); }}/>
    </div><section className="strategy-panel" aria-label="Attack preparation"><div className="panel-heading"><span className="panel-icon" aria-hidden="true">⚔</span><div><p className="eyebrow">YOUR ATTACK, REFINED</p><h2>Forge your strategy</h2></div></div><p className="panel-description">Choose your mode, check your army, and let the Tactician and Critic build your battle plan.</p>
    <label>Your Town Hall <select value={townHall} onChange={event => void chooseTownHall(event.target.value)}>
      <option value="sample">Sample player (Town Hall 12)</option>
      {Array.from({ length: 12 }, (_, index) => index + 1).map(level => <option key={level} value={level}>Town Hall {level}</option>)}
    </select></label>
    {armyNotes.length > 0 && <small role="note">{armyNotes[0]} {armyNotes[1]}</small>}
    <label>Planning mode <select value={mode} onChange={event => { invalidate(); setMode(event.target.value); }}>
      <option value="prep">War prep</option>
      <option value="live">Live inventory</option>
    </select></label>
    <details>
      <summary>Advanced map & army settings</summary>
      <p>Loaded with editable sample data.</p>
      <label>Confirmed map JSON <textarea rows={8} value={map} onChange={event => { invalidate(); setMap(event.target.value); }}/></label>
      <label>Player and army JSON <textarea rows={8} value={player} onChange={event => { invalidate(); setPlayer(event.target.value); }}/></label>
    </details>
    {scoutPending && <p role="status">Confirm the Scout map or use the sample map before planning.</p>}
    <div className="actions">
      <button className="primary-action" onClick={() => void run("plan")} disabled={busy || scoutPending}>{busy ? "Forging your plan…" : "Generate attack plan"}</button>
      <button onClick={removeQueen}>Mark Queen unavailable</button>
      <button onClick={() => void run("review")} disabled={busy || scoutPending || !canReview}>Review previous plan</button>
    </div>
    <p className="latency-note">Good strategy takes a moment. Allow around 11 seconds; repeated free-tier requests can take 40 seconds or more.</p>
    {busy && <p role="status" className="loading-message">The war council is reviewing your plan…</p>}
    {error && <p role="alert">{error}</p>}
    {result && !busy && <p role="status" className="loading-message">{result.status === "approved" ? "✓ Plan ready — see your attack blueprint below." : "Plan blocked — see the details below."}</p>}
    </section>
    {!result && <div className="empty-plan"><span aria-hidden="true">◇</span><div><h3>Your next victory starts here</h3><p>Generate a plan to reveal your attack blueprint, army composition, and raid callouts.</p></div><small>AWAITING STRATEGY</small></div>}
    {result && <section className="battle-results" aria-label="Battle review" ref={resultsRef}>
      <p className="verdict">{result.status === "approved" ? "✓ Approved" : "Plan blocked"} · {result.output_source === "fixture" ? "Fixture output" : "Model output"}</p>
      {result.blocker_reason && <p>{result.blocker_reason}</p>}
      <Issues items={result.issues}/>
      <article><h2>Attack blueprint</h2><p>{result.plan.entry.description}</p><p>{result.plan.funnel.description}</p><p>{result.plan.rationale}</p>
        {(["troops", "spells"] as const).map(category => <p key={category}>{category === "troops" ? "Troops" : "Spells"} · {Object.entries(result.plan.army[category]).map(([name, count]) => count + " " + name).join(", ") || "None"}</p>)}
        <p>Heroes · {result.plan.army.heroes.join(", ") || "None"}</p>
      </article>
      {script && <article aria-live="polite"><small>{script.label} · Plan {script.plan_version}</small>
        <h2>{events[step - 1]?.callout || "Ready for the raid"}</h2>
        {next && <button onClick={() => setStep(step + 1)}>{next.label}</button>}
      </article>}
      <article><h2>Review attempts</h2>
        {result.attempts.map(attempt => <div key={attempt.label}><h3>{attempt.label === "initial" ? "Initial review" : "Revision"}</h3><p>{attempt.critic_summary}</p><Issues items={attempt.issues}/></div>)}
        <p>{result.output_source === "fixture" ? "Fixture timing" : "Model timing"} · {milliseconds(result.timing.total_ms)} total · {result.timing.model_calls} calls</p>
        <small>Tactician {milliseconds(result.timing.tactician_ms)} · Critic {milliseconds(result.timing.critic_ms)} · Revision {milliseconds(result.timing.revision_ms)}</small>
      </article>
    </section>}
  </div>;
}
