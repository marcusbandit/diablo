/** Pictures and videos he makes: docs/api.md, "Pictures". */

/** `price` is in dollars, for one picture or for one second of video. `ready` when its provider has a key. */
export type PictureModel = { id: string; name: string; provider: string; price: number; ready: boolean };

/** `cost` is null while nobody knows it; `expected` is then what counts. */
export type PictureJob = {
  id: string;
  kind: "image" | "video";
  state: "running" | "done" | "failed" | "lost";
  model: string;
  title: string;
  expected: number;
  cost: number | null;
  problem: string;
  artifact: string;
  version: number;
  created: number;
};

export type Pictures = {
  on: boolean;
  /** Whether a provider that makes pictures has a key. */
  ready: boolean;
  keys: { id: string; name: string; set: boolean; page: string }[];
  models: PictureModel[];
  video_models: PictureModel[];
  model: string;
  video_model: string;
  /** How long a video is when he does not say. */
  seconds: number;
  day_cap: number;
  spent: number;
  checked: string;
  recent: PictureJob[];
};

export type PicturesChange = { on?: boolean; model?: string; video_model?: string; day_cap?: number };
