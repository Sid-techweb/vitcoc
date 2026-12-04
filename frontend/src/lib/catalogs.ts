// Army catalogs for Town Halls 1 to 19, fetched from the backend (built from the pinned game data) and cached.
import { TH7, type Catalog } from "./catalog";

const cache = new Map<number, Catalog>([[7, TH7]]);
const pending = new Map<number, Promise<Catalog>>();

export const cachedCatalog = (th: number): Catalog | null => cache.get(th) ?? null;
export const catalogOr7 = (th: number | undefined): Catalog => cache.get(th ?? 7) ?? TH7;

export function loadCatalog(th: number): Promise<Catalog> {
  const hit = cache.get(th);
  if (hit) return Promise.resolve(hit);
  let p = pending.get(th);
  if (!p) {
    p = fetch(`/api/catalog/${th}`)
      .then((r) => {
        if (!r.ok) throw new Error(`Could not load Town Hall ${th} data.`);
        return r.json() as Promise<Catalog>;
      })
      .then((c) => {
        cache.set(th, c);
        return c;
      })
      .finally(() => pending.delete(th));
    pending.set(th, p);
  }
  return p;
}
