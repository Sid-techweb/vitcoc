// The three TH7 attack styles Clash AI will evaluate in M3. Descriptions only: nothing here is a score.
// In M3 the engine ranks these using the base analysis AND the player's own saved army; it never adds
// a troop or spell the player did not select.
import type { Army } from "./api";

export interface StrategyInfo {
  id: string;
  name: string;
  core: string[]; // troops the style depends on
  support: string[];
  spells: string[];
  idea: string;
  weakTo: string;
}

export const STRATEGIES: StrategyInfo[] = [
  {
    id: "mass-dragons",
    name: "Mass Dragons",
    core: ["dragon"],
    support: ["balloon"],
    spells: ["lightning-spell", "rage-spell"],
    idea: "Dragons fly over every wall. Lightning takes out one Air Defense so the swarm can sweep the rest.",
    weakTo: "Centralised Air Defenses and Air Sweepers covering the core.",
  },
  {
    id: "hog-riders",
    name: "Hog Riders",
    core: ["hog-rider"],
    support: ["wizard", "wall-breaker"],
    spells: ["healing-spell", "rage-spell"],
    idea: "Hog Riders jump walls and go straight for defences. Healing Spells carry them through clusters.",
    weakTo: "Giant Bombs paired together and splash defences grouped in the middle.",
  },
  {
    id: "giant-wizard",
    name: "Giant-Wizard",
    core: ["giant", "wizard"],
    support: ["wall-breaker", "archer"],
    spells: ["rage-spell", "healing-spell"],
    idea: "Giants soak defence fire while Wall Breakers open compartments and Wizards clear behind them.",
    weakTo: "Deep compartments with Mortars and Wizard Towers covering the Giants.",
  },
];

/** Which of a style's core troops and spells are in the player's army. Plain set logic, not a rating. */
export function coverage(s: StrategyInfo, army: Army | null) {
  const have = new Set([...(army?.troops ?? []), ...(army?.spells ?? [])].map((x) => x.id));
  return {
    coreMissing: s.core.filter((id) => !have.has(id)),
    supportHave: s.support.filter((id) => have.has(id)),
    spellsHave: s.spells.filter((id) => have.has(id)),
  };
}
