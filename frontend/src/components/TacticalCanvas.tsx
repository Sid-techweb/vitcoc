import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Expand, Maximize, Minimize, Minus, Plus, Scan } from "lucide-react";
import "./canvas.css";

interface View {
  s: number; // scale (screen px per image px)
  x: number; // translate, screen px
  y: number;
  fitted: boolean;
}

/**
 * The original screenshot with an SVG overlay drawn in image pixel coordinates (viewBox = image size),
 * so overlays stay aligned at every zoom level. Pan by dragging or arrow keys; zoom with the wheel,
 * the +/- keys or the toolbar; 0 fits, 1 shows actual pixels; F toggles fullscreen.
 */
export function TacticalCanvas({
  src,
  width,
  height,
  alt,
  overlay,
  toolbar,
  status,
  className = "",
  onPlace,
}: {
  src: string;
  width: number;
  height: number;
  alt: string;
  overlay?: ReactNode;
  toolbar?: ReactNode;
  status?: ReactNode;
  className?: string;
  /** When set, a click (not a drag) reports the point on the screenshot as fractions of its width and height. */
  onPlace?: (x: number, y: number) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const shell = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ s: 1, x: 0, y: 0, fitted: true });
  const [failed, setFailed] = useState(false);
  const [full, setFull] = useState(false);
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);
  const downAt = useRef<{ x: number; y: number } | null>(null);

  const fitView = useCallback((): View => {
    const el = box.current;
    if (!el) return { s: 1, x: 0, y: 0, fitted: true };
    const { clientWidth: cw, clientHeight: ch } = el;
    const s = Math.min(cw / width, ch / height) * 0.97;
    return { s, x: (cw - width * s) / 2, y: (ch - height * s) / 2, fitted: true };
  }, [width, height]);

  useLayoutEffect(() => setView(fitView()), [fitView, src]);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setView((v) => (v.fitted ? fitView() : v)));
    ro.observe(el);
    return () => ro.disconnect();
  }, [fitView]);
  useEffect(() => {
    const on = () => setFull(document.fullscreenElement === shell.current);
    document.addEventListener("fullscreenchange", on);
    return () => document.removeEventListener("fullscreenchange", on);
  }, []);

  const minS = () => fitView().s * 0.5;
  const zoomAt = useCallback(
    (factor: number, cx?: number, cy?: number) =>
      setView((v) => {
        const el = box.current!;
        const px = cx ?? el.clientWidth / 2;
        const py = cy ?? el.clientHeight / 2;
        const s = Math.min(4, Math.max(minS(), v.s * factor));
        const k = s / v.s;
        return { s, x: px - (px - v.x) * k, y: py - (py - v.y) * k, fitted: false };
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [fitView],
  );

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  const actual = () =>
    setView(() => {
      const el = box.current!;
      return { s: 1, x: (el.clientWidth - width) / 2, y: (el.clientHeight - height) / 2, fitted: false };
    });
  const toggleFull = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else shell.current?.requestFullscreen?.();
  };

  function onKey(e: React.KeyboardEvent) {
    const step = 60;
    const map: Record<string, () => void> = {
      "+": () => zoomAt(1.25),
      "=": () => zoomAt(1.25),
      "-": () => zoomAt(0.8),
      "0": () => setView(fitView()),
      "1": actual,
      f: toggleFull,
      ArrowLeft: () => setView((v) => ({ ...v, x: v.x + step, fitted: false })),
      ArrowRight: () => setView((v) => ({ ...v, x: v.x - step, fitted: false })),
      ArrowUp: () => setView((v) => ({ ...v, y: v.y + step, fitted: false })),
      ArrowDown: () => setView((v) => ({ ...v, y: v.y - step, fitted: false })),
    };
    const fn = map[e.key];
    if (fn) {
      e.preventDefault();
      fn();
    }
  }

  return (
    <div ref={shell} className={`tcanvas ${full ? "is-full" : ""} ${className}`}>
      <div
        ref={box}
        className="tcanvas-view"
        tabIndex={0}
        role="application"
        aria-roledescription="zoomable base view"
        aria-label={`${alt}. Drag or use arrow keys to pan, plus and minus to zoom, 0 to fit.`}
        onKeyDown={onKey}
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          (e.target as Element).setPointerCapture?.(e.pointerId);
          drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y };
          downAt.current = { x: e.clientX, y: e.clientY };
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (d) setView((v) => ({ ...v, x: d.vx + e.clientX - d.x, y: d.vy + e.clientY - d.y, fitted: false }));
        }}
        onPointerUp={(e) => {
          drag.current = null;
          const d = downAt.current;
          downAt.current = null;
          if (onPlace && d && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 4) {
            const r = box.current!.getBoundingClientRect();
            const nx = (e.clientX - r.left - view.x) / view.s / width;
            const ny = (e.clientY - r.top - view.y) / view.s / height;
            if (nx >= 0 && nx <= 1 && ny >= 0 && ny <= 1) onPlace(nx, ny);
          }
        }}
        onPointerCancel={() => (drag.current = null)}
        onDoubleClick={(e) => {
          const r = box.current!.getBoundingClientRect();
          zoomAt(1.6, e.clientX - r.left, e.clientY - r.top);
        }}
        data-testid="tactical-canvas"
      >
        {failed ? (
          <div className="tcanvas-failed" role="alert">
            The screenshot could not be loaded from the server.
          </div>
        ) : (
          <div
            className="tcanvas-stage"
            style={{ width, height, transform: `translate(${view.x}px, ${view.y}px) scale(${view.s})` }}
          >
            <img src={src} alt={alt} width={width} height={height} draggable={false} onError={() => setFailed(true)} />
            <svg className="tcanvas-overlay" viewBox={`0 0 ${width} ${height}`} width={width} height={height} aria-hidden>
              {overlay}
            </svg>
          </div>
        )}
        {status && <div className="tcanvas-status">{status}</div>}
      </div>
      <div className="tcanvas-toolbar" role="toolbar" aria-label="Canvas controls">
        <div className="tool-group">
          <button className="btn btn-icon" onClick={() => zoomAt(0.8)} aria-label="Zoom out" data-tip="Zoom out (-)">
            <Minus size={18} />
          </button>
          <span className="zoom-readout num" aria-live="polite" data-testid="zoom-readout">
            {Math.round(view.s * 100)}%
          </span>
          <button className="btn btn-icon" onClick={() => zoomAt(1.25)} aria-label="Zoom in" data-tip="Zoom in (+)">
            <Plus size={18} />
          </button>
          <button className="btn btn-icon" onClick={() => setView(fitView())} aria-label="Fit to view" data-tip="Fit to view (0)">
            <Scan size={18} />
          </button>
          <button className="btn btn-icon" onClick={actual} aria-label="Actual pixels" data-tip="Actual pixels (1)">
            <Expand size={18} />
          </button>
          <button
            className="btn btn-icon"
            onClick={toggleFull}
            aria-label={full ? "Exit fullscreen" : "Fullscreen"}
            data-tip={full ? "Exit fullscreen (F)" : "Fullscreen (F)"}
          >
            {full ? <Minimize size={18} /> : <Maximize size={18} />}
          </button>
        </div>
        {toolbar && <div className="tool-group tool-group-end">{toolbar}</div>}
      </div>
    </div>
  );
}
