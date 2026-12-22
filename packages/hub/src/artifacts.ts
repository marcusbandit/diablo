export type ArtifactKind = "html" | "markdown" | "svg" | "chart" | "table" | "code";

/** An artifact without its content (hub/parts/artifacts/artifacts.py). `kind` stays a string: a newer hub may know more kinds. */
export type ArtifactHead = {
  id: string;
  title: string;
  kind: ArtifactKind | (string & {});
  lang: string;
  /** "Web page", "Document", or a code's language. */
  label: string;
  version: number;
  conv: string;
  persona: string;
  pinned: boolean;
  deleted: boolean;
  created: number;
  updated: number;
};

/** `written` is when its newest version came. */
export type ArtifactListed = ArtifactHead & { size: number; snippet: string; written: number };

export type ArtifactVersion = { version: number; note: string; by: string; restored: number | null; created: number; size: number };

/** One artifact as the version `shown`, with every version it had, newest first. */
export type Artifact = ArtifactHead & { shown: number; content: string; versions: ArtifactVersion[] };

/** The artifact a line of his was written beside (docs/api.md, Chat). */
export type ArtifactAbout = { id: string; version?: number; selection?: string; error?: string; line?: number };
