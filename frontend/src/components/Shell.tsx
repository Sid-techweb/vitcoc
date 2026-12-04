import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import { CheckCircle2, AlertTriangle, Info, X } from "lucide-react";
import { getCapabilities, type Capabilities } from "../lib/api";
import { DISCLAIMER } from "../lib/catalog";
import "./shell.css";

/* ---------------------------------------------------------------- capabilities (what the backend really does) */
const CapsCtx = createContext<{ caps: Capabilities | null; offline: boolean }>({ caps: null, offline: false });
export const useCaps = () => useContext(CapsCtx);

/* ---------------------------------------------------------------- toasts */
type Toast = { id: number; tone: "ok" | "error" | "info"; text: string };
const ToastCtx = createContext<(tone: Toast["tone"], text: string) => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function Providers({ children }: { children: ReactNode }) {
  const [caps, setCaps] = useState<Capabilities | null>(null);
  const [offline, setOffline] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  useEffect(() => {
    getCapabilities()
      .then((c) => (setCaps(c), setOffline(false)))
      .catch(() => setOffline(true));
  }, []);
  const push = useCallback((tone: Toast["tone"], text: string) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, tone, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === "error" ? 7000 : 4000);
  }, []);
  return (
    <CapsCtx.Provider value={{ caps, offline }}>
      <ToastCtx.Provider value={push}>
        {children}
        <div className="toasts" role="status" aria-live="polite">
          {toasts.map((t) => (
            <div key={t.id} className={`toast toast-${t.tone}`}>
              {t.tone === "ok" ? <CheckCircle2 size={18} /> : t.tone === "error" ? <AlertTriangle size={18} /> : <Info size={18} />}
              <span>{t.text}</span>
              <button className="toast-x" aria-label="Dismiss" onClick={() => setToasts((all) => all.filter((x) => x.id !== t.id))}>
                <X size={16} />
              </button>
            </div>
          ))}
        </div>
      </ToastCtx.Provider>
    </CapsCtx.Provider>
  );
}

/* ---------------------------------------------------------------- header and footer */
export function Header({ children }: { children?: ReactNode }) {
  const { caps, offline } = useCaps();
  return (
    <header className="site-header">
      <Link to="/" className="brand" aria-label="Clash AI home">
        <img src="/game-assets/building/town-hall/7.png" alt="" width={36} height={40} />
        <span className="brand-name display">Clash AI</span>
        <span className="brand-th">TH7</span>
      </Link>
      <div className="header-mid">{children}</div>
      <nav className="header-nav" aria-label="Workflows">
        <NavLink to="/attack" className="header-link">
          Attack
        </NavLink>
        <NavLink to="/build" className="header-link">
          Build
        </NavLink>
        <span
          className={`build-status ${offline ? "is-off" : ""}`}
          data-tip={
            offline
              ? "The backend is not responding, so uploads will fail until it is running."
              : caps
                ? `Live now: screenshot upload, building detection, army builder and attack plans. Strategy ranking arrives in ${caps.upcoming.strategy}, base analysis and generation in ${caps.upcoming.layout_generation}.`
                : "Checking the backend"
          }
          data-tip-pos="left"
          tabIndex={0}
        >
          <span className="dot" aria-hidden />
          {offline ? "Server offline" : caps ? `Build ${caps.milestone}` : "Connecting"}
        </span>
      </nav>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="site-footer">
      <p>{DISCLAIMER}</p>
      <p>
        Advisory only. Clash AI never plays or automates the game. Game artwork from the Clash of Clans Wiki via
        clash-of-clans-data.
      </p>
    </footer>
  );
}

/* ---------------------------------------------------------------- honest "not built yet" notice */
export function Upcoming({
  title,
  milestone,
  children,
  art,
}: {
  title: string;
  milestone: string;
  children: ReactNode;
  art?: ReactNode;
}) {
  return (
    <div className="upcoming" role="note">
      {art && <div className="upcoming-art">{art}</div>}
      <div>
        <div className="upcoming-title">
          <h3>{title}</h3>
          <span className="badge badge-gold">Coming in {milestone}</span>
        </div>
        <div className="upcoming-text">{children}</div>
      </div>
    </div>
  );
}
