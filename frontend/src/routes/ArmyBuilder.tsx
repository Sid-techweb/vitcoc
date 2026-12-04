import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, Check, CircleAlert, Copy, FolderOpen, Lock, Minus, Plus, Save, Swords, Trash2 } from "lucide-react";
import {
  ApiError,
  attachArmy,
  createArmy,
  deleteArmy,
  duplicateArmy,
  listArmies,
  updateArmy,
  validateArmy,
  type Army,
  type ArmyBuildings,
  type ArmyReport,
  type Issue,
  type SavedArmy,
  getDetection,
  type Slot,
} from "../lib/api";
import { labMax, TH7, type Catalog, type SpellInfo, type TroopInfo, type UnitInfo } from "../lib/catalog";
import { TOWN_HALLS, isProvisional, lockedNote } from "../lib/rules";
import { cachedCatalog, catalogOr7, loadCatalog } from "../lib/catalogs";
import { Icon } from "../components/Icon";
import { useToast } from "../components/Shell";
import { ScreenHead, useWorkflow } from "../components/Workflow";
import "./army.css";

const campMax = (c: Catalog) => Math.max(...Object.keys(c.army.camp_capacity_by_level).map(Number));
type Group = "troops" | "spells" | "cc_troops" | "cc_spells" | "sieges";

export const blankArmy = (c: Catalog = TH7): Army => ({
  name: "My army",
  town_hall: c.town_hall,
  buildings: {
    barracks: c.army.barracks_max,
    dark_barracks: c.army.dark_barracks_max,
    spell_factory: c.army.spell_factory_max,
    laboratory: c.army.laboratory_max,
    workshop: c.army.workshop_max ?? 0,
    camp_levels: Array(c.army.camps).fill(campMax(c)),
  },
  troops: [],
  spells: [],
  cc_troops: [],
  cc_spells: [],
  sieges: [],
  king_level: null,
  heroes: {},
});

const space = (slots: Slot[], units: UnitInfo[]) =>
  slots.reduce((n, s) => n + s.count * (units.find((u) => u.id === s.id)?.housing ?? 0), 0);

export function capacities(a: Army, c: Catalog = TH7) {
  return {
    housing: a.buildings.camp_levels.reduce((n, lv) => n + (c.army.camp_capacity_by_level[String(lv)] ?? 0), 0),
    spells: c.army.spell_capacity_by_factory[String(a.buildings.spell_factory)] ?? 0,
    cc: c.army.cc_troop_capacity,
  };
}

function lockReason(u: UnitInfo, group: Group, b: ArmyBuildings): string | null {
  if (group === "cc_troops" || group === "cc_spells") return null; // donated units do not need your own buildings
  if (group === "sieges") {
    const req = (u as unknown as { workshop_required: number }).workshop_required;
    return (b.workshop ?? 0) < req ? `Needs Siege Workshop ${req}` : null;
  }
  if (group === "spells") {
    const req = (u as SpellInfo).factory_required;
    return b.spell_factory < req ? `Needs Spell Factory ${req}` : null;
  }
  const t = u as TroopInfo;
  if (t.dark) return b.dark_barracks < t.barracks_required ? `Needs Dark Barracks ${t.barracks_required}` : null;
  return b.barracks < t.barracks_required ? `Needs Barracks ${t.barracks_required}` : null;
}

const draftKey = (pid: string) => `clash-ai:army-draft:${pid}`;

export default function ArmyBuilder() {
  const { project, setProject } = useWorkflow();
  const nav = useNavigate();
  const toast = useToast();
  const initial = useMemo<{ army: Army; source: string | null }>(() => {
    const saved = sessionStorage.getItem(draftKey(project.id));
    if (saved) {
      try {
        return JSON.parse(saved);
      } catch {
        /* ignore a corrupt draft */
      }
    }
    return project.army ? { army: project.army.army, source: project.army.source_id } : { army: blankArmy(), source: null };
  }, [project.id, project.army]);
  const [army, setArmy] = useState<Army>({ ...initial.army, town_hall: initial.army.town_hall ?? 7, heroes: initial.army.heroes ?? {} });
  const [cat, setCat] = useState<Catalog | null>(() => cachedCatalog(initial.army.town_hall ?? 7));
  const [enemyTh, setEnemyTh] = useState<number | null>(() => Number(localStorage.getItem(`clash-ai:enemy-th:${project.id}`)) || null);
  const [editingId, setEditingId] = useState<string | null>(initial.source);
  const [baseline, setBaseline] = useState(JSON.stringify(initial.army));
  const [report, setReport] = useState<ArmyReport | null>(null);
  const [checkFailed, setCheckFailed] = useState<string | null>(null);
  const [saved, setSaved] = useState<SavedArmy[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [toDelete, setToDelete] = useState<SavedArmy | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  const C = cat ?? catalogOr7(army.town_hall);
  const dirty = JSON.stringify(army) !== baseline;
  const caps = capacities(army, C);
  const used = {
    housing: space(army.troops, C.troops),
    spells: space(army.spells, C.spells),
    cc: space(army.cc_troops, C.troops),
    ccSpells: space(army.cc_spells ?? [], C.spells),
    sieges: (army.sieges ?? []).reduce((n, s) => n + s.count, 0),
  };

  // the catalog for the chosen Town Hall (Town Hall 7 ships with the app, others come from the server)
  useEffect(() => {
    if (cat?.town_hall === army.town_hall) return;
    let live = true;
    loadCatalog(army.town_hall)
      .then((c) => live && setCat(c))
      .catch((e) => live && setCheckFailed(e.message));
    return () => {
      live = false;
    };
  }, [army.town_hall, cat]);

  // the enemy Town Hall from the upload steps decides which Town Halls you can choose (+/- 6)
  useEffect(() => {
    if (enemyTh) return;
    getDetection(project.id)
      .then((d) => d?.enemy_town_hall.level && setEnemyTh(d.enemy_town_hall.level))
      .catch(() => undefined);
  }, [project.id, enemyTh]);

  // keep an unsaved draft across refreshes of this attack
  useEffect(() => {
    sessionStorage.setItem(draftKey(project.id), JSON.stringify({ army, source: editingId }));
  }, [army, editingId, project.id]);

  // server validation is the source of truth; debounced while the user edits
  useEffect(() => {
    const ctl = new AbortController();
    const t = setTimeout(() => {
      validateArmy(army, ctl.signal)
        .then((r) => {
          setReport(r);
          setCheckFailed(null);
        })
        .catch((e) => {
          if (!ctl.signal.aborted) setCheckFailed(e instanceof ApiError ? e.message : "Validation failed.");
        });
    }, 180);
    return () => {
      clearTimeout(t);
      ctl.abort();
    };
  }, [army]);

  const refreshSaved = () =>
    listArmies()
      .then(setSaved)
      .catch(() => setSaved([]));
  useEffect(() => {
    refreshSaved();
  }, []);

  const issuesFor = (field: string) => report?.issues.filter((i) => i.field === field) ?? [];

  function setSlot(group: Group, id: string, slot: Slot | null) {
    setArmy((a) => {
      const list = (a[group] ?? []).filter((s) => s.id !== id);
      if (slot) {
        const at = (a[group] ?? []).findIndex((s) => s.id === id);
        list.splice(at < 0 ? list.length : at, 0, slot);
      }
      return { ...a, [group]: list } as Army;
    });
  }
  const setB = (patch: Partial<ArmyBuildings>) => setArmy((a) => ({ ...a, buildings: { ...a.buildings, ...patch } }));

  const thRange = (() => {
    // your Town Hall is independent of the enemy's: every level is available
    const list = new Set<number>(TOWN_HALLS);
    list.add(army.town_hall);
    return [...list].sort((a, b) => a - b);
  })();

  function changeTownHall(th: number) {
    loadCatalog(th)
      .then((c) => {
        setCat(c);
        setArmy((a) => ({ ...blankArmy(c), name: a.name }));
        setEditingId(null);
      })
      .catch((e) => toast("error", e.message));
  }

  function load(s: SavedArmy | null) {
    const next = s ? { ...s.army, town_hall: s.army.town_hall ?? 7, heroes: s.army.heroes ?? {} } : blankArmy(C);
    if (s) loadCatalog(next.town_hall).then(setCat).catch(() => undefined);
    setArmy(next);
    setEditingId(s?.id ?? null);
    setBaseline(JSON.stringify(next));
  }

  async function run<T>(fn: () => Promise<T>, ok: (v: T) => void) {
    setBusy(true);
    try {
      ok(await fn());
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const save = (asNew: boolean) =>
    run(
      () => (editingId && !asNew ? updateArmy(editingId, army) : createArmy(army)),
      (s) => {
        setEditingId(s.id);
        setBaseline(JSON.stringify(s.army));
        refreshSaved();
        toast("ok", `Saved "${s.army.name}".`);
      },
    );

  const useArmy = () =>
    run(
      () => attachArmy(project.id, army, editingId && !dirty ? editingId : null),
      (p) => {
        setProject(p);
        sessionStorage.removeItem(draftKey(project.id));
        toast("ok", `"${army.name}" is locked in for this attack.`);
        nav(`/attack/${project.id}/strategy`);
      },
    );

  const valid = !!report?.valid && !checkFailed;
  const errors = report?.issues.filter((i) => i.severity === "error") ?? [];
  const warnings = report?.issues.filter((i) => i.severity === "warning") ?? [];
  const lvlOptions = (n: number, from = 1) => Array.from({ length: n - from + 1 }, (_, i) => i + from);

  if (!cat || cat.town_hall !== army.town_hall) return <p className="muted panel-body">Loading Town Hall {army.town_hall} data</p>;

  return (
    <div className="army">
      <ScreenHead
        title="Your army"
        lead="Set the troops and spells you actually have. Strategy recommendations and the attack plan only ever use this army."
      />

      <div className="army-grid">
        <div className="army-editor">
          {/* identity + buildings */}
          <section className="panel army-setup" aria-labelledby="setup-h">
            <div className="panel-head">
              <h2 id="setup-h">Army buildings</h2>
              <span className="muted small">These decide what is unlocked and the highest levels you can pick.</span>
            </div>
            <div className="setup-row">
              <label className="field field-name">
                <span>Army name</span>
                <input
                  value={army.name}
                  maxLength={60}
                  onChange={(e) => setArmy((a) => ({ ...a, name: e.target.value }))}
                  data-testid="army-name"
                />
              </label>
              <label className="field">
                <span>Town Hall</span>
                <select value={army.town_hall} onChange={(e) => changeTownHall(Number(e.target.value))} data-testid="army-th">
                  {thRange.map((n) => (
                    <option key={n} value={n}>
                      Town Hall {n}{isProvisional(n) ? " (provisional data)" : ""}
                    </option>
                  ))}
                </select>
              </label>
              <LevelField label="Barracks" value={army.buildings.barracks} options={lvlOptions(C.army.barracks_max)} onChange={(v) => setB({ barracks: v })} />
              <LevelField
                label="Dark Barracks"
                value={army.buildings.dark_barracks}
                options={lvlOptions(C.army.dark_barracks_max, 0)}
                none="Not built"
                onChange={(v) => setB({ dark_barracks: v })}
              />
              <LevelField
                label="Spell Factory"
                value={army.buildings.spell_factory}
                options={lvlOptions(C.army.spell_factory_max, 0)}
                none="Not built"
                onChange={(v) => setB({ spell_factory: v })}
              />
              <LevelField label="Laboratory" value={army.buildings.laboratory} options={lvlOptions(C.army.laboratory_max)} onChange={(v) => setB({ laboratory: v })} />
              {(C.army.workshop_max ?? 0) > 0 && (
                <LevelField
                  label="Siege Workshop"
                  value={army.buildings.workshop ?? 0}
                  options={lvlOptions(C.army.workshop_max ?? 0, 0)}
                  none="Not built"
                  onChange={(v) => setB({ workshop: v })}
                />
              )}
            </div>
            {isProvisional(army.town_hall) && (
              <p className="muted small panel-body" data-testid="provisional-note">
                Town Hall {army.town_hall} data comes from secondary sources and is provisional; levels may change.
              </p>
            )}
            {[lockedNote("spell_factory", army.town_hall), lockedNote("laboratory", army.town_hall), lockedNote("heroes", army.town_hall), lockedNote("siege_workshop", army.town_hall)]
              .filter(Boolean)
              .map((n) => (
                <p key={n} className="muted small panel-body" data-testid="locked-note">{n}</p>
              ))}
            <div className="setup-row">
              <fieldset className="camps">
                <legend>Army Camp levels</legend>
                {army.buildings.camp_levels.map((lv, i) => (
                  <select
                    key={i}
                    value={lv}
                    aria-label={`Army Camp ${i + 1} level`}
                    onChange={(e) => {
                      const next = [...army.buildings.camp_levels];
                      next[i] = Number(e.target.value);
                      setB({ camp_levels: next });
                    }}
                  >
                    {lvlOptions(campMax(C)).map((n) => (
                      <option key={n} value={n}>
                        Lv {n} ({C.army.camp_capacity_by_level[String(n)]})
                      </option>
                    ))}
                  </select>
                ))}
              </fieldset>
              {C.heroes.map((h) => {
                const lv = army.heroes[h.id];
                return (
                  <div className="hero-field" key={h.id}>
                    <span className="hero-icon">
                      <Icon src={h.icon} name={h.name} width={44} height={44} />
                    </span>
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={lv !== undefined}
                        onChange={(e) =>
                          setArmy((a) => {
                            const next = { ...a.heroes };
                            if (e.target.checked) next[h.id] = h.max_level;
                            else delete next[h.id];
                            return { ...a, heroes: next, king_level: null };
                          })
                        }
                      />
                      {h.name}
                    </label>
                    {lv !== undefined && (
                      <select
                        aria-label={`${h.name} level`}
                        value={lv}
                        onChange={(e) => setArmy((a) => ({ ...a, heroes: { ...a.heroes, [h.id]: Number(e.target.value) } }))}
                      >
                        {lvlOptions(h.max_level).map((n) => (
                          <option key={n} value={n}>
                            Level {n}
                          </option>
                        ))}
                      </select>
                    )}
                  </div>
                );
              })}
            </div>
          </section>

          <UnitSection
            title="Troops"
            hint={`Each troop takes housing space in your ${C.army.camps} Army Camps.`}
            group="troops"
            units={C.troops}
            slots={army.troops}
            buildings={army.buildings}
            left={caps.housing - used.housing}
            unitWord="space"
            issuesFor={issuesFor}
            onSlot={setSlot}
          />
          <UnitSection
            title="Spells"
            hint={`Spell Factory level ${army.buildings.spell_factory} holds ${caps.spells} spell space.`}
            group="spells"
            units={C.spells}
            slots={army.spells}
            buildings={army.buildings}
            left={caps.spells - used.spells}
            unitWord="space"
            issuesFor={issuesFor}
            onSlot={setSlot}
          />
          {C.army.cc_troop_capacity > 0 && (
          <UnitSection
            title="Clan Castle troops"
            hint={`Donated troops fill the castle's own ${C.army.cc_troop_capacity} space, separate from your camps, and can be above your own levels (up to the castle's cap).${C.army.cc_spell_capacity ? "" : " A castle this size holds no spells."}`}
            group="cc_troops"
            units={C.troops}
            slots={army.cc_troops}
            buildings={army.buildings}
            left={caps.cc - used.cc}
            unitWord="space"
            issuesFor={issuesFor}
            onSlot={setSlot}
            compact
          />
          )}
          {(C.army.cc_spell_capacity ?? 0) > 0 && (
            <UnitSection
              title="Clan Castle spells"
              hint={`Donated spells fill the castle's own ${C.army.cc_spell_capacity} spell space. They count as spells you bring, and the plan uses them.`}
              group="cc_spells"
              units={C.spells}
              slots={army.cc_spells ?? []}
              buildings={army.buildings}
              left={C.army.cc_spell_capacity - used.ccSpells}
              unitWord="space"
              issuesFor={issuesFor}
              onSlot={setSlot}
              compact
            />
          )}
          {(C.sieges?.length ?? 0) > 0 && (
            <UnitSection
              title="Siege machines"
              hint={`Your Workshop holds ${C.army.siege_capacity ?? 1} machine(s); they take no troop space.`}
              group="sieges"
              units={C.sieges ?? []}
              slots={army.sieges ?? []}
              buildings={army.buildings}
              left={(C.army.siege_capacity ?? 1) - used.sieges}
              unitWord="space"
              issuesFor={issuesFor}
              onSlot={setSlot}
              compact
            />
          )}
        </div>

        {/* summary rail */}
        <aside className="army-side" aria-label="Army summary">
          <section className="panel army-summary">
            <div className="meters" data-testid="army-meters">
              <Meter label="Housing space" used={used.housing} cap={caps.housing} tone="grass" testId="meter-housing" />
              <Meter label="Spell space" used={used.spells} cap={caps.spells} tone="elixir" testId="meter-spells" />
              {caps.cc > 0 && <Meter label="Clan Castle" used={used.cc} cap={caps.cc} tone="sky" testId="meter-cc" />}
            </div>

            <div className="army-check" aria-live="polite" data-testid="army-check">
              {checkFailed ? (
                <p className="issue issue-error">
                  <CircleAlert size={16} /> {checkFailed}
                </p>
              ) : !report ? (
                <p className="muted small">Checking against Town Hall {army.town_hall} data</p>
              ) : (
                <>
                  {errors.map((i) => (
                    <IssueLine key={i.field + i.code} issue={i} />
                  ))}
                  {warnings.map((i) => (
                    <IssueLine key={i.field + i.code} issue={i} />
                  ))}
                  {valid && (
                    <p className="issue issue-ok">
                      <Check size={16} /> Valid for Town Hall {army.town_hall}.
                    </p>
                  )}
                </>
              )}
            </div>

            <div className="army-actions">
              <button
                className="btn btn-primary btn-lg"
                disabled={!valid || busy || army.troops.length === 0}
                onClick={useArmy}
                data-testid="use-army"
                data-tip={!valid ? "Fix the errors above first" : army.troops.length === 0 ? "Add at least one troop" : undefined}
              >
                <Swords size={20} /> Use this army
              </button>
              <div className="army-actions-row">
                <button className="btn" disabled={!valid || busy || (!dirty && !!editingId)} onClick={() => save(false)} data-testid="save-army">
                  <Save size={18} /> {editingId ? "Save changes" : "Save army"}
                </button>
                {editingId && (
                  <button className="btn btn-ghost" disabled={!valid || busy} onClick={() => save(true)} data-testid="save-army-new">
                    Save as new
                  </button>
                )}
              </div>
              {dirty && <span className="badge badge-gold unsaved">Unsaved changes</span>}
              {project.army && (
                <p className="muted small">
                  This attack currently uses <strong>{project.army.army.name}</strong>.
                </p>
              )}
            </div>
          </section>

          <section className="panel saved-armies" aria-labelledby="saved-h">
            <div className="panel-head">
              <h2 id="saved-h">Saved armies</h2>
              <button className="btn btn-ghost btn-sm" onClick={() => load(null)} data-testid="new-army">
                <Plus size={16} /> New
              </button>
            </div>
            {saved === null ? (
              <p className="muted small panel-body">Loading</p>
            ) : saved.length === 0 ? (
              <p className="muted small panel-body">No saved armies yet. Save this one to reuse it next time.</p>
            ) : (
              <ul className="saved-list">
                {saved.map((s) => (
                  <li key={s.id} className={s.id === editingId ? "is-editing" : ""} data-testid="saved-army">
                    <div className="saved-icons" aria-hidden>
                      {s.army.troops.slice(0, 4).map((t) => (
                        <Icon key={t.id} src={catalogOr7(s.army.town_hall).troops.find((u) => u.id === t.id)?.icon} name={t.id} />
                      ))}
                    </div>
                    <div className="saved-text">
                      <strong>{s.army.name}</strong>
                      <span className="muted small">
                        TH{s.army.town_hall ?? 7}: {space(s.army.troops, catalogOr7(s.army.town_hall).troops)} housing, {space(s.army.spells, catalogOr7(s.army.town_hall).spells)} spell space
                        {s.id === editingId ? ", editing" : ""}
                      </span>
                    </div>
                    <div className="saved-btns">
                      <button className="btn btn-icon btn-sm" aria-label={`Load ${s.army.name}`} data-tip="Load" data-tip-pos="left" onClick={() => load(s)}>
                        <FolderOpen size={16} />
                      </button>
                      <button
                        className="btn btn-icon btn-sm"
                        aria-label={`Duplicate ${s.army.name}`}
                        data-tip="Duplicate"
                        data-tip-pos="left"
                        disabled={busy}
                        onClick={() => run(() => duplicateArmy(s.id), (d) => (refreshSaved(), toast("ok", `Duplicated as "${d.army.name}".`)))}
                      >
                        <Copy size={16} />
                      </button>
                      <button
                        className="btn btn-icon btn-sm"
                        aria-label={`Delete ${s.army.name}`}
                        data-tip="Delete"
                        data-tip-pos="left"
                        onClick={() => {
                          setToDelete(s);
                          dialog.current?.showModal();
                        }}
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </aside>
      </div>

      <dialog ref={dialog} className="confirm" onClose={() => setToDelete(null)}>
        <h3>Delete saved army</h3>
        <p className="muted">
          Delete <strong>{toDelete?.army.name}</strong>? This cannot be undone. Attacks that already use it keep their own copy.
        </p>
        <div className="confirm-actions">
          <button className="btn" onClick={() => dialog.current?.close()}>
            Keep it
          </button>
          <button
            className="btn btn-danger"
            data-testid="confirm-delete-army"
            onClick={() => {
              const s = toDelete!;
              dialog.current?.close();
              run(
                () => deleteArmy(s.id),
                () => {
                  if (s.id === editingId) setEditingId(null);
                  refreshSaved();
                  toast("ok", `Deleted "${s.army.name}".`);
                },
              );
            }}
          >
            Delete army
          </button>
        </div>
      </dialog>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------ parts */

function LevelField({
  label,
  value,
  options,
  none,
  onChange,
}: {
  label: string;
  value: number;
  options: number[];
  none?: string;
  onChange: (v: number) => void;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      <select aria-label={label} value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {options.map((n) => (
          <option key={n} value={n}>
            {n === 0 && none ? none : `Level ${n}`}
          </option>
        ))}
      </select>
    </label>
  );
}

function Meter({ label, used, cap, tone, testId }: { label: string; used: number; cap: number; tone: string; testId: string }) {
  const over = used > cap;
  const pct = cap ? Math.min(100, (used / cap) * 100) : used ? 100 : 0;
  return (
    <div className={`meter ${over ? "is-over" : ""}`} data-testid={testId}>
      <div className="meter-head">
        <span>{label}</span>
        <span className="num">
          <strong>{used}</strong> / {cap}
        </span>
      </div>
      <div
        className="meter-bar"
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={cap}
        aria-valuenow={used}
        style={{ ["--tone" as string]: `var(--${over ? "threat" : tone})` }}
      >
        <span style={{ width: `${pct}%` }} />
      </div>
      <span className={`meter-left small ${over ? "" : "muted"}`}>
        {over ? `${used - cap} over capacity` : `${cap - used} free`}
      </span>
    </div>
  );
}

function IssueLine({ issue }: { issue: Issue }) {
  const err = issue.severity === "error";
  return (
    <p className={`issue ${err ? "issue-error" : "issue-warn"}`}>
      {err ? <CircleAlert size={16} /> : <AlertTriangle size={16} />} {issue.message}
    </p>
  );
}

function UnitSection({
  title,
  hint,
  group,
  units,
  slots,
  buildings,
  left,
  issuesFor,
  onSlot,
  compact,
}: {
  title: string;
  hint: string;
  group: Group;
  units: UnitInfo[];
  slots: Slot[];
  buildings: ArmyBuildings;
  left: number;
  unitWord: string;
  issuesFor: (f: string) => Issue[];
  onSlot: (g: Group, id: string, s: Slot | null) => void;
  compact?: boolean;
}) {
  return (
    <section className={`panel unit-section ${compact ? "is-compact" : ""}`} aria-labelledby={`${group}-h`}>
      <div className="panel-head">
        <h2 id={`${group}-h`}>{title}</h2>
        <span className="muted small">{hint}</span>
      </div>
      <div className="unit-grid">
        {units.map((u) => (
          <UnitCard
            key={u.id}
            unit={u}
            group={group}
            slot={slots.find((s) => s.id === u.id)}
            buildings={buildings}
            left={left}
            issues={issuesFor(`${group}.${u.id}`)}
            onSlot={(s) => onSlot(group, u.id, s)}
          />
        ))}
      </div>
    </section>
  );
}

function UnitCard({
  unit,
  group,
  slot,
  buildings,
  left,
  issues,
  onSlot,
}: {
  unit: UnitInfo;
  group: Group;
  slot?: Slot;
  buildings: ArmyBuildings;
  left: number;
  issues: Issue[];
  onSlot: (s: Slot | null) => void;
}) {
  const locked = lockReason(unit, group, buildings);
  const cc = group === "cc_troops";
  const top = cc ? (unit as TroopInfo).cc_max_level : unit.max_level;
  const allowed = cc ? top : labMax(unit, buildings.laboratory);
  const count = slot?.count ?? 0;
  const canAdd = unit.housing <= left;
  const err = issues.some((i) => i.severity === "error");
  const add = () => onSlot({ id: unit.id, count: count + 1, level: slot?.level ?? allowed });
  const sub = () => onSlot(count <= 1 ? null : { ...slot!, count: count - 1 });

  return (
    <article
      className={`unit-card ${count ? "is-selected" : ""} ${locked && !count ? "is-locked" : ""} ${err ? "has-error" : ""}`}
      data-testid={`unit-${group}-${unit.id}`}
    >
      <div className="unit-portrait">
        <Icon src={unit.icon} name={unit.name} loading="lazy" />
        {count > 0 && <span className="unit-count num">x{count}</span>}
        {slot && <span className="unit-level num">{slot.level}</span>}
        {locked && !count && (
          <span className="unit-lock">
            <Lock size={14} /> {locked}
          </span>
        )}
      </div>
      <div className="unit-info">
        <h3 className="unit-name">{unit.name}</h3>
        <span className="unit-housing small" data-tip={`Each ${unit.name} uses ${unit.housing} space`}>
          {unit.housing} space each
        </span>
      </div>
      <div className="unit-controls">
        <div className="stepper">
          <button
            className="btn btn-icon btn-sm"
            aria-label={`Remove one ${unit.name}`}
            disabled={!count}
            onClick={sub}
          >
            <Minus size={16} />
          </button>
          <input
            className="num"
            type="number"
            min={0}
            inputMode="numeric"
            aria-label={`${unit.name} quantity`}
            value={count}
            disabled={!!locked && !count}
            onChange={(e) => {
              const n = Math.max(0, Math.floor(Number(e.target.value) || 0));
              onSlot(n === 0 ? null : { id: unit.id, count: n, level: slot?.level ?? allowed });
            }}
          />
          <button
            className="btn btn-icon btn-sm"
            aria-label={`Add one ${unit.name}`}
            disabled={!!locked || !canAdd}
            onClick={add}
            data-tip={locked ? locked : !canAdd ? `Not enough space (${Math.max(0, left)} left)` : undefined}
          >
            <Plus size={16} />
          </button>
        </div>
        {slot && (
          <select
            aria-label={`${unit.name} level`}
            value={slot.level}
            onChange={(e) => onSlot({ ...slot, level: Number(e.target.value) })}
          >
            {Array.from({ length: top }, (_, i) => i + 1).map((n) => (
              <option key={n} value={n} disabled={n > allowed}>
                Level {n}
                {n > allowed ? ` (needs Lab ${unit.levels.find((l) => l.level === n)?.lab})` : ""}
              </option>
            ))}
          </select>
        )}
      </div>
      {slot && <span className="unit-sub small num">{slot.count * unit.housing} space</span>}
      {issues.map((i) => (
        <p key={i.code} className={`unit-issue small ${i.severity === "error" ? "" : "is-warn"}`}>
          {i.message}
        </p>
      ))}
    </article>
  );
}
