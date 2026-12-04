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

beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ path, body });
    if (path === "/api/village/sample") return json(SAMPLE);
    if (path === "/api/village/import") return json({ snapshot: { ...SNAPSHOT, sample: body.source === "sample", source: body.source }, unmapped: [], notes: [] });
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
    await type(start, "2026-12-20T18:00");
    await type(end, "2026-12-20T09:00");
    await act(async () => button("Generate schedule").click());
    expect(calls.some((c) => c.path === "/api/village/plan")).toBe(false);
    expect(host.textContent).toContain("The war end must be after the war start.");
  });

  it("plans, then re-reviews the existing schedule against a moved war window", async () => {
    await mount();
    await flush();
    expect(button("Re-review").disabled).toBe(true); // nothing to re-review yet
    await act(async () => button("Generate schedule").click());
    await flush();
    const first = calls.filter((c) => c.path === "/api/village/plan");
    expect(first).toHaveLength(1);
    expect((first[0].body as { previous?: unknown }).previous).toBeUndefined();
    expect((first[0].body as { war: { start: string } }).war.start).toMatch(/Z$/); // timezone-aware instant
    const [start, end] = dateInputs();
    await type(start, "2026-12-05T10:00");
    await type(end, "2026-12-06T10:00");
    expect(host.textContent).toContain("The war window above has changed");
    await act(async () => button("Re-review").click());
    await flush();
    const second = calls.filter((c) => c.path === "/api/village/plan")[1];
    expect((second.body as { previous: unknown }).previous).toEqual(SCHEDULE);
    expect(host.textContent).not.toContain("The war window above has changed");
  });
});
