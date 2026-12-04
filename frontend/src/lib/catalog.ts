// The TH7 roster, generated from the pinned game data by scripts/build_th7_catalog.py.
import data from "../data/th7.json";

export interface BuildingInfo {
  id: string;
  name: string;
  group: "defence" | "core" | "army" | "resource" | "trap" | "wall";
  footprint: number[];
  count: number;
  max_level: number;
  sprite: string | null;
}
export interface UnitLevel {
  level: number;
  lab: number; // Laboratory level that researches it (0 = available on unlock)
}
export interface UnitInfo {
  id: string;
  name: string;
  housing: number;
  icon: string;
  levels: UnitLevel[];
  max_level: number;
}
export interface TroopInfo extends UnitInfo {
  dark: boolean;
  barracks_required: number;
  cc_max_level: number;
}
export interface SpellInfo extends UnitInfo {
  factory_required: number;
}
export interface ArmyLimits {
  camps: number;
  camp_capacity_by_level: Record<string, number>;
  barracks_max: number;
  dark_barracks_max: number;
  laboratory_max: number;
  spell_factory_max: number;
  spell_capacity_by_factory: Record<string, number>;
  cc_troop_capacity: number;
  cc_spell_capacity: number;
  cc_lab_cap: number;
  workshop_max?: number;
  siege_capacity?: number;
  cc_siege_capacity?: number;
}
export interface SiegeInfo extends UnitInfo {
  workshop_required: number;
}

export const TH7 = data as {
  town_hall: number;
  army_housing: number;
  buildings: BuildingInfo[];
  army: ArmyLimits;
  troops: TroopInfo[];
  spells: SpellInfo[];
  sieges?: SiegeInfo[];
  heroes: { id: string; name: string; icon: string; max_level: number }[];
};

export type Catalog = Omit<typeof TH7, "buildings">;

export const building = (id: string) => TH7.buildings.find((b) => b.id === id)!;
export const troop = (id: string) => TH7.troops.find((t) => t.id === id)!;
export const spell = (id: string) => TH7.spells.find((t) => t.id === id)!;
/** Highest level a Laboratory of this level can research (TH7 data). */
export const labMax = (u: UnitInfo, lab: number) => Math.max(0, ...u.levels.filter((l) => l.lab <= lab).map((l) => l.level));
export const sprite = (id: string, level: number) => `/game-assets/building/${id}/${level}.png`;

/** What detection will look for (M2), in the order shown to the user. */
export const DETECT_TARGETS = [
  "town-hall",
  "cannon",
  "archer-tower",
  "mortar",
  "air-defense",
  "wizard-tower",
  "air-sweeper",
  "hidden-tesla",
  "clan-castle",
  "wall",
];

export const DISCLAIMER =
  "This material is unofficial and is not endorsed by Supercell. For more information see Supercell's Fan Content Policy: www.supercell.com/fan-content-policy.";
