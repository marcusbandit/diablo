/** Artifacts he put online: docs/api.md, "Online". */

/** `version` is the one that is online, `newest` the one he has here. `unsure` when the host did not say how it went. */
export type OnlinePage = {
  artifact: string;
  title: string;
  kind: string;
  version: number;
  newest: number;
  deleted: boolean;
  address: string;
  state: "online" | "unsure";
  first: number;
  changed: number;
};

export type Online = {
  on: boolean;
  host: { id: string; name: string; token_page: string };
  /** What every address of his ends in. */
  home: string;
  pages: OnlinePage[];
};

/** What would go online: the card about it, `page` word for word, and the `mark` that puts exactly this there. `online` is the version it replaces, 0 for none. */
export type OnlineLook = {
  artifact: string;
  title: string;
  kind: string;
  version: number;
  online: number;
  address: string;
  question: string;
  fields: { label: string; value: string }[];
  body: string;
  page: string;
  mark: string;
};
