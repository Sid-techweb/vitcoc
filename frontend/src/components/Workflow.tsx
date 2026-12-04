import { Link, NavLink, Outlet, useOutletContext, useParams } from "react-router-dom";
import { Check, Lock, RefreshCw } from "lucide-react";
import type { Kind, Project } from "../lib/api";
import { useProject } from "../lib/project";
import { Footer, Header, useCaps } from "./Shell";
import "./workflow.css";

export interface StepDef {
  slug: string; // "" = the upload step
  label: string;
  capability?: "detection" | "army_builder" | "strategy" | "attack_plan" | "layout_generation" | "analysis";
}

export const STEPS: Record<Kind, StepDef[]> = {
  attack: [
    { slug: "", label: "Upload" },
    { slug: "detect", label: "Detect", capability: "detection" },
    { slug: "army", label: "Your army", capability: "army_builder" },
    { slug: "strategy", label: "Strategy", capability: "strategy" },
    { slug: "plan", label: "Attack plan", capability: "attack_plan" },
  ],
  build: [
    { slug: "", label: "Upload" },
    { slug: "analysis", label: "Analyse", capability: "detection" },
    { slug: "layout", label: "New layout", capability: "layout_generation" },
    { slug: "compare", label: "Compare", capability: "layout_generation" },
  ],
};

export const TITLES: Record<Kind, string> = { attack: "Attack a Base", build: "Build a Base" };

export function StepRail({ kind, project }: { kind: Kind; project: Project | null }) {
  const { caps } = useCaps();
  const steps = STEPS[kind];
  return (
    <nav className="steprail" aria-label={`${TITLES[kind]} steps`}>
      <ol>
        {steps.map((s, i) => {
          const live = !s.capability || caps?.[s.capability];
          const ms = s.capability ? caps?.upcoming[s.capability] : undefined;
          const done = (s.slug === "" && !!project?.screenshot) || (s.slug === "army" && !!project?.army);
          const to = project ? `/${kind}/${project.id}${s.slug ? "/" + s.slug : ""}` : `/${kind}`;
          const locked = !project && s.slug !== "";
          const inner = (
            <>
              <span className={`step-num ${done ? "is-done" : ""}`} aria-hidden>
                {done ? <Check size={14} strokeWidth={3} /> : locked ? <Lock size={12} /> : i + 1}
              </span>
              <span className="step-label">{s.label}</span>
              {!live && ms && <span className="step-ms">{ms}</span>}
            </>
          );
          return (
            <li key={s.label}>
              {locked ? (
                <span className="step is-locked" aria-disabled="true" data-tip="Upload a screenshot first" data-tip-pos="bottom">
                  {inner}
                </span>
              ) : (
                <NavLink
                  end
                  to={to}
                  className={({ isActive }) => `step ${isActive ? "is-current" : ""}`}
                  data-tip={!live && ms ? `${s.label} is not built yet. It arrives in ${ms}.` : undefined}
                  data-tip-pos="bottom"
                >
                  {inner}
                </NavLink>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

export type WorkflowCtx = { project: Project; setProject: (p: Project) => void; kind: Kind };
export const useWorkflow = () => useOutletContext<WorkflowCtx>();

/** Frame for /attack/:id/* and /build/:id/*: loads the project so a refresh restores the exact upload. */
export function WorkflowLayout({ kind }: { kind: Kind }) {
  const { id } = useParams();
  const p = useProject(id, kind);
  const project = p.state === "ready" ? p.project : null;
  return (
    <div className="page">
      <Header>
        <StepRail kind={kind} project={project} />
      </Header>
      <div className="steprail-mobile">
        <StepRail kind={kind} project={project} />
      </div>
      <main className="workflow-main" id="main">
        {p.state === "loading" && (
          <div className="state-block" aria-busy="true">
            <div className="spinner" />
            <p className="muted">Loading your upload</p>
          </div>
        )}
        {p.state === "missing" && (
          <div className="state-block panel">
            <img src="/game-assets/building/builders-hut/1.png" alt="" width={96} />
            <h2>This upload no longer exists</h2>
            <p className="muted">It may have been removed. Your screenshots are only kept until you remove them.</p>
            <Link to={`/${kind}`} className="btn btn-primary">
              Start a new upload
            </Link>
          </div>
        )}
        {p.state === "error" && (
          <div className="state-block panel">
            <h2>Could not load this upload</h2>
            <p className="muted">{p.message}</p>
            <button className="btn" onClick={p.reload}>
              <RefreshCw size={18} /> Try again
            </button>
          </div>
        )}
        {project && <Outlet context={{ project, setProject: p.setProject, kind } satisfies WorkflowCtx} />}
      </main>
      <Footer />
    </div>
  );
}

/** Page title row used by every workflow screen. */
export function ScreenHead({ title, lead, actions }: { title: string; lead?: string; actions?: React.ReactNode }) {
  return (
    <div className="screen-head">
      <div>
        <h1 className="screen-title">{title}</h1>
        {lead && <p className="screen-lead">{lead}</p>}
      </div>
      {actions && <div className="screen-actions">{actions}</div>}
    </div>
  );
}
