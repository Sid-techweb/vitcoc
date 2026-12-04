import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRight, Check, Loader2, RotateCcw, ScanSearch, Wand2, X } from "lucide-react";
import {
  analyseBase,
  ApiError,
  generateLayout,
  getAnalysis,
  getLayout,
  type Analysis,
  type Layout,
} from "../lib/api";
import { loadCatalog, catalogOr7 } from "../lib/catalogs";
import { TOWN_HALLS, isProvisional } from "../lib/rules";
import type { Catalog } from "../lib/catalog";
import { useToast } from "../components/Shell";
import { TacticalCanvas } from "../components/TacticalCanvas";
import { ScreenHead, useWorkflow } from "../components/Workflow";
import "./screens.css";

/** Game art for a building at a level; when that level's art is not shipped, step down to a lower level, then give up and show nothing. */
function BuildingArt({ id, level, x, y, size }: { id: string; level: number; x: number; y: number; size: number }) {
  const [lv, setLv] = useState(level);
  if (lv < 1) return null;
  return <image href={`/game-assets/building/${id}/${lv}.png`} x={x} y={y} width={size} height={size} onError={() => setLv((n) => n - 1)} />;
}

const GROUP: Record<string, string> = { defence: "#e0483c", core: "#f2b632", army: "#5fb3e8", resource: "#76b947", trap: "#c24fd6", wall: "#b9b19a" };
const LIMITS = ["town-hall", "cannon", "archer-tower", "mortar", "air-defense", "wizard-tower", "air-sweeper", "hidden-tesla", "wall"];

/** Empty isometric 44x44 board, drawn in SVG. M4 places the generated layout on it. */
function EmptyBoard({ layout }: { layout?: Layout | null }) {
  const N = 44;
  const t = 14; // half tile width
  const P = (x: number, y: number) => `${(x - y) * t + N * t},${(x + y) * t * 0.5}`;
  const grid = [];
  for (let i = 0; i <= N; i++) {
    grid.push(<polyline key={`r${i}`} points={`${P(0, i)} ${P(N, i)}`} />);
    grid.push(<polyline key={`c${i}`} points={`${P(i, 0)} ${P(i, N)}`} />);
  }
  return (
    <svg className="board" viewBox={`0 0 ${N * t * 2} ${N * t}`} role="img" aria-label="Empty 44 by 44 tile village grid">
      <polygon points={`${P(0, 0)} ${P(N, 0)} ${P(N, N)} ${P(0, N)}`} className="board-ground" />
      <g className="board-grid">{grid}</g>
      <polygon points={`${P(3, 3)} ${P(41, 3)} ${P(41, 41)} ${P(3, 41)}`} className="board-build" />
      {layout && (
        <>
          <g>
            {layout.walls.map(([x, y]) => (
              <polygon key={`w${x}-${y}`} points={`${P(x + 0.15, y + 0.15)} ${P(x + 0.85, y + 0.15)} ${P(x + 0.85, y + 0.85)} ${P(x + 0.15, y + 0.85)}`} fill="#b9b19a" stroke="#0b110f" strokeWidth="0.6" />
            ))}
          </g>
          <g>
            {[...layout.buildings]
              .sort((a, b) => a.x + a.y - (b.x + b.y))
              .map((b) => {
                const [cx, cy] = P(b.x + b.w / 2, b.y + b.h / 2).split(",").map(Number);
                const size = b.w * t * 1.7;
                return (
                  <g key={`${b.id}-${b.x}-${b.y}`}>
                    <title>{b.name}</title>
                    <polygon points={`${P(b.x, b.y)} ${P(b.x + b.w, b.y)} ${P(b.x + b.w, b.y + b.h)} ${P(b.x, b.y + b.h)}`} fill={GROUP[b.group] ?? "#888"} fillOpacity="0.55" stroke="#0b110f" strokeWidth="1" />
                    {b.sprite && <BuildingArt id={b.id} level={b.level} x={cx - size / 2} y={cy - size * 0.72} size={size} />}
                  </g>
                );
              })}
          </g>
        </>
      )}
    </svg>
  );
}

const thKey = (id: string) => `clash-ai:own-th:${id}`;
const useOwnTh = (id: string) => {
  const [v, setV] = useState<number>(() => Number(localStorage.getItem(thKey(id))) || 7);
  return [v, (n: number) => (localStorage.setItem(thKey(id), String(n)), setV(n))] as const;
};

function Notes({ a }: { a: Analysis }) {
  if (!a.enough)
    return (
      <p className="issue issue-error">
        <AlertTriangle size={16} /> {a.message}
      </p>
    );
  return (
    <div className="detect-body">
      {a.town_hall_note && (
        <p className="issue is-warn small">
          <AlertTriangle size={16} /> {a.town_hall_note}
        </p>
      )}
      <h3>Strengths</h3>
      {a.strengths.length ? (
        <ul className="sw-list is-good">
          {a.strengths.map((t) => (
            <li key={t}>
              <Check size={15} /> {t}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted small">None found.</p>
      )}
      <h3>Weaknesses</h3>
      {a.weaknesses.length ? (
        <ul className="sw-list is-bad">
          {a.weaknesses.map((t) => (
            <li key={t}>
              <X size={15} /> {t}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted small">None found.</p>
      )}
    </div>
  );
}

export function BuildAnalysis() {
  const { project } = useWorkflow();
  const toast = useToast();
  const shot = project.screenshot!;
  const [a, setA] = useState<Analysis | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [th, setTh] = useOwnTh(project.id);
  useEffect(() => {
    getAnalysis(project.id).then(setA).catch(() => undefined);
  }, [project.id]);
  async function run() {
    setBusy(true);
    setError("");
    try {
      setA(await analyseBase(project.id, th));
      toast("ok", "Base analysed.");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Analysis failed.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <ScreenHead
        title="Analyse my base"
        lead="Clash AI detects your defences and shows what is exposed: Town Hall position, Air Defense spread, splash cover and edge defences."
        actions={
          <Link to={`/build/${project.id}/layout`} className="btn">
            New layout <ArrowRight size={18} />
          </Link>
        }
      />
      <div className="ws-grid">
        <TacticalCanvas
          src={shot.url}
          width={shot.width}
          height={shot.height}
          alt="Your village screenshot"
          className="ws-canvas"
          status={<span className="badge">{a ? "Analysed" : "Not analysed yet"}</span>}
        />
        <aside className="ws-side">
          <section className="panel">
            <div className="panel-head">
              <h2>Weakness analysis</h2>
            </div>
            <div className="panel-body detect-body">
              <label className="field enemy-th">
                <span>Your Town Hall</span>
                <select value={th} onChange={(e) => setTh(Number(e.target.value))}>
                  {TOWN_HALLS.map((n) => (
                    <option key={n} value={n}>
                      Town Hall {n}{isProvisional(n) ? " (provisional data)" : ""}
                    </option>
                  ))}
                </select>
              </label>
              <button className="btn btn-primary" onClick={run} disabled={busy}>
                {busy ? <Loader2 size={18} className="spin" /> : a ? <RotateCcw size={18} /> : <ScanSearch size={18} />}
                {busy ? "Analysing" : a ? "Analyse again" : "Analyse my base"}
              </button>
              {error && (
                <p className="issue issue-error" role="alert">
                  <AlertTriangle size={16} /> {error}
                </p>
              )}
            </div>
            {a && <Notes a={a} />}
          </section>
        </aside>
      </div>
    </>
  );
}

export function BuildLayout() {
  const { project } = useWorkflow();
  const toast = useToast();
  const [layout, setLayout] = useState<Layout | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const th = layout?.comparison?.town_hall ?? project.town_hall ?? 7;
  const [cat, setCat] = useState<Catalog>(() => catalogOr7(th));
  useEffect(() => {
    getLayout(project.id).then(setLayout).catch(() => undefined);
  }, [project.id]);
  useEffect(() => {
    let live = true;
    loadCatalog(th).then((c) => live && setCat(c)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, [th]);
  const bld = (id: string) => (cat as unknown as { buildings?: { id: string; name: string; count: number; footprint: number[]; sprite: string | null }[] }).buildings?.find((b) => b.id === id);
  async function run() {
    setBusy(true);
    setError("");
    try {
      setLayout(await generateLayout(project.id));
      toast("ok", "New base generated.");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not generate a base.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <ScreenHead
        title="New layout"
        lead={`A valid Town Hall ${th} base on the real 44 by 44 grid, built from game sprites and every Town Hall ${th} limit.`}
        actions={
          <>
            <button className="btn btn-primary" onClick={run} disabled={busy}>
              {busy ? <Loader2 size={18} className="spin" /> : <Wand2 size={18} />}
              {layout ? "Generate another" : "Generate base"}
            </button>
            <Link to={`/build/${project.id}/compare`} className="btn">
              Compare <ArrowRight size={18} />
            </Link>
          </>
        }
      />
      <div className="ws-grid">
        <div className="panel board-stage">
          <EmptyBoard layout={layout} />
          <span className="board-note badge">{layout ? `Generated base #${layout.seed}` : "Empty grid, no layout generated"}</span>
        </div>
        <aside className="ws-side">
          {error && (
            <p className="issue issue-error" role="alert">
              <AlertTriangle size={16} /> {error}
            </p>
          )}
          {layout && (
            <section className="panel">
              <div className="panel-head">
                <h2>{layout.report.valid ? `Valid TH${th} layout` : "Layout has problems"}</h2>
                <span className="badge">{layout.buildings.length} buildings, {layout.report.walls}/{layout.report.wall_cap} walls</span>
              </div>
              {layout.report.issues.map((i) => (
                <p key={i} className="issue issue-error small panel-body">
                  {i}
                </p>
              ))}
              <Notes a={layout.analysis} />
            </section>
          )}
          <section className="panel">
            <div className="panel-head">
              <h2>TH{th} limits it must keep</h2>
            </div>
            <ul className="roster">
              {LIMITS.map((id) => {
                const b = bld(id);
                if (!b) return null;
                return (
                  <li key={id}>
                    <img src={b.sprite ?? ""} alt="" />
                    <span>{b.name}</span>
                    <span className="num muted">
                      {b.count} x {b.footprint.join("x")}
                    </span>
                  </li>
                );
              })}
            </ul>
            <p className="muted small panel-body">{(cat as unknown as { buildings?: unknown[] }).buildings?.length ?? 0} building types in total, from game data.{isProvisional(th) ? " Town Hall " + th + " uses provisional data from secondary sources." : ""}</p>
          </section>
        </aside>
      </div>
    </>
  );
}

export function BuildCompare() {
  const { project } = useWorkflow();
  const shot = project.screenshot!;
  const [a, setA] = useState<Analysis | null>(null);
  const [layout, setLayout] = useState<Layout | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    Promise.all([getAnalysis(project.id), getLayout(project.id)])
      .then(([x, y]) => (setA(x), setLayout(y)))
      .catch(() => undefined)
      .finally(() => setLoading(false));
  }, [project.id]);
  const gen = layout?.analysis;
  const rows = (a?.enough && gen?.enough ? a.metrics : []).map((m) => ({ m, g: gen!.metrics.find((x) => x.key === m.key) }));
  return (
    <>
      <ScreenHead title="Compare" lead="Your current base next to the generated one, with strengths and weaknesses for both." />
      <div className="compare-grid">
        <figure className="panel compare-side">
          <figcaption>Current base</figcaption>
          <img src={shot.url} alt="Your village screenshot" />
        </figure>
        <figure className="panel compare-side">
          <figcaption>Generated base</figcaption>
          <div className="compare-empty">
            <EmptyBoard layout={layout} />
          </div>
        </figure>
      </div>
      {!loading && (!a || !layout) && (
        <div className="panel panel-body detect-body">
          <p className="muted">
            {!a && "Analyse your base first. "}
            {!layout && "Generate a new layout first."}
          </p>
          <div style={{ display: "flex", gap: ".6rem", flexWrap: "wrap" }}>
            {!a && (
              <Link className="btn" to={`/build/${project.id}/analysis`}>
                Analyse my base
              </Link>
            )}
            {!layout && (
              <Link className="btn" to={`/build/${project.id}/layout`}>
                Generate base
              </Link>
            )}
          </div>
        </div>
      )}
      {a && layout && (
        <>
          {rows.length > 0 && (
            <section className="panel">
              <table className="cmp">
                <thead>
                  <tr>
                    <th>Measure</th>
                    <th>Your base</th>
                    <th>Generated base</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map(({ m, g }) => (
                    <tr key={m.key}>
                      <td>{m.label}</td>
                      <td className={m.good === null ? "muted" : m.good ? "is-good" : "is-bad"}>{m.value}</td>
                      <td className={g?.good ? "is-good" : "is-bad"}>{g?.value ?? "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
          <div className="compare-grid">
            <section className="panel">
              <div className="panel-head">
                <h2>Your base</h2>
              </div>
              <Notes a={a} />
            </section>
            <section className="panel">
              <div className="panel-head">
                <h2>Generated base</h2>
              </div>
              <Notes a={layout.analysis} />
            </section>
          </div>
        </>
      )}
    </>
  );
}
