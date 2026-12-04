import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, Loader2, RotateCcw } from "lucide-react";
import { ApiError, getJob, retryJob, runJob, type JobState } from "../lib/api";

const LABEL: Record<string, string> = { detect: "Find buildings", map: "Confirm the map", strategy: "Choose a style", plan: "Plan and review" };
const NEEDS: Record<string, string> = { enemy_town_hall: "the enemy Town Hall", army: "your army" };
const ACTIVE = ["queued", "running", "retrying"];

/** The saved job for this project: survives a refresh or a server restart. Shows each stage, a retry, and what is missing. */
export function JobPanel({ pid, onDone, nonce = 0 }: { pid: string; onDone?: () => void; nonce?: number }) {
  const [state, setState] = useState<JobState | null>(null);
  const [error, setError] = useState("");
  const doneFor = useRef<string | null>(null);
  const alive = useRef(true);

  const refresh = useCallback(async () => {
    try {
      const s = await getJob(pid);
      if (!alive.current) return s;
      setState(s);
      setError("");
      if (s.job?.status === "succeeded" && doneFor.current !== s.job.id) {
        doneFor.current = s.job.id;
        onDone?.();
      }
      return s;
    } catch (e) {
      if (alive.current) setError(e instanceof ApiError && e.status === 0 ? "The server is not reachable. Your work is saved; this page will reconnect on its own." : "Could not read the job state.");
      return null;
    }
  }, [pid, onDone]);

  useEffect(() => {
    alive.current = true;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      const s = await refresh();
      const active = !s || (s.job && ACTIVE.includes(s.job.status));
      if (alive.current && active) timer = setTimeout(tick, 1500);
    };
    tick();
    return () => {
      alive.current = false;
      clearTimeout(timer);
    };
  }, [refresh, nonce]);

  async function act(fn: typeof runJob) {
    try {
      await fn(pid);
      await refresh();
      // restart polling after a manual retry
      let n = 0;
      const poll = async () => {
        const s = await refresh();
        if (alive.current && s?.job && ACTIVE.includes(s.job.status) && n++ < 400) setTimeout(poll, 1500);
      };
      setTimeout(poll, 1500);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not start the job.");
    }
  }

  const job = state?.job;
  const stages = state?.stages ?? [];
  return (
    <section className="panel" data-testid="job-panel" aria-label="Plan progress">
      <div className="panel-head">
        <h2>Progress</h2>
        {job && <span className="badge">{job.status.replace("_", " ")}</span>}
      </div>
      <div className="panel-body detect-body">
        {state && state.needs.length > 0 && (
          <p className="muted" role="status">Waiting for {state.needs.map((n) => NEEDS[n] ?? n).join(" and ")}. Nothing is lost; it starts as soon as you set it.</p>
        )}
        {job && (
          <ol className="job-stages" style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 6 }}>
            {stages.map((s) => {
              const done = job.completed.includes(s);
              const running = !done && job.stage === s && ACTIVE.includes(job.status);
              return (
                <li key={s} data-stage={s} data-done={done} style={{ display: "flex", gap: 8, alignItems: "center" }}>
                  {done ? <Check size={16} /> : running ? <Loader2 size={16} className="spin" /> : <span style={{ width: 16 }} />}
                  <span>{LABEL[s] ?? s}</span>
                </li>
              );
            })}
          </ol>
        )}
        {job?.status === "retrying" && <p className="muted" role="status">The model is busy (attempt {job.attempt}); trying again {job.retry_at ?? "shortly"}. Your saved work is kept.</p>}
        {job?.progress && job.status !== "failed" && <p className="muted small">{job.progress}</p>}
        {job?.status === "failed" && (
          <p className="issue issue-error" role="alert"><AlertTriangle size={16} /> {job.error}{job.recoverable ? " You can retry; completed stages are not repeated." : ""}</p>
        )}
        {error && <p className="issue issue-error" role="alert"><AlertTriangle size={16} /> {error}</p>}
        {job && ["failed", "stale", "waiting_input"].includes(job.status) && state!.needs.length === 0 && (
          <button className="btn" onClick={() => act(retryJob)}><RotateCcw size={16} /> Retry from the last saved step</button>
        )}
        {!job && state && state.needs.length === 0 && <button className="btn btn-primary" onClick={() => act(runJob)}>Start planning</button>}
      </div>
    </section>
  );
}
