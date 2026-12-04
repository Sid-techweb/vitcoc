import { useCallback, useEffect, useState } from "react";
import { ApiError, getProject, type Kind, type Project } from "./api";

const KEY = (kind: Kind) => `clash-ai:last-project:${kind}`;

export const rememberProject = (kind: Kind, id: string) => localStorage.setItem(KEY(kind), id);
export const forgetProject = (kind: Kind, id?: string) => {
  if (!id || localStorage.getItem(KEY(kind)) === id) localStorage.removeItem(KEY(kind));
};
export const lastProjectId = (kind: Kind) => localStorage.getItem(KEY(kind));

export type ProjectState =
  | { state: "loading" }
  | { state: "ready"; project: Project }
  | { state: "missing" }
  | { state: "error"; message: string };

/** Load a project from the backend by id (from the URL), so a refresh restores the workflow. */
export function useProject(id: string | undefined, kind: Kind) {
  const [s, set] = useState<ProjectState>({ state: "loading" });
  const load = useCallback(() => {
    if (!id) return set({ state: "missing" });
    set({ state: "loading" });
    getProject(id)
      .then((project) => {
        if (project.kind !== kind) return set({ state: "missing" });
        rememberProject(kind, project.id);
        set({ state: "ready", project });
      })
      .catch((e: ApiError) => {
        if (e.status === 404) {
          forgetProject(kind, id);
          set({ state: "missing" });
        } else set({ state: "error", message: e.message });
      });
  }, [id, kind]);
  useEffect(load, [load]);
  return { ...s, reload: load, setProject: (project: Project) => set({ state: "ready", project }) };
}
