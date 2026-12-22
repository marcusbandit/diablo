/** What the hub says about its interfaces, models, settings and keys (docs/api.md, Interfaces and models). */
import type { BrainInfo } from "./types";

export type ModelInfo = { id: string; name: string; levels: string[]; default_level: string | null; more: boolean };

export type BrainInterface = {
  id: string;
  name: string;
  kind: "claude" | "api";
  ready: boolean;
  problem: "not_installed" | "signed_out" | "no_key" | "no_address" | null;
  model: string;
  effort: string;
};

/** A kind of work with a model of its own; `model` is null while it runs on whatever answers the chat. */
export type BrainPart = {
  id: string;
  group: "auto" | "work";
  label: string;
  can_follow: boolean;
  model: string | null;
  name: string | null;
  effort: string | null;
  default: { model: string; name: string; effort: string } | null;
};

export type FallbackCase = "failed" | "signed_out";
export type Fallbacks = Record<FallbackCase, { interface: string; model: string; name: string } | null>;
export type BrainChoices = BrainInfo & { interfaces: BrainInterface[]; parts: BrainPart[]; fallbacks: Fallbacks };
export type BrainPatch = { interface?: string; backend?: string; model?: string; effort?: string; auto?: boolean };

export type SettingRow = {
  key: string;
  group: string;
  label: string;
  type: "switch" | "choice" | "number" | "text" | "times";
  value: string | boolean;
  default: string | boolean;
  options: { value: string; label: string; ready: boolean }[];
  low?: number;
  high?: number;
  step?: number;
  unit?: string;
  /** False while the part of the hub it belongs to is off. */
  on: boolean;
};
export type SettingsInfo = { groups: { id: string; label: string }[]; settings: SettingRow[] };

export type KeyRow = {
  id: string;
  name: string;
  group: "models" | "voice" | "usage";
  set: boolean;
  keyless: boolean;
  page: string | null;
  address: string | null;
  can_move: boolean;
  can_remove: boolean;
};
