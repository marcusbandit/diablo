export type Theme = "dark" | "light";

const KEY = "diablo.theme";

export function readTheme(): Theme {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "dark" || saved === "light") return saved;
  } catch {
  }
  if (typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: light)").matches) {
    return "light";
  }
  return "dark";
}

export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem(KEY, theme);
  } catch {
  }
}

export function readSidebarCollapsed(): boolean {
  try {
    return localStorage.getItem("diablo.sidebar") === "collapsed";
  } catch {
    return false;
  }
}

export function writeSidebarCollapsed(collapsed: boolean): void {
  try {
    localStorage.setItem("diablo.sidebar", collapsed ? "collapsed" : "expanded");
  } catch {
  }
}

export function readDraft(sectionId: string): string {
  try {
    return localStorage.getItem(`diablo.draft.${sectionId}`) ?? "";
  } catch {
    return "";
  }
}

export function writeDraft(sectionId: string, text: string): void {
  try {
    if (text) localStorage.setItem(`diablo.draft.${sectionId}`, text);
    else localStorage.removeItem(`diablo.draft.${sectionId}`);
  } catch {
  }
}
