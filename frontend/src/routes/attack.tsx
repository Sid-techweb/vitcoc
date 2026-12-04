import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRight, Check, ChevronLeft, ChevronRight, Loader2, RotateCcw, ScanSearch, Wand2 } from "lucide-react";
import {
  ApiError,
  detectBuildings,
  runJob,
  getDetection,
  getPlan,
  setEnemyTownHall,
  getMap,
  getCallout,
  saveCallout,
  saveMapEdits,
  getStrategy,
  chooseStrategy,
  type StrategyResult,
  type DetectionResult,
  type PlanResult,
} from "../lib/api";
import { JobPanel } from "../components/JobPanel";
import { TOWN_HALLS, isProvisional, validTh } from "../lib/rules";
import { useToast } from "../components/Shell";
import { TacticalCanvas } from "../components/TacticalCanvas";
import { ArmyCard } from "../components/ArmyCard";
import { ScreenHead, useWorkflow } from "../components/Workflow";
import "./screens.css";

const pretty = (t: string) => t.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
const thKey = (id: string) => `clash-ai:enemy-th:${id}`;

/** The enemy Town Hall level: the detector's reading unless the player sets it. */
function useEnemyTh(id: string, detected: number | null | undefined) {
  const [value, setValue] = useState<number | null>(() => {
    const v = Number(localStorage.getItem(thKey(id)));
    return validTh(v) ? v : null;
  });
  const set = (v: number | null) => {
    setValue(v);
    if (v) setEnemyTownHall(id, v).catch(() => undefined); // saved with the project so a refresh or restart keeps it
    if (v) localStorage.setItem(thKey(id), String(v));
    else localStorage.removeItem(thKey(id));
  };
  return [value ?? detected ?? null, set] as const;
}

function EnemyTh({ value, onChange }: { value: number | null; onChange: (v: number | null) => void }) {
  return (
    <label className="field enemy-th">
      <span>Enemy Town Hall</span>
      <select value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
        <option value="">Choose level</option>
        {TOWN_HALLS.map((n) => (
          <option key={n} value={n}>
            Town Hall {n}{isProvisional(n) ? " (provisional data)" : ""}
          </option>
        ))}
      </select>
    </label>
  );
}

/* ---------------------------------------------------------------------------------------- detect */
export function AttackDetect() {
  const { project } = useWorkflow();
  const toast = useToast();
  const shot = project.screenshot!;
  const [det, setDet] = useState<DetectionResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [th, setTh] = useEnemyTh(project.id, det?.enemy_town_hall.level);
  const [placing, setPlacing] = useState<"town_hall" | "clan_castle" | null>(null);
  const [saved, setSaved] = useState<{ edits: Record<string, unknown>[]; ack: string[] }>({ edits: [], ack: [] });
  const [mapMissing, setMapMissing] = useState<string[]>([]);

  const loadMap = () =>
    getMap(project.id)
      .then((m) => {
        if (!m) return;
        setSaved({ edits: m.saved_edits?.edits ?? [], ack: m.saved_edits?.acknowledged_missing ?? [] });
        setMapMissing(m.missing ?? []);
      })
      .catch(() => undefined);
  useEffect(() => {
    if (det) void loadMap();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [det, project.id]);

  /** One saved correction: it stays with the project through refreshes and restarts, and feeds the plan. */
  async function place(type: "town_hall" | "clan_castle", x: number, y: number) {
    const r = type === "town_hall" ? 0.03 : 0.025;
    const box = [Math.max(0, x - r), Math.max(0, y - r), Math.min(1, x + r), Math.min(1, y + r)];
    setPlacing(null);
    try {
      await saveMapEdits(project.id, [...saved.edits, { op: "add", building_type: type, box }], saved.ack);
      toast("ok", `${pretty(type)} marked and saved.`);
      await loadMap();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The correction could not be saved.");
    }
  }
  async function notVisible(type: string) {
    try {
      await saveMapEdits(project.id, saved.edits, [...new Set([...saved.ack, type])]);
      await loadMap();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save that.");
    }
  }

  useEffect(() => {
    let live = true;
    getDetection(project.id)
      .then((d) => live && setDet(d))
      .catch((e) => live && setError(e.message))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [project.id]);

  async function run() {
    setBusy(true);
    setError("");
    try {
      const d = await detectBuildings(project.id);
      setDet(d);
      toast("ok", d.detections.length ? `Found ${d.detections.length} buildings.` : "Detection finished, but no buildings were found.");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Detection failed.");
    } finally {
      setBusy(false);
    }
  }

  const counts = new Map<string, number>();
  det?.detections.forEach((d) => counts.set(d.building_type, (counts.get(d.building_type) ?? 0) + 1));
  return (
    <>
      <ScreenHead
        title="Detect buildings"
        lead="The detector finds the defences and key buildings on your screenshot. Set the enemy Town Hall, then choose your army."
        actions={
          <Link to={`/attack/${project.id}/army`} className="btn btn-primary">
            Next: your army <ArrowRight size={18} />
          </Link>
        }
      />
      <div className="ws-grid">
        <TacticalCanvas
          src={shot.url}
          width={shot.width}
          height={shot.height}
          alt="Enemy base screenshot"
          className="ws-canvas"
          onPlace={placing ? (x, y) => void place(placing, x, y) : undefined}
          status={<span className="badge">{placing ? `Click the ${pretty(placing)} on the screenshot` : det ? `${det.detections.length} detected` : "No detections yet"}</span>}
          overlay={
            det && (
              <g>
                {saved.edits.filter((e) => e.op === "add").map((e, i) => {
                  const [x0, y0, x1, y1] = e.box as number[];
                  return (
                    <g key={`added-${i}`} data-testid="added-marker">
                      <rect x={x0 * shot.width} y={y0 * shot.height} width={(x1 - x0) * shot.width} height={(y1 - y0) * shot.height}
                        fill="none" stroke="var(--gold-hi)" strokeDasharray="8 5" strokeWidth={Math.max(2, shot.width / 500)} />
                      <text x={x0 * shot.width} y={y0 * shot.height - 4} fill="var(--gold-hi)" fontSize={Math.max(12, shot.width / 70)}>
                        {pretty(String(e.building_type))} (marked by you)
                      </text>
                    </g>
                  );
                })}
                {det.detections.map((d) => {
                  const [x0, y0, x1, y1] = d.box;
                  return (
                    <g key={d.id}>
                      <rect
                        x={x0 * shot.width}
                        y={y0 * shot.height}
                        width={(x1 - x0) * shot.width}
                        height={(y1 - y0) * shot.height}
                        fill="none"
                        stroke="var(--gold)"
                        strokeWidth={Math.max(2, shot.width / 500)}
                      />
                      <text x={x0 * shot.width} y={y0 * shot.height - 4} fill="var(--gold-hi)" fontSize={Math.max(12, shot.width / 70)}>
                        {pretty(d.building_type)}
                      </text>
                    </g>
                  );
                })}
              </g>
            )
          }
        />
        <aside className="ws-side">
          {det && mapMissing.filter((t) => t === "town_hall" || t === "clan_castle").map((t) => (
            <section className="panel" key={t} data-testid={`missing-${t}`}>
              <div className="panel-head">
                <h2>{pretty(t)} not found</h2>
              </div>
              <div className="panel-body detect-body">
                <p className="muted small">The detector can miss it. Mark it once and it is saved with this project; the plan needs it.</p>
                <button className="btn btn-primary" onClick={() => setPlacing(t as "town_hall" | "clan_castle")}>
                  Mark the {pretty(t)} on the screenshot
                </button>
                <button className="btn btn-ghost" onClick={() => void notVisible(t)}>It is not on this screenshot</button>
              </div>
            </section>
          ))}
          <section className="panel">
            <div className="panel-head">
              <h2>Building detection</h2>
              {det && <span className="badge">{det.mode === "model" ? "Model output" : "Fixture output"}</span>}
            </div>
            <div className="panel-body detect-body">
              <button className="btn btn-primary" onClick={run} disabled={busy || loading}>
                {busy ? <Loader2 size={18} className="spin" /> : det ? <RotateCcw size={18} /> : <ScanSearch size={18} />}
                {busy ? "Detecting buildings" : det ? "Run detection again" : "Detect buildings"}
              </button>
              {error && (
                <p className="issue issue-error" role="alert">
                  <AlertTriangle size={16} /> {error}
                </p>
              )}
              {det && <EnemyTh value={th} onChange={setTh} />}
              {det?.warnings.map((w) => (
                <p key={w} className="muted small">
                  {w}
                </p>
              ))}
              {det && det.detections.length === 0 && (
                <p className="muted small">No buildings were recognised. Try a screenshot that shows the whole base, zoomed out.</p>
              )}
            </div>
            {counts.size > 0 && (
              <ul className="roster roster-plain">
                {[...counts].map(([type, n]) => (
                  <li key={type}>
                    <span>{pretty(type)}</span>
                    <span className="num muted">{n}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </aside>
      </div>
    </>
  );
}

/* -------------------------------------------------------------------------------------- strategy */
export function AttackStrategy() {
  const { project } = useWorkflow();
  const army = project.army?.army ?? null;
  const th = army?.town_hall;
  const [strat, setStrat] = useState<StrategyResult | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    getStrategy(project.id)
      .then((r) => live && setStrat(r))
      .catch((e) => live && setError(e.message))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [project.id]);

  async function pick(id: string) {
    setChosen(id);
    try {
      await chooseStrategy(project.id, id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save the choice.");
    }
  }

  const res = strat;
  const active = chosen ?? res?.recommended ?? null;
  return (
    <>
      <ScreenHead
        title="Strategy"
        lead="Each style is ranked from the army you brought and the map you confirmed. It never adds a troop or spell you did not bring."
        actions={
          <Link to={`/attack/${project.id}/plan`} className="btn">
            Attack plan <ArrowRight size={18} />
          </Link>
        }
      />
      <div className="strat-grid">
        <div className="strat-main">
          {loading && <p className="muted" role="status">Loading</p>}
          {!loading && !res && (
            <p className="muted" data-testid="strategy-missing">
              {error || "The ranking needs the detected map, the enemy Town Hall and your army. Set those and it appears here."}
            </p>
          )}
          {res && res.attacker_town_hall && res.enemy_town_hall && (
            <p className="muted small" data-testid="th-gap">
              Your Town Hall {res.attacker_town_hall} against an enemy Town Hall {res.enemy_town_hall}
              {res.town_hall_gap ? (res.town_hall_gap > 0 ? `: the enemy is ${res.town_hall_gap} level${res.town_hall_gap > 1 ? "s" : ""} higher.` : `: you are ${-res.town_hall_gap} level${res.town_hall_gap < -1 ? "s" : ""} higher.`) : "."}
            </p>
          )}
          {res?.notes.map((n) => <p key={n} className="muted small">{n}</p>)}
          <div className="strat-cards">
            {res?.options.map((o) => (
              <article key={o.id} className={`panel strat-card ${active === o.id ? "is-chosen" : ""}`} data-testid={`strategy-${o.id}`}>
                <div className="strat-body">
                  <div className="strat-title">
                    <h2>{o.name}</h2>
                    <span className="badge badge-gold">{o.id === res.recommended ? "Recommended, " : ""}fit {o.score}</span>
                  </div>
                  <p>{o.idea}</p>
                  <ul className="strat-units">
                    {o.uses.slice(0, 12).map((n) => (
                      <li key={n}>{n}</li>
                    ))}
                  </ul>
                  {o.fits.map((f) => <p key={f} className="small strat-have is-ok">{f}</p>)}
                  {o.concerns.map((c) => <p key={c} className="small strat-have is-missing">{c}</p>)}
                  <button className="btn" aria-pressed={active === o.id} onClick={() => pick(o.id)}>
                    {active === o.id ? "Using this style" : "Use this style"}
                  </button>
                </div>
              </article>
            ))}
          </div>
          {error && res && <p className="issue issue-error" role="alert">{error}</p>}
        </div>
        <aside className="panel strat-army">
          <div className="panel-head">
            <h2>Your army</h2>
          </div>
          <div className="panel-body">
            <ArmyCard army={army} editTo={`/attack/${project.id}/army`} />
            {th ? <p className="muted small">Town Hall {th} roster{isProvisional(th) ? ", provisional data" : ""}.</p> : null}
          </div>
        </aside>
      </div>
    </>
  );
}

/* ------------------------------------------------------------------------------------------- plan */
const SIDE: Record<string, string> = { north: "north", south: "south", east: "east", west: "west" };

export function AttackPlan() {
  const { project } = useWorkflow();
  const shot = project.screenshot!;
  const army = project.army?.army ?? null;
  const [det, setDet] = useState<DetectionResult | null>(null);
  const [result, setResult] = useState<PlanResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [step, setStep] = useState(0);
  const [th, setTh] = useEnemyTh(project.id, det?.enemy_town_hall.level);

  useEffect(() => {
    let live = true;
    Promise.all([getDetection(project.id), getPlan(project.id)])
      .then(([d, p]) => {
        if (!live) return;
        setDet(d);
        setResult(p);
      })
      .catch((e) => live && setError(e.message))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [project.id]);

  const [nonce, setNonce] = useState(0);
  /** Start (or reconnect to) THE job for these inputs. A second click, a refresh or a second tab gets the same job: the server dedupes. */
  async function run() {
    setBusy(true);
    setError("");
    setStep(0);
    try {
      await runJob(project.id);
      setNonce((n) => n + 1); // the progress panel starts watching it
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The plan could not be started.");
    } finally {
      setBusy(false);
    }
  }

  const steps = result?.status === "approved" ? result.plan.steps : [];
  const current = steps[step];

  // the callout the player has reached is saved with the project: a refresh or a server restart returns to it
  const restored = useRef<string | null>(null);
  useEffect(() => {
    if (!steps.length || restored.current === project.id) return;
    restored.current = project.id;
    getCallout(project.id)
      .then((c) => {
        const i = c?.step_id ? steps.findIndex((s) => s.id === c.step_id) : -1;
        if (i >= 0) setStep(i);
      })
      .catch(() => undefined);
  }, [steps, project.id]);
  function goTo(i: number) {
    setStep(i);
    const ids = steps.map((s) => s.id);
    if (ids[i]) saveCallout(project.id, ids[i], ids.slice(0, i)).catch(() => undefined); // best effort; the plan stays usable
  }
  const highlight = new Set(current?.marker_ids ?? []);
  const missing = !det ? "Detect the buildings first." : !army ? "Choose your army first." : !th ? "Set the enemy Town Hall." : "";

  return (
    <>
      <ScreenHead
        title="Attack plan"
        lead="A step-by-step plan checked against your own army: only the troops, spells and hero you set are ever used."
        actions={
          <button className="btn btn-primary" onClick={run} disabled={busy || loading || !!missing}>
            {busy ? <Loader2 size={18} className="spin" /> : <Wand2 size={18} />}
            {busy ? "Forging your plan" : result ? "Generate again" : "Generate attack plan"}
          </button>
        }
      />
      <div className="plan-grid">
        <div className="plan-stage">
          <TacticalCanvas
            src={shot.url}
            width={shot.width}
            height={shot.height}
            alt="Enemy base screenshot"
            className="ws-canvas"
            status={<span className="badge">{steps.length ? `Step ${step + 1} of ${steps.length}` : "No plan drawn yet"}</span>}
            overlay={
              det && (
                <g>
                  {det.detections
                    .filter((d) => highlight.has(d.id))
                    .map((d) => {
                      const [x0, y0, x1, y1] = d.box;
                      return (
                        <rect
                          key={d.id}
                          x={x0 * shot.width}
                          y={y0 * shot.height}
                          width={(x1 - x0) * shot.width}
                          height={(y1 - y0) * shot.height}
                          fill="#f2b63222"
                          stroke="var(--gold-hi)"
                          strokeWidth={Math.max(3, shot.width / 400)}
                        />
                      );
                    })}
                </g>
              )
            }
          />
          {steps.length > 0 && (
            <nav className="phase-rail" aria-label="Attack steps">
              <button className="btn btn-icon" aria-label="Previous step" disabled={step === 0} onClick={() => goTo(step - 1)}>
                <ChevronLeft size={20} />
              </button>
              <ol>
                {steps.map((s, i) => (
                  <li key={s.id}>
                    <button
                      className={`phase ${i === step ? "is-current" : ""}`}
                      onClick={() => goTo(i)}
                      aria-current={i === step ? "step" : undefined}
                    >
                      <span className="phase-num">{i + 1}</span>
                    </button>
                  </li>
                ))}
              </ol>
              <button className="btn btn-icon" aria-label="Next step" disabled={step >= steps.length - 1} onClick={() => goTo(step + 1)}>
                <ChevronRight size={20} />
              </button>
              <span className="phase-progress muted small num" aria-live="polite">
                Step {step + 1} of {steps.length}
              </span>
            </nav>
          )}
        </div>
        <aside className="plan-side">
          <JobPanel pid={project.id} nonce={nonce} onDone={() => getPlan(project.id).then((p) => p && setResult(p)).catch(() => undefined)} />
          {!result && (
            <section className="panel">
              <div className="panel-head">
                <h2>Before you generate</h2>
              </div>
              <div className="panel-body detect-body">
                {det && !det.enemy_town_hall.level && <EnemyTh value={th} onChange={setTh} />}
                <p className="muted">
                  {loading ? "Loading" : missing || "Everything is ready. Generating takes about 10 to 40 seconds."}
                </p>
                {!loading && !det && (
                  <Link to={`/attack/${project.id}/detect`} className="btn">
                    Detect buildings
                  </Link>
                )}
                {!loading && det && !army && (
                  <Link to={`/attack/${project.id}/army`} className="btn">
                    Choose army
                  </Link>
                )}
                {busy && (
                  <p className="muted" role="status">
                    The war council is reviewing your plan
                  </p>
                )}
                {error && (
                  <p className="issue issue-error" role="alert">
                    <AlertTriangle size={16} /> {error}
                  </p>
                )}
              </div>
            </section>
          )}
          {result && (
            <>
              <section className="panel">
                <div className="panel-head">
                  <h2>{result.status === "approved" ? "Plan approved" : "Plan blocked"}</h2>
                  <span className={`badge ${result.status === "approved" ? "badge-gold" : ""}`}>
                    {result.status === "approved" ? <Check size={14} /> : <AlertTriangle size={14} />}{" "}
                    {result.output_source === "model" ? "Model output" : "Fixture output"}
                  </span>
                </div>
                <div className="panel-body detect-body">
                  {error && (
                    <p className="issue issue-error" role="alert">
                      <AlertTriangle size={16} /> {error}
                    </p>
                  )}
                  {result.blocker_reason && <p className="issue issue-error">{result.blocker_reason}</p>}
                  {current && (
                    <div className="plan-callout" aria-live="polite">
                      <h2>{current.callout}</h2>
                      <p className="muted small">When: {current.trigger}</p>
                    </div>
                  )}
                  <p>
                    <strong>Entry:</strong> {SIDE[result.plan.entry.side] ?? result.plan.entry.side}. {result.plan.entry.description}
                  </p>
                  <p>
                    <strong>Funnel:</strong> {result.plan.funnel.description}
                  </p>
                  <p className="muted">{result.plan.rationale}</p>
                  {result.issues
                    .filter((i) => i.severity !== "info")
                    .map((i, n) => (
                      <p key={i.code + n} className={`issue ${i.severity === "blocker" ? "issue-error" : "is-warn"} small`}>
                        {i.step_id ? `Step ${i.step_id.replace("s", "")}: ` : ""}
                        {i.reason}
                      </p>
                    ))}
                  <p className="muted small num">
                    {result.timing.model_calls} model calls, {(result.timing.total_ms / 1000).toFixed(1)} s
                  </p>
                </div>
              </section>
              <section className="panel">
                <div className="panel-head">
                  <h2>Army for this attack</h2>
                </div>
                <div className="panel-body">
                  <ul className="roster roster-plain">
                    {[...Object.entries(result.plan.army.troops), ...Object.entries(result.plan.army.spells)].map(([name, n]) => (
                      <li key={name}>
                            <span>{name}</span>
                        <span className="num muted">x {n}</span>
                      </li>
                    ))}
                    {result.plan.army.heroes.map((h) => (
                      <li key={h}>
                            <span>{h}</span>
                        <span className="num muted">hero</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </section>
            </>
          )}
          {!result && (
            <section className="panel">
              <div className="panel-head">
                <h2>Army for this attack</h2>
              </div>
              <div className="panel-body">
                <ArmyCard army={army} editTo={`/attack/${project.id}/army`} />
              </div>
            </section>
          )}
        </aside>
      </div>
    </>
  );
}
