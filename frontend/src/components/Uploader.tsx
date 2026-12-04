import { useEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, ImageUp, RefreshCw, Trash2, Upload, X } from "lucide-react";
import { ApiError, deleteProject, sendScreenshot, type Kind, type Project } from "../lib/api";
import { checkFile, DEFAULT_LIMITS, formatBytes, readDimensions } from "../lib/validate";
import { forgetProject, rememberProject } from "../lib/project";
import { useCaps, useToast } from "./Shell";
import "./uploader.css";

type Phase = { s: "idle" } | { s: "checking" } | { s: "uploading"; pct: number; name: string } | { s: "error"; msg: string };

const ACCEPT = ".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp";

/** Drop zone + picker. With `project`, it replaces that project's screenshot; without, it creates a project. */
export function useScreenshotUpload(kind: Kind, project?: Project, onDone?: (p: Project) => void) {
  const { caps } = useCaps();
  const limits = caps?.limits ?? DEFAULT_LIMITS;
  const toast = useToast();
  const nav = useNavigate();
  const [phase, setPhase] = useState<Phase>({ s: "idle" });
  const abort = useRef<AbortController | null>(null);

  async function accept(file: File | undefined) {
    if (!file) return;
    const bad = checkFile(file, limits);
    if (bad) return setPhase({ s: "error", msg: bad });
    setPhase({ s: "checking" });
    try {
      await readDimensions(file); // any size is fine: the server resizes to the required size
    } catch (e) {
      return setPhase({ s: "error", msg: (e as Error).message });
    }
    abort.current = new AbortController();
    setPhase({ s: "uploading", pct: 0, name: file.name });
    try {
      const p = await sendScreenshot(file, {
        kind,
        projectId: project?.id,
        signal: abort.current.signal,
        onProgress: (f) => setPhase({ s: "uploading", pct: Math.round(f * 100), name: file.name }),
      });
      rememberProject(kind, p.id);
      setPhase({ s: "idle" });
      toast("ok", project ? "Screenshot replaced." : "Screenshot uploaded and saved.");
      if (onDone) onDone(p);
      else nav(`/${kind}/${p.id}`, { replace: false });
    } catch (e) {
      const err = e as ApiError;
      setPhase(err.status === -1 ? { s: "idle" } : { s: "error", msg: err.message });
    }
  }
  return { phase, setPhase, accept, cancel: () => abort.current?.abort(), limits };
}

function useDrop(onFile: (f: File | undefined) => void, disabled: boolean) {
  const [over, setOver] = useState(false);
  const depth = useRef(0);
  return {
    over,
    handlers: {
      onDragEnter: (e: DragEvent) => {
        e.preventDefault();
        if (disabled) return;
        depth.current++;
        setOver(true);
      },
      onDragOver: (e: DragEvent) => e.preventDefault(),
      onDragLeave: () => {
        depth.current = Math.max(0, depth.current - 1);
        if (!depth.current) setOver(false);
      },
      onDrop: (e: DragEvent) => {
        e.preventDefault();
        depth.current = 0;
        setOver(false);
        if (!disabled) onFile(e.dataTransfer.files[0]);
      },
    },
  };
}

export function DropZone({ kind, tips }: { kind: Kind; tips: ReactNode }) {
  const { phase, setPhase, accept, cancel, limits } = useScreenshotUpload(kind);
  const input = useRef<HTMLInputElement>(null);
  const busy = phase.s === "checking" || phase.s === "uploading";
  const { over, handlers } = useDrop(accept, busy);
  return (
    <div className="upload-grid">
      <div
        className={`dropzone ${over ? "is-over" : ""} ${phase.s === "error" ? "is-error" : ""}`}
        {...handlers}
        data-testid="dropzone"
      >
        <input
          ref={input}
          type="file"
          accept={ACCEPT}
          className="sr-only"
          id={`file-${kind}`}
          aria-label={`Choose a ${kind} screenshot`}
          data-testid="file-input"
          onChange={(e) => {
            accept(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        {phase.s === "uploading" ? (
          <div className="dz-busy" aria-live="polite">
            <div className="dz-progress" role="progressbar" aria-valuenow={phase.pct} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress">
              <span style={{ width: `${phase.pct}%` }} />
            </div>
            <p>
              Uploading <strong>{phase.name}</strong> <span className="num">{phase.pct}%</span>
            </p>
            <button className="btn btn-ghost" onClick={cancel}>
              <X size={18} /> Cancel
            </button>
          </div>
        ) : phase.s === "checking" ? (
          <div className="dz-busy" aria-live="polite">
            <div className="spinner" />
            <p>Checking the image</p>
          </div>
        ) : (
          <>
            <div className="dz-art" aria-hidden>
              <ImageUp size={40} strokeWidth={1.6} />
            </div>
            <h2 className="dz-title">{over ? "Drop to upload" : "Drop your screenshot here"}</h2>
            <p className="muted">
              PNG, JPEG or WebP, up to {formatBytes(limits.max_bytes)}. Keep the whole base in view and crop extra-wide or tall borders.
            </p>
            <button className="btn btn-primary btn-lg" aria-controls={`file-${kind}`} onClick={() => input.current?.click()}>
              <Upload size={20} /> Choose screenshot
            </button>
            {phase.s === "error" && (
              <div className="dz-error" role="alert">
                <AlertTriangle size={18} />
                <span>{phase.msg}</span>
                <button className="toast-x" aria-label="Dismiss error" onClick={() => setPhase({ s: "idle" })}>
                  <X size={16} />
                </button>
              </div>
            )}
          </>
        )}
      </div>
      <aside className="upload-tips panel">{tips}</aside>
    </div>
  );
}

/** Stored screenshot with Replace and Remove. The image comes from the backend, so it survives a refresh. */
export function StoredScreenshot({
  kind,
  project,
  onReplaced,
  children,
}: {
  kind: Kind;
  project: Project;
  onReplaced: (p: Project) => void;
  children?: ReactNode;
}) {
  const nav = useNavigate();
  const toast = useToast();
  const { phase, setPhase, accept } = useScreenshotUpload(kind, project, onReplaced);
  const busy = phase.s === "checking" || phase.s === "uploading";
  const { over, handlers } = useDrop(accept, busy);
  const input = useRef<HTMLInputElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [removing, setRemoving] = useState(false);
  const [imgFailed, setImgFailed] = useState(false);
  const shot = project.screenshot!;
  useEffect(() => setImgFailed(false), [shot.url]);

  async function remove() {
    setRemoving(true);
    try {
      await deleteProject(project.id);
      forgetProject(kind, project.id);
      dialog.current?.close();
      toast("ok", "Upload removed. The screenshot was deleted from the server.");
      nav(`/${kind}`);
    } catch (e) {
      toast("error", (e as Error).message);
      setRemoving(false);
    }
  }

  return (
    <div className="stored">
      <figure className={`stored-figure ${over ? "is-over" : ""}`} {...handlers}>
        {imgFailed ? (
          <div className="stored-broken" role="alert">
            <AlertTriangle size={22} /> The stored image could not be loaded.
            <button className="btn" onClick={() => setImgFailed(false)}>
              <RefreshCw size={16} /> Retry
            </button>
          </div>
        ) : (
          <img src={shot.url} alt={`Uploaded screenshot ${shot.filename}`} onError={() => setImgFailed(true)} data-testid="stored-image" />
        )}
        {busy && (
          <div className="stored-overlay" aria-live="polite">
            <div className="spinner" />
            <span>{phase.s === "uploading" ? `Replacing ${phase.pct}%` : "Checking the image"}</span>
          </div>
        )}
        {over && <div className="stored-overlay">Drop to replace</div>}
      </figure>
      <div className="stored-bar">
        <div className="stored-meta">
          <strong title={shot.filename}>{shot.filename}</strong>
          <span className="muted num">
            {shot.width} x {shot.height} px, {formatBytes(shot.bytes)}
          </span>
        </div>
        <div className="stored-actions">
          <input
            ref={input}
            type="file"
            accept={ACCEPT}
            className="sr-only"
            id={`replace-file-${project.id}`}
            aria-label="Choose a replacement screenshot"
            data-testid="replace-input"
            onChange={(e) => {
              accept(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
          <button className="btn" aria-controls={`replace-file-${project.id}`} onClick={() => input.current?.click()} disabled={busy}>
            <RefreshCw size={18} /> Replace
          </button>
          <button className="btn btn-ghost" onClick={() => dialog.current?.showModal()} disabled={busy}>
            <Trash2 size={18} /> Remove
          </button>
          {children}
        </div>
      </div>
      {phase.s === "error" && (
        <div className="dz-error" role="alert">
          <AlertTriangle size={18} />
          <span>{phase.msg} The previous screenshot is unchanged.</span>
          <button className="toast-x" aria-label="Dismiss error" onClick={() => setPhase({ s: "idle" })}>
            <X size={16} />
          </button>
        </div>
      )}
      <dialog ref={dialog} className="confirm" aria-labelledby="rm-title">
        <h3 id="rm-title">Remove this screenshot?</h3>
        <p className="muted">
          {shot.filename} will be deleted from the server, along with this {kind === "attack" ? "attack" : "base"}{" "}
          workflow. This cannot be undone.
        </p>
        <div className="confirm-actions">
          <button className="btn" onClick={() => dialog.current?.close()} autoFocus>
            Keep it
          </button>
          <button className="btn btn-danger" onClick={remove} disabled={removing}>
            {removing ? <div className="spinner" /> : <Trash2 size={18} />} Remove screenshot
          </button>
        </div>
      </dialog>
    </div>
  );
}
