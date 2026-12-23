import { useSyncExternalStore } from "react";

import { recipeBody, type HookIntent } from "./hooks";
import { engine } from "./useEngine";

/** Package to hook id to the name of the recipe the hub keeps for it. */
export type Added = Record<string, Record<string, string>>;

let added: Added = {};
let writes = 0;
const listeners = new Set<() => void>();

function set(next: Added, write = false) {
  if (write) writes += 1;
  added = next;
  listeners.forEach((l) => l());
}

engine.whenWiped(() => set({}, true));

/** The hooks added to Diablo one by one, as the hub keeps them. */
export const recipes = {
  get: () => added,
  subscribe: (fn: () => void) => {
    listeners.add(fn);
    return () => listeners.delete(fn);
  },
  /** Reads the hub's list again; an offline hub leaves what is known. */
  load: async () => {
    const started = writes;
    const got = await engine.hookRecipes();
    if (!got || started !== writes) return;
    const next: Added = {};
    for (const r of got) (next[r.app] ??= {})[r.hook] = r.name;
    set(next);
  },
  /** Saves one hook so Diablo can fire it; false when the hub refused. */
  add: async (pkg: string, id: string, title: string, hook: HookIntent): Promise<boolean> => {
    const name = await engine.addHookRecipe(recipeBody(pkg, id, title, hook));
    if (!name) return false;
    set({ ...added, [pkg]: { ...added[pkg], [id]: name } }, true);
    return true;
  },
  /** Takes a hook back out; false when the hub could not. */
  remove: async (pkg: string, id: string): Promise<boolean> => {
    const name = added[pkg]?.[id];
    if (!name) return true;
    if (!(await engine.removeHookRecipe(name))) return false;
    const { [id]: _gone, ...rest } = added[pkg];
    set({ ...added, [pkg]: rest }, true);
    return true;
  },
};

export function useRecipes(): Added {
  return useSyncExternalStore(recipes.subscribe, recipes.get, recipes.get);
}
