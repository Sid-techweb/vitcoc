import { Link } from "react-router-dom";
import { Pencil } from "lucide-react";
import type { Army } from "../lib/api";
import { catalogOr7 } from "../lib/catalogs";
import { Icon } from "./Icon";
import "./armycard.css";

/** Read-only view of the army locked onto an attack. Used by Strategy and Attack plan. */
export function ArmyCard({ army, editTo }: { army: Army | null; editTo: string }) {
  if (!army)
    return (
      <div className="armycard is-empty" data-testid="army-card">
        <img src="/game-assets/building/army-camp/6.png" alt="" width={72} />
        <div>
          <strong>No army set for this attack</strong>
          <p className="muted small">Recommendations only use troops and spells you actually have.</p>
        </div>
        <Link className="btn btn-primary" to={editTo}>
          Set your army
        </Link>
      </div>
    );
  const cat = catalogOr7(army.town_hall);
  const look = <T extends { id: string }>(list: (T & { name: string; icon: string })[], id: string) =>
    list.find((t) => t.id === id) ?? { name: id, icon: "" };
  const rows = [
    ...army.troops.map((s) => ({ ...s, u: look(cat.troops, s.id), cc: false })),
    ...army.spells.map((s) => ({ ...s, u: look(cat.spells, s.id), cc: false })),
    ...army.cc_troops.map((s) => ({ ...s, u: look(cat.troops, s.id), cc: true })),
  ];
  return (
    <div className="armycard" data-testid="army-card">
      <div className="armycard-head">
        <strong>{army.name}</strong>
        <Link className="btn btn-ghost btn-sm" to={editTo}>
          <Pencil size={14} /> Edit
        </Link>
      </div>
      <ul className="armycard-units">
        {rows.map((r) => (
          <li key={(r.cc ? "cc-" : "") + r.id} data-tip={`${r.u.name}, level ${r.level}${r.cc ? ", Clan Castle" : ""}`}>
            <Icon src={r.u.icon} name={r.u.name} alt={`${r.u.name} level ${r.level}`} />
            <span className="ac-count num">x{r.count}</span>
            <span className="ac-level num">{r.level}</span>
            {r.cc && <span className="ac-cc">CC</span>}
          </li>
        ))}
        {Object.entries(army.heroes ?? {}).map(([hid, lv]) => {
          const h = look(cat.heroes, hid);
          return (
            <li key={hid} data-tip={`${h.name}, level ${lv}`}>
              <Icon src={h.icon} name={h.name} alt={`${h.name} level ${lv}`} />
              <span className="ac-level num">{lv}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
