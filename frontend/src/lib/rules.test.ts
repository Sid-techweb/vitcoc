import { describe, expect, it } from "vitest";
import here from "../data/rules.json?raw";
import back from "../../../backend/rules/rules.json?raw";
import { MAX_TH, MIN_TH, TOWN_HALLS, VERIFIED_TH, isProvisional, isUnlocked, lockedNote, thLabel, validTh } from "./rules";
import { unavailableHeroes } from "./village";

describe("shared Town Hall rules", () => {
  it("is byte-identical to the backend rules file", () => {
    expect(here).toBe(back);
  });
  it("covers Town Halls 1 to 19 and labels the provisional one", () => {
    expect([MIN_TH, MAX_TH]).toEqual([1, 19]);
    expect(TOWN_HALLS).toHaveLength(19);
    expect(VERIFIED_TH).toBe(18);
    expect(isProvisional(19)).toBe(true);
    expect(isProvisional(18)).toBe(false);
    expect(thLabel(19)).toContain("provisional");
    expect(validTh(0)).toBe(false);
    expect(validTh(20)).toBe(false);
    expect(validTh(19)).toBe(true);
  });
  it("explains what unlocks a locked feature", () => {
    expect(isUnlocked("heroes", 6)).toBe(false);
    expect(lockedNote("heroes", 6)).toMatch(/unlocks at Town Hall 7/);
    expect(lockedNote("heroes", 7)).toBeNull();
    expect(lockedNote("spell_factory", 4)).toMatch(/Town Hall 5/);
    expect(lockedNote("siege_workshop", 11)).toMatch(/Town Hall 12/);
  });
  it("maps Village hero availability to Attack hero ids", () => {
    expect(unavailableHeroes([
      { item: "Archer Queen", available_for_war: false, reason: "upgrading" },
      { item: "Barbarian King", available_for_war: true, reason: "" },
    ])).toEqual({ "archer-queen": "upgrading" });
  });
});
