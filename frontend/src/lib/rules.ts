// The Town Hall 1 to 19 rules, shared with the backend: data/rules.json is a byte copy of backend/rules/rules.json
// (a test fails if they differ). Everything the screens show about limits and unlocks comes from here.
import data from "../data/rules.json";

interface Feature { name: string; unlock_th: number }
interface RulesFile {
  rules_version: string;
  min_th: number;
  max_th: number;
  verified_th: number;
  features: Record<string, Feature>;
  town_halls: Record<string, { status: string; town_hall: number }>;
}
const R = data as unknown as RulesFile;

export const MIN_TH = R.min_th;
export const MAX_TH = R.max_th;
export const VERIFIED_TH = R.verified_th;
export const RULES_VERSION = R.rules_version;
export const TOWN_HALLS: number[] = Array.from({ length: MAX_TH - MIN_TH + 1 }, (_, i) => MIN_TH + i);

export const validTh = (v: unknown): v is number => Number.isInteger(v) && (v as number) >= MIN_TH && (v as number) <= MAX_TH;
/** TH19 (and anything above the pinned data) comes from secondary sources only and is labelled that way. */
export const isProvisional = (th: number | null | undefined) => !!th && th > VERIFIED_TH;
export const thLabel = (th: number) => `Town Hall ${th}${isProvisional(th) ? " (provisional data)" : ""}`;

export type FeatureId = keyof typeof R.features | string;
export const unlockTh = (feature: FeatureId): number | null => R.features[feature]?.unlock_th ?? null;
export const isUnlocked = (feature: FeatureId, th: number | null | undefined) => {
  const u = unlockTh(feature);
  return u === null || !th || th >= u;
};
/** "Spell Factory unlocks at Town Hall 5" for a locked feature, or null when it is available. */
export function lockedNote(feature: FeatureId, th: number | null | undefined): string | null {
  if (isUnlocked(feature, th)) return null;
  return `${R.features[feature].name} unlocks at Town Hall ${R.features[feature].unlock_th}. Your Town Hall is ${th}.`;
}
