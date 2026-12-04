import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Providers } from "../components/Shell";
import Village from "./Village";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const SNAPSHOT = {
  sample: true, source: "sample", taken_at: "2026-12-04T03:30:00Z", town_hall: 12,
  resources: { gold: 5_500_000, elixir: 9_000_000, dark_elixir: 120_000 },
};
const SAMPLE = {
  export: { tag: "#X", timestamp: 1, buildings: [] },
  snapshot: SNAPSHOT,
  war: { start: "2026-12-10T12:30:00Z", end: "2026-12-11T12:30:00Z" },
  war_earlier: { start: "2026-12-06T12:30:00Z", end: "2026-12-07T12:30:00Z" },
};
const REVIEW = { status: "approved", issues: [], checks: [] };
const SCHEDULE = { created_at: "2026-12-04T03:30:00Z", jobs: [], remaining: { gold: 1, elixir: 2, dark_elixir: 3 }, assumptions: [] };
const PLAN = { mode: "live", status: "approved", schedule: SCHEDULE, proposal: SCHEDULE, review: REVIEW, revision: null, revision_review: null, hero_availability: [], timings_ms: {} };

let host: HTMLDivElement;
let unmount: () => void;
let calls: { path: string; body: unknown }[];

const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });

async function mount() {
  const root = createRoot(host);
  unmount = () => act(() => root.unmount());
  await act(async () => {
    root.render(createElement(MemoryRouter, { initialEntries: ["/village"] }, createElement(Providers, null, createElement(Village))));
  });
}
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const button = (text: string) => [...host.querySelectorAll("button")].find((b) => b.textContent?.trim().startsWith(text)) as HTMLButtonElement;
const input = (id: string) => host.querySelector<HTMLInputElement>(`#${id}`)!;
async function type(el: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, "value")!.set!.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
const dateInputs = () => host.querySelectorAll<HTMLInputElement>("input[type=datetime-local]");

const autoPlan = () => act(async () => { await new Promise((r) => setTimeout(r, 520)); }); // debounce is 400 ms
const planCalls = () => calls.filter((c) => c.path === "/api/village/plan");

beforeEach(() => {
  localStorage.clear();
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ path, body });
    if (path === "/api/village/sample") return json(SAMPLE);
    if (path === "/api/village/import") return json({ snapshot: { ...SNAPSHOT, sample: body.source === "sample", source: body.source, resources: body.resources }, unmapped: [], notes: [] });
    if (path === "/api/village/plan") return json(PLAN);
    return json({ capabilities: {} }, 404);
  }));
  host = document.createElement("div");
  document.body.appendChild(host);
});
afterEach(() => {
  unmount();
  host.remove();
  vi.unstubAllGlobals();
});

describe("Village Planner screen", () => {
  it("loads the labelled sample village and keeps it labelled", async () => {
    await mount();
    await flush();
    expect(host.querySelector("h1")?.textContent).toBe("Village Planner");
    expect(host.textContent).toContain("Sample data");
    expect(host.textContent).toContain("Labelled sample village");
    expect(host.textContent).toMatch(/Times are in your time zone/);
  });

  it("treats a blank balance as missing: no import request is sent", async () => {
    await mount();
    await flush();
    await type(host.querySelector("textarea")!, JSON.stringify({ buildings: [] }));
    await type(input("vp-bal-input-gold"), "10");
    await type(input("vp-bal-input-dark_elixir"), "5");
    await act(async () => button("Import village").click());
    expect(calls.some((c) => c.path === "/api/village/import")).toBe(false);
    expect(host.textContent).toContain("Elixir is empty");
    expect(host.querySelector('[role="alert"]')).not.toBeNull();
    expect(document.activeElement?.id).toBe("vp-bal-input-elixir");
  });

  it("accepts an explicit zero and imports a typed export as a real village", async () => {
    await mount();
    await flush();
    await type(host.querySelector("textarea")!, JSON.stringify({ buildings: [] }));
    for (const k of ["gold", "elixir", "dark_elixir"]) await type(input(`vp-bal-input-${k}`), "0");
    await act(async () => button("Import village").click());
    await flush();
    const sent = calls.find((c) => c.path === "/api/village/import")!.body as { source: string; resources: unknown };
    expect(sent.source).toBe("export");
    expect(sent.resources).toEqual({ gold: 0, elixir: 0, dark_elixir: 0 });
    expect(host.textContent).toContain("Your village");
  });

  it("sends the sample export as source=sample, and as a real export once edited, even with equal balances", async () => {
    await mount();
    await flush();
    await act(async () => button("Load the sample export").click());
    await act(async () => button("Import village").click());
    await flush();
    expect((calls.at(-1)!.body as { source: string }).source).toBe("sample");
    await act(async () => button("Load the sample export").click());
    await type(host.querySelector("textarea")!, host.querySelector("textarea")!.value + " ");
    await act(async () => button("Import village").click());
    await flush();
    const last = calls.at(-1)!.body as { source: string; resources: { gold: number } };
    expect(last.source).toBe("export");
    expect(last.resources.gold).toBe(5_500_000); // same numbers as the sample, still accepted as a real village
  });

  it("rejects a war end before the start without calling the planner", async () => {
    await mount();
    await flush();
    const [start, end] = dateInputs();
    await autoPlan(); // the valid sample window is planned automatically once
    const before = planCalls().length;
    await type(start, "2026-12-20T18:00");
    await type(end, "2026-12-20T09:00");
    await act(async () => button("Generate schedule").click());
    await autoPlan();
    expect(planCalls().length).toBe(before); // an invalid window never reaches the planner
    expect(host.textContent).toContain("The war end must be after the war start.");
  });

  it("plans automatically, then re-reviews the existing schedule when the war window moves", async () => {
    await mount();
    await flush();
    await autoPlan();
    const first = planCalls();
    expect(first).toHaveLength(1); // no click needed: village and war window are both present
    expect((first[0].body as { previous?: unknown }).previous).toBeUndefined();
    expect((first[0].body as { war: { start: string } }).war.start).toMatch(/Z$/); // timezone-aware instant
    const [start, end] = dateInputs();
    await type(start, "2026-12-05T10:00");
    await type(end, "2026-12-06T10:00");
    await autoPlan();
    const second = planCalls()[1];
    expect((second.body as { previous: unknown }).previous).toEqual(SCHEDULE); // reviewed against the new window
    expect(host.textContent).not.toContain("The war window above has changed");
  });

  it("shows the import form even when the demo village cannot be loaded", async () => {
    vi.stubGlobal("fetch", vi.fn(async (path: string) => (path === "/api/village/sample" ? json({ detail: "boom" }, 500) : json({}, 404))));
    await mount();
    await flush();
    expect(host.textContent).toContain("The demo village could not be loaded");
    expect(host.querySelector("textarea")).not.toBeNull();
    expect(input("vp-bal-input-gold")).not.toBeNull();
    expect(button("Import village")).toBeDefined();
  });

  it("brings back the imported village and war window after a refresh instead of the sample", async () => {
    await mount();
    await flush();
    await type(host.querySelector("textarea")!, JSON.stringify({ buildings: [] }));
    for (const k of ["gold", "elixir", "dark_elixir"]) await type(input(`vp-bal-input-${k}`), "7");
    await act(async () => button("Import village").click());
    await flush();
    const [start, end] = dateInputs();
    await type(start, "2026-12-08T10:00");
    await type(end, "2026-12-09T10:00");
    await autoPlan();
    unmount();
    host.replaceChildren();
    await mount(); // "refresh": a new mount reads what was stored
    await flush();
    expect(host.textContent).toContain("Your village");
    expect(host.textContent).not.toContain("Labelled sample village");
    expect(dateInputs()[0].value).toBe("2026-12-08T10:00");
    expect(input("vp-bal-input-gold").value).toBe("7");
  });

  it("sends the ore balance and the magic items the player holds with the import, and nothing the player left blank", async () => {
    await mount();
    await flush();
    await type(host.querySelector("textarea")!, JSON.stringify({ buildings: [] }));
    for (const k of ["gold", "elixir", "dark_elixir"]) await type(input(`vp-bal-input-${k}`), "1");
    await type(input("vp-ore-shiny"), "1,500");
    await type(input("vp-ore-glowy"), "80");
    await type(input("vp-ore-starry"), "0");
    await type(input("vp-magic-book-of-heroes"), "1");
    await type(input("vp-magic-hammer-of-heroes"), "0");
    await act(async () => button("Import village").click());
    await flush();
    const sent = calls.find((c) => c.path === "/api/village/import")!.body as Record<string, unknown>;
    expect(sent.ore).toEqual({ shiny: 1500, glowy: 80, starry: 0 });
    expect(sent.magic_items).toEqual({ "book-of-heroes": 1 });
  });

  it("refuses a half-typed ore balance without calling the server", async () => {
    await mount();
    await flush();
    await type(host.querySelector("textarea")!, JSON.stringify({ buildings: [] }));
    for (const k of ["gold", "elixir", "dark_elixir"]) await type(input(`vp-bal-input-${k}`), "1");
    await type(input("vp-ore-shiny"), "10");
    await act(async () => button("Import village").click());
    expect(calls.some((c) => c.path === "/api/village/import")).toBe(false);
    expect(host.textContent).toContain("shiny, glowy and starry ore");
  });
});
