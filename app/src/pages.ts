/** Pages that carry the one field themselves, so the right half shows the talk without a second one. */
export const ownsField = (path: string) => path === "/practice";

const JAPANESE = "japanese";
const HOME = "home";

export const practiceSection = (sections: { id: string; deleted: boolean }[]) => (sections.some((s) => s.id === JAPANESE && !s.deleted) ? JAPANESE : HOME);
