import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { JobPanel } from "./JobPanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const STAGES = ["detect", "map", "strategy", "plan"];
const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { "Content-Type": "application/json" } });

let host: HTMLDivElement;
let unmount: () => void;
let calls: string[];
let state: unknown;
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 10)); });
async function mount(onDone?: () => void) {
  const root = createRoot(host);
  unmount = () => act(() => root.unmount());
  await act(async () => root.render(createElement(JobPanel, { pid: "p1", onDone })));
  await flush();
}

beforeEach(() => {
  calls = [];
  host = document.createElement("div");
  document.body.appendChild(host);
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${path}`);
    if (path.endsWith("/job/retry")) {
      state = { job: { id: "j2", status: "succeeded", stage: null, completed: STAGES, attempt: 1 }, needs: [], stages: STAGES };
      return json((state as { job: unknown }).job);
    }
    return json(state);
  }));
});
afterEach(() => { unmount(); host.remove(); vi.unstubAllGlobals(); });

describe("JobPanel", () => {
  it("says what is missing instead of failing when the enemy Town Hall is not set", async () => {
    state = { job: null, needs: ["enemy_town_hall", "army"], stages: STAGES };
    await mount();
    expect(host.textContent).toContain("the enemy Town Hall and your army");
    expect(host.textContent).not.toContain("Start planning");
  });

  it("shows finished stages from a job that survived a restart, and calls onDone once", async () => {
    state = { job: { id: "j1", status: "succeeded", stage: null, completed: STAGES, attempt: 1 }, needs: [], stages: STAGES };
    const done = vi.fn();
    await mount(done);
    expect([...host.querySelectorAll("li[data-done='true']")]).toHaveLength(4);
    expect(done).toHaveBeenCalledTimes(1);
  });

  it("shows a recoverable error with a Retry that resumes the saved job", async () => {
    state = { job: { id: "j1", status: "failed", stage: "plan", completed: ["detect", "map", "strategy"], attempt: 3, error: "The model is rate limited.", recoverable: true }, needs: [], stages: STAGES };
    await mount();
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("rate limited");
    expect(host.querySelectorAll("li[data-done='true']")).toHaveLength(3);
    const retry = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("Retry"))!;
    await act(async () => retry.click());
    await flush();
    expect(calls).toContain("POST /api/projects/p1/job/retry");
    expect(host.textContent).toContain("succeeded");
  });

  it("keeps the page usable and says so when the server is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("down"); }));
    state = null;
    await mount();
    expect(host.querySelector('[role="alert"]')?.textContent).toMatch(/not reachable|saved/);
  });
});
