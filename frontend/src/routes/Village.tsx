import { useEffect, useMemo, useRef, useState } from "react";
import { Header } from "../components/Shell";
import { lastProjectId } from "../lib/project";
import { ScreenHead } from "../components/Workflow";
import {
  clearSaved, syncHeroesToAttack, MAGIC_ITEMS, parseMagic, parseOre, fromLocalInput, getSample, importVillage, loadSaved, parseBalances, saveVillage, planVillage, timeZoneLabel, toLocalInput, warWindowError, when,
  type ImportResult, type Issue, type PlanResult, type Review, type Sample, type Schedule, type Snapshot, type War,
} from "../lib/village";
import "./village.css";

type RawBalances = { gold: string; elixir: string; dark_elixir: string };
type BalanceErrors = Partial<Record<keyof RawBalances, string | null>>;
const BLANK: RawBalances = { gold: "", elixir: "", dark_elixir: "" };
const MAX_EXPORT_BYTES = 2 * 1024 * 1024;
const fmt = (n: number) => n.toLocaleString();

function IssueList({ title, review }: { title: string; review: Review }) {
  return (
    <article className="vp-card">
      <h3>
        {title}: <span className={review.status === "approved" ? "vp-ok" : "vp-bad"}>{review.status === "approved" ? "approved" : "blocked"}</span>
      </h3>
      {review.issues.length === 0 ? (
        <p className="muted">No issues found.</p>
      ) : (
        <ul>
          {review.issues.map((i: Issue, n) => (
            <li key={n}>
              <strong>{i.severity === "blocking" ? "Blocking" : "Warning"}</strong> · {i.job_id} · {i.reason}
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}

function Jobs({ schedule }: { schedule: Schedule }) {
  return (
    <div className="vp-jobs">
      {schedule.jobs.map((job) => (
        <article key={job.id} className="vp-card">
          <small className="muted">
            {job.worker ?? "No worker yet"} · {job.status === "scheduled" ? "Scheduled" : "Waiting"} · Suggestion only
          </small>
          <h3>{job.name}</h3>
          <p>{job.reason}</p>
          <p className="num">
            {fmt(job.cost)} {job.resource} · starts {when(job.start)}
            {job.finish ? ` · finishes ${when(job.finish)}` : ""}
          </p>
        </article>
      ))}
      {(schedule.equipment?.length ?? 0) > 0 && (
        <section aria-label="Equipment upgrades">
          <h3>Equipment upgrades (paid in ore, instant, no builder)</h3>
          {schedule.equipment!.map((u) => (
            <article key={u.id} className="vp-card" data-testid="equipment-upgrade">
              <small className="muted">Blacksmith · Suggestion only</small>
              <h3>{u.name}</h3>
              <p>{u.reason}</p>
              <p className="num">{fmt(u.shiny)} shiny · {fmt(u.glowy)} glowy · {fmt(u.starry)} starry ore</p>
            </article>
          ))}
          {schedule.ore_remaining && (
            <p className="muted">Ore left: {fmt(schedule.ore_remaining.shiny)} shiny · {fmt(schedule.ore_remaining.glowy)} glowy · {fmt(schedule.ore_remaining.starry)} starry</p>
          )}
        </section>
      )}
      {(schedule.magic_items?.length ?? 0) > 0 && (
        <section aria-label="Magic items">
          <h3>Magic items from your inventory</h3>
          {schedule.magic_items!.map((m) => (
            <article key={m.id} className="vp-card" data-testid="magic-item-use">
              <small className="muted">Use before {when(m.use_by)} · You do this in the game</small>
              <h3>{m.name} on {m.target}</h3>
              <p>{m.reason}</p>
            </article>
          ))}
        </section>
      )}
      <p className="muted">
        Left after every job (no future income assumed): {fmt(schedule.remaining.gold)} Gold · {fmt(schedule.remaining.elixir)} Elixir ·{" "}
        {fmt(schedule.remaining.dark_elixir)} Dark Elixir
      </p>
    </div>
  );
}

export default function Village() {
  const saved = useMemo(() => loadSaved(), []); // the player's last village, restored after a refresh
  const [sample, setSample] = useState<Sample | null>(null);
  const [loadError, setLoadError] = useState("");
  const [snapshot, setSnapshot] = useState<Snapshot | null>(saved?.snapshot ?? null);

  const [exportText, setExportText] = useState("");
  const [exportIsSample, setExportIsSample] = useState(false);
  const [oreText, setOreText] = useState({ shiny: "", glowy: "", starry: "" });
  const [magicText, setMagicText] = useState<Record<string, string>>({});
  const [balances, setBalances] = useState<RawBalances>(() => {
    const r = saved?.snapshot.resources;
    return r ? { gold: String(r.gold), elixir: String(r.elixir), dark_elixir: String(r.dark_elixir) } : BLANK;
  });
  const [balanceErrors, setBalanceErrors] = useState<BalanceErrors>({});
  const [importError, setImportError] = useState("");
  const [importing, setImporting] = useState(false);
  const [imported, setImported] = useState<Pick<ImportResult, "notes" | "unmapped"> | null>(saved?.imported ?? null);

  const [startLocal, setStartLocal] = useState(saved?.startLocal ?? "");
  const [endLocal, setEndLocal] = useState(saved?.endLocal ?? "");
  const [warError, setWarError] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<PlanResult | null>(saved?.result ?? null);
  const [resultWar, setResultWar] = useState<War | null>(saved?.resultWar ?? null);
  const [sampleTry, setSampleTry] = useState(0);
  const lastPlanned = useRef<string>("");

  const request = useRef(0);
  const resultHeading = useRef<HTMLHeadingElement>(null);
  const tz = timeZoneLabel();

  useEffect(() => {
    const ctl = new AbortController();
    getSample(ctl.signal)
      .then((s) => {
        setSample(s);
        setLoadError("");
        if (!saved) {
          // First visit only: show the labelled sample. A remembered or imported village is never replaced by it.
          setSnapshot(s.snapshot);
          setStartLocal(toLocalInput(s.war.start));
          setEndLocal(toLocalInput(s.war.end));
        }
      })
      .catch((e: Error) => {
        if (!ctl.signal.aborted) setLoadError(e.message || "Could not load the sample village.");
      });
    return () => ctl.abort();
  }, [saved, sampleTry]);

  // Remember the real village (not the demo) so a refresh brings it back with its war window and result.
  useEffect(() => {
    if (snapshot && !snapshot.sample) saveVillage({ snapshot, startLocal, endLocal, imported, result, resultWar });
  }, [snapshot, startLocal, endLocal, imported, result, resultWar]);

  // Automatic review: when the village or the war window changes and both are valid, plan or re-check at once.
  useEffect(() => {
    if (!snapshot || warWindowError(startLocal, endLocal)) return;
    const key = `${snapshot.taken_at}|${snapshot.source}|${JSON.stringify(snapshot.resources ?? {})}|${startLocal}|${endLocal}`;
    if (key === lastPlanned.current) return;
    if (!lastPlanned.current && result && resultWar) {
      // Just restored after a refresh with a result for exactly this window: keep it, do not re-run.
      if (fromLocalInput(startLocal) === resultWar.start && fromLocalInput(endLocal) === resultWar.end) {
        lastPlanned.current = key;
        return;
      }
    }
    const timer = setTimeout(() => {
      const changed = snapshotChanged(key);
      lastPlanned.current = key;
      void run(result && !changed ? (result.schedule ?? result.proposal) : null);
    }, 400);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [snapshot, startLocal, endLocal]);

  function snapshotChanged(key: string) {
    const prev = lastPlanned.current.split("|").slice(0, 3).join("|");
    return !!prev && prev !== key.split("|").slice(0, 3).join("|");
  }

  useEffect(() => {
    if (result) resultHeading.current?.focus();
  }, [result]);

  function resetResults() {
    request.current++; // a plan still in flight belongs to the previous village
    setResult(null);
    setResultWar(null);
    setError("");
    setBusy(false);
  }

  function useSampleVillage() {
    if (!sample) return;
    clearSaved(); // the demo replaces the remembered village, so a refresh will not bring the old one back
    setSnapshot(sample.snapshot);
    setImported(null);
    setImportError("");
    setStartLocal(toLocalInput(sample.war.start));
    setEndLocal(toLocalInput(sample.war.end));
    setWarError("");
    resetResults();
  }

  function loadSampleExport() {
    if (!sample) return;
    setExportText(JSON.stringify(sample.export, null, 1));
    setExportIsSample(true); // explicit provenance: this export is the labelled sample
    const r = sample.snapshot.resources;
    setBalances({ gold: String(r?.gold ?? ""), elixir: String(r?.elixir ?? ""), dark_elixir: String(r?.dark_elixir ?? "") });
    setBalanceErrors({});
    setImportError("");
  }

  async function onFile(file: File | undefined) {
    if (!file) return;
    if (file.size > MAX_EXPORT_BYTES) {
      setImportError("That file is larger than 2 MB, so it is not a village export.");
      return;
    }
    setExportText(await file.text());
    setExportIsSample(false);
    setImportError("");
  }

  async function doImport() {
    setImportError("");
    setImported(null);
    let exportJson: unknown;
    try {
      exportJson = JSON.parse(exportText);
    } catch {
      setImportError("That is not valid JSON. Paste the full Data Export from the game.");
      return;
    }
    const ore = parseOre(oreText);
    const magic = parseMagic(magicText);
    if (!ore.ok || !magic.ok) {
      setImportError(!ore.ok ? ore.error : (magic as { error: string }).error);
      return;
    }
    const parsed = parseBalances(balances);
    if (!parsed.ok) {
      setBalanceErrors(parsed.errors);
      setImportError("Enter all three balances. The game export does not include them. Type 0 for a balance that is really empty.");
      const firstBad = (["gold", "elixir", "dark_elixir"] as const).find((k) => parsed.errors[k]);
      document.getElementById(`vp-bal-input-${firstBad ?? "gold"}`)?.focus();
      return;
    }
    setBalanceErrors({});
    setImporting(true);
    try {
      const out = await importVillage(exportJson, parsed.value, exportIsSample ? "sample" : "export", { ore: ore.value, magic_items: magic.value });
      resetResults();
      setSnapshot(out.snapshot);
      setImported({ notes: out.notes, unmapped: out.unmapped });
    } catch (e) {
      setImportError(e instanceof Error ? e.message : "Import failed.");
    } finally {
      setImporting(false);
    }
  }

  function setWar(war: War) {
    setStartLocal(toLocalInput(war.start));
    setEndLocal(toLocalInput(war.end));
    setWarError("");
  }

  async function run(previous: Schedule | null) {
    if (!snapshot) return;
    const problem = warWindowError(startLocal, endLocal);
    setWarError(problem ?? "");
    if (problem) return;
    const war = { start: fromLocalInput(startLocal), end: fromLocalInput(endLocal) };
    const id = ++request.current;
    setBusy(true);
    setError("");
    try {
      const out = await planVillage(snapshot, war, previous);
      if (id !== request.current) return; // superseded by a newer request or a new village
      setResult(out);
      setResultWar(war);
      void syncHeroesToAttack(out.hero_availability, war, lastProjectId("attack")); // keeps Attack's hero list in step
    } catch (e) {
      if (id === request.current) setError(e instanceof Error ? e.message : "The planner is unavailable.");
    } finally {
      if (id === request.current) setBusy(false);
    }
  }

  const final = result?.schedule ?? null;
  const moved = Boolean(result?.revision);
  const windowChanged =
    !!result && !!resultWar && !warWindowError(startLocal, endLocal) &&
    (fromLocalInput(startLocal) !== resultWar.start || fromLocalInput(endLocal) !== resultWar.end);
  const isSample = !!snapshot?.sample;

  return (
    <div className="page">
      <Header />
      <main className="workflow-main village" id="main">
        <ScreenHead
          title="Village Planner"
          lead="Import your village, enter your real balances and war window, and get an upgrade schedule that the Chief Reviewer checks. It only suggests: you start every upgrade yourself."
        />

        {!sample && !loadError && !snapshot && <p role="status" className="muted">Loading the demo village…</p>}
        {loadError && (
          <p role="alert" className="vp-error">
            The demo village could not be loaded ({loadError}). Importing your own village below still works.{" "}
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setSampleTry((n) => n + 1)}>
              Try the demo again
            </button>
          </p>
        )}

        {
          <>
            {snapshot && (
              <p className={`vp-source ${isSample ? "is-sample" : ""}`} role="status">
                {isSample ? <span className="badge badge-gold">Sample data</span> : <span className="badge badge-grass">Your village</span>}{" "}
                {isSample ? "Labelled sample village, not your account" : "Imported from your in-game export"} · taken {when(snapshot.taken_at)} · source{" "}
                {snapshot.source}
                {snapshot.town_hall ? ` · Town Hall ${snapshot.town_hall}` : ""}
              </p>
            )}

            <section className="panel" aria-labelledby="vp-import-h">
              <div className="panel-head">
                <h2 id="vp-import-h">1. Your village</h2>
                {!isSample && sample && (
                  <button type="button" className="btn btn-ghost btn-sm" onClick={useSampleVillage}>
                    Switch back to the sample village
                  </button>
                )}
              </div>
              <div className="panel-body vp-grid">
                <p className="muted vp-wide">
                  In the game: Settings, More Settings, Data Export. Paste the JSON here or choose the saved file. The export has no resource
                  balances, so enter them yourself.
                </p>
                <label className="vp-area vp-wide">
                  <span>Data Export JSON</span>
                  <textarea
                    rows={6}
                    value={exportText}
                    spellCheck={false}
                    onChange={(e) => {
                      setExportText(e.target.value);
                      setExportIsSample(false);
                    }}
                  />
                </label>
                <label className="field vp-wide">
                  Or choose an export file
                  <input type="file" accept=".json,application/json" onChange={(e) => void onFile(e.target.files?.[0])} />
                </label>
                {(
                  [
                    ["gold", "Gold"],
                    ["elixir", "Elixir"],
                    ["dark_elixir", "Dark Elixir"],
                  ] as const
                ).map(([key, label]) => (
                  <label className="field" key={key}>
                    {label} balance
                    <input
                      id={`vp-bal-input-${key}`}
                      inputMode="numeric"
                      autoComplete="off"
                      value={balances[key]}
                      aria-invalid={balanceErrors[key] ? true : undefined}
                      aria-describedby={balanceErrors[key] ? `vp-bal-${key}` : undefined}
                      onChange={(e) => setBalances({ ...balances, [key]: e.target.value })}
                    />
                    {balanceErrors[key] && (
                      <span id={`vp-bal-${key}`} className="vp-error">
                        {balanceErrors[key]}
                      </span>
                    )}
                  </label>
                ))}
                <fieldset className="vp-wide" aria-label="Blacksmith ore and magic items">
                  <legend>Blacksmith ore and magic items (optional)</legend>
                  <p className="muted">
                    Equipment upgrades are paid in ore and need your real balance. Leave the ore blank and none are planned. Magic items are
                    only suggested if you list them here.
                  </p>
                  {(["shiny", "glowy", "starry"] as const).map((k) => (
                    <label className="field" key={k}>
                      {k[0].toUpperCase() + k.slice(1)} ore
                      <input id={`vp-ore-${k}`} inputMode="numeric" autoComplete="off" value={oreText[k]} onChange={(e) => setOreText({ ...oreText, [k]: e.target.value })} />
                    </label>
                  ))}
                  {MAGIC_ITEMS.map(([id, label]) => (
                    <label className="field" key={id}>
                      {label} (how many you hold)
                      <input id={`vp-magic-${id}`} inputMode="numeric" autoComplete="off" value={magicText[id] ?? ""} onChange={(e) => setMagicText({ ...magicText, [id]: e.target.value })} />
                    </label>
                  ))}
                </fieldset>
                <div className="vp-actions vp-wide">
                  <button type="button" className="btn" disabled={!sample} onClick={loadSampleExport}>
                    Load the sample export
                  </button>
                  <button type="button" className="btn btn-primary" disabled={importing || !exportText.trim()} onClick={() => void doImport()}>
                    {importing ? "Importing…" : "Import village"}
                  </button>
                </div>
                {exportIsSample && (
                  <p className="muted vp-wide" role="note">
                    This is the sample export. It will be imported and labelled as sample data.
                  </p>
                )}
                {importError && (
                  <p role="alert" className="vp-error vp-wide">
                    {importError}
                  </p>
                )}
                {imported && (
                  <div role="status" className="vp-wide">
                    <p>Imported. Your balances were typed by you; everything else came from the export.</p>
                    {imported.notes.map((n, i) => (
                      <p key={i} className="muted">{n}</p>
                    ))}
                    {imported.unmapped.length > 0 && (
                      <p className="muted">
                        Not recognised and ignored: {imported.unmapped.map((u) => `${u.section} #${u.data} (level ${u.lvl})`).join(", ")}.
                      </p>
                    )}
                  </div>
                )}
              </div>
            </section>

            {snapshot && (
            <section className="panel" aria-labelledby="vp-war-h">
              <div className="panel-head">
                <h2 id="vp-war-h">2. War window</h2>
                {isSample && sample && (
                  <div className="vp-actions">
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => setWar(sample.war)}>
                      Sample war date
                    </button>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => setWar(sample.war_earlier)}>
                      Earlier sample war date
                    </button>
                  </div>
                )}
              </div>
              <div className="panel-body vp-grid">
                <label className="field">
                  War start
                  <input type="datetime-local" value={startLocal} onChange={(e) => setStartLocal(e.target.value)} aria-invalid={warError ? true : undefined} />
                </label>
                <label className="field">
                  War end
                  <input type="datetime-local" value={endLocal} onChange={(e) => setEndLocal(e.target.value)} aria-invalid={warError ? true : undefined} />
                </label>
                <p className="muted vp-wide">
                  Times are in your time zone: <strong>{tz}</strong>. The planner receives them as exact instants, so it never guesses a zone.
                </p>
                {warError && (
                  <p role="alert" className="vp-error vp-wide">
                    {warError}
                  </p>
                )}
                <div className="vp-actions vp-wide">
                  <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void run(null)}>
                    {busy ? "Planning…" : "Generate schedule"}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    disabled={busy || !result}
                    onClick={() => void run(final ?? result?.proposal ?? null)}
                    aria-describedby="vp-rereview-hint"
                  >
                    Re-review with this war window
                  </button>
                </div>
                <p id="vp-rereview-hint" className="muted vp-wide">
                  Moved the war? Change the window above and re-review: the Chief Reviewer checks the schedule you already have against the new
                  window and revises it if needed.
                </p>
                {busy && <p role="status" className="vp-wide">Planning and reviewing…</p>}
                {error && (
                  <p role="alert" className="vp-error vp-wide">
                    {error}
                  </p>
                )}
              </div>
            </section>
            )}

            {result && resultWar && (
              <section className="panel" aria-labelledby="vp-result-h">
                <div className="panel-head">
                  <h2 id="vp-result-h" ref={resultHeading} tabIndex={-1}>
                    3. Schedule and Chief Reviewer
                  </h2>
                  {isSample && <span className="badge badge-gold">Sample data</span>}
                </div>
                <div className="panel-body" aria-live="polite">
                  <p className="vp-verdict">
                    <strong className={result.status === "approved" ? "vp-ok" : "vp-bad"}>
                      {result.status === "approved" ? "Approved" : "Blocked"}
                    </strong>{" "}
                    · {result.mode === "fixture" ? "fixture output" : "computed by the Python planner"} · war {when(resultWar.start)} to{" "}
                    {when(resultWar.end)}
                    {isSample ? " · sample village" : ""}
                  </p>
                  {windowChanged && (
                    <p role="note" className="vp-error">
                      The war window above has changed since this result. Re-review to update it.
                    </p>
                  )}
                  <IssueList title={moved ? "Chief Reviewer, first check" : "Chief Reviewer"} review={result.review} />
                  {result.revision_review && <IssueList title="After revision" review={result.revision_review} />}
                  {final ? <Jobs schedule={final} /> : <p role="alert" className="vp-error">No schedule was approved. See the blocking issues above.</p>}
                  <article className="vp-card">
                    <h3>Hero availability for the war</h3>
                    <ul>
                      {result.hero_availability.map((h) => (
                        <li key={h.item}>
                          {h.item}: {h.available_for_war ? "available" : "unavailable"} · {h.reason}
                        </li>
                      ))}
                    </ul>
                  </article>
                </div>
              </section>
            )}
          </>
        }
      </main>
    </div>
  );
}
