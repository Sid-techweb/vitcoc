import { describe, expect, it } from "vitest";
import { blankArmy, capacities } from "../routes/ArmyBuilder";
import { labMax, TH7, troop } from "./catalog";

describe("army limits from TH7 data", () => {
  it("defaults to the TH7 maximum buildings", () => {
    const c = capacities(blankArmy());
    expect(c).toEqual({ housing: 200, spells: 6, cc: 20 });
  });
  it("camp and spell factory levels change capacity", () => {
    const a = blankArmy();
    a.buildings.camp_levels = [6, 6, 5, 4];
    a.buildings.spell_factory = 2;
    expect(capacities(a)).toMatchObject({ housing: 185, spells: 4 });
  });
  it("laboratory caps research levels", () => {
    expect(labMax(troop("dragon"), 5)).toBe(2);
    expect(labMax(troop("dragon"), 4)).toBe(1);
    expect(labMax(troop("balloon"), 3)).toBe(2);
  });
  it("only TH7 spells exist, with no Clan Castle spell space", () => {
    expect(TH7.spells.map((s) => s.id).sort()).toEqual(["healing-spell", "lightning-spell", "rage-spell"]);
    expect(TH7.army.cc_spell_capacity).toBe(0);
  });
});
