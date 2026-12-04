import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { Providers } from "./components/Shell";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let host: HTMLDivElement;
let unmount: () => void;

async function mount(path: string) {
  const root = createRoot(host);
  unmount = () => act(() => root.unmount());
  await act(async () => {
    root.render(createElement(MemoryRouter, { initialEntries: [path] }, createElement(Providers, null, createElement(App))));
  });
}

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("offline"))));
  host = document.createElement("div");
  document.body.appendChild(host);
});
afterEach(() => {
  unmount();
  host.remove();
  vi.unstubAllGlobals();
});

describe("page-level accessibility", () => {
  it("renders a skip link that targets the main landmark", async () => {
    await mount("/");
    const skip = host.querySelector<HTMLAnchorElement>("a.skip-link");
    expect(skip?.getAttribute("href")).toBe("#main");
    expect(host.querySelector("main#main")).not.toBeNull();
  });

  it("offers the Village Planner from Home and the header, and routes /village", async () => {
    await mount("/");
    const links = [...host.querySelectorAll<HTMLAnchorElement>('a[href="/village"]')];
    expect(links.length).toBeGreaterThanOrEqual(2);
    expect(host.querySelector('[data-testid="choose-village"]')?.textContent).toContain("Village Planner");
  });

  it("sets a descriptive document title per route", async () => {
    await mount("/attack");
    expect(document.title).toMatch(/^Attack \|/);
  });

  it("every page has exactly one level-one heading", async () => {
    await mount("/nope");
    expect(host.querySelectorAll("h1")).toHaveLength(1);
  });
});
