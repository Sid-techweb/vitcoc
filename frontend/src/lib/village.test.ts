import { describe, expect, it } from "vitest";
import { describeError, fromLocalInput, parseBalance, parseBalances, toLocalInput, warWindowError, when } from "./village";

describe("parseBalance", () => {
  it("treats a blank field as missing", () => {
    for (const blank of ["", "   "]) expect(parseBalance("Gold", blank).ok).toBe(false);
  });
  it("accepts an explicitly entered zero", () => {
    expect(parseBalance("Gold", "0")).toEqual({ ok: true, value: 0 });
    expect(parseBalance("Gold", " 000 ")).toEqual({ ok: true, value: 0 });
  });
  it("accepts grouped numbers and rejects negatives, decimals and text", () => {
    expect(parseBalance("Gold", "5,500,000")).toEqual({ ok: true, value: 5_500_000 });
    for (const bad of ["-1", "1.5", "abc", "1e6"]) expect(parseBalance("Gold", bad).ok).toBe(false);
  });
  it("reports which balance is wrong", () => {
    const r = parseBalances({ gold: "10", elixir: "", dark_elixir: "0" });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.errors).toMatchObject({ gold: null, dark_elixir: null, elixir: expect.stringMatching(/Elixir is empty/) });
  });
  it("a village with all zero balances is valid", () => {
    expect(parseBalances({ gold: "0", elixir: "0", dark_elixir: "0" })).toEqual({ ok: true, value: { gold: 0, elixir: 0, dark_elixir: 0 } });
  });
});

describe("warWindowError", () => {
  it("requires both ends", () => {
    expect(warWindowError("", "2026-12-12T10:00")).toMatch(/both/);
  });
  it("rejects an end before or equal to the start", () => {
    expect(warWindowError("2026-12-12T10:00", "2026-12-12T09:00")).toMatch(/after the war start/);
    expect(warWindowError("2026-12-12T10:00", "2026-12-12T10:00")).toMatch(/after the war start/);
  });
  it("accepts a later end", () => {
    expect(warWindowError("2026-12-12T10:00", "2026-12-13T10:00")).toBeNull();
  });
  it("rejects invalid dates", () => {
    expect(warWindowError("nope", "2026-12-13T10:00")).toMatch(/valid/);
  });
});

describe("time zone handling", () => {
  it("sends timezone-aware instants and round-trips them to the local input", () => {
    const local = "2026-12-12T15:30";
    const iso = fromLocalInput(local);
    expect(iso).toMatch(/Z$/);
    expect(toLocalInput(iso)).toBe(local);
  });
});

describe("when", () => {
  it("formats an instant with its zone and does not throw", () => {
    expect(when("2026-12-12T10:00:00Z")).toMatch(/2026/);
    expect(when("2026-12-12T10:00:00Z")).toMatch(/[A-Z]{2,5}|GMT|UTC/);
    expect(when(null)).toBe("waiting for funds");
  });
});

describe("describeError", () => {
  it("reads string, validation-list and structured details", () => {
    expect(describeError({ detail: "cnt is bad" }, 422)).toBe("cnt is bad");
    expect(describeError({ detail: [{ loc: ["body", "resources", "gold"], msg: "Field required" }] }, 422)).toBe("resources.gold: Field required");
    expect(describeError({ detail: { message: "Too many" } }, 429)).toBe("Too many");
    expect(describeError({}, 500)).toMatch(/HTTP 500/);
  });
});
