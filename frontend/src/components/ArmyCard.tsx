import { Link } from "react-router-dom";
import { Pencil } from "lucide-react";
import type { Army } from "../lib/api";
import { TH7 } from "../lib/catalog";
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
  const rows = [
    ...army.troops.map((s) => ({ ...s, u: TH7.troops.find((t) => t.id === s.id)!, cc: false })),
    ...army.spells.map((s) => ({ ...s, u: TH7.spells.find((t) => t.id === s.id)!, cc: false })),
    ...army.cc_troops.map((s) => ({ ...s, u: TH7.troops.find((t) => t.id === s.id)!, cc: true })),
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
            <img src={r.u.icon} alt={`${r.u.name} level ${r.level}`} />
            <span className="ac-count num">x{r.count}</span>
            <span className="ac-level num">{r.level}</span>
            {r.cc && <span className="ac-cc">CC</span>}
          </li>
        ))}
        {army.king_level !== null && (
          <li data-tip={`${TH7.heroes[0].name}, level ${army.king_level}`}>
            <img src={TH7.heroes[0].icon} alt={`${TH7.heroes[0].name} level ${army.king_level}`} />
            <span className="ac-level num">{army.king_level}</span>
          </li>
        )}
      </ul>
    </div>
  );
}
