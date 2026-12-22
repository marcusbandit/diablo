export type ArtifactKind = "html" | "markdown" | "svg" | "chart" | "table" | "code" | "image" | "video";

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
  /** The file that shows a picture or a video, for GET /v1/files/{id}. */
  file?: string;
  media_type?: string;
  /** A small still of a video. */
  poster?: string;
};

/** `written` is when its newest version came. */
export type ArtifactListed = ArtifactHead & { size: number; snippet: string; written: number };

export type ArtifactVersion = { version: number; note: string; by: string; restored: number | null; created: number; size: number };

/** One artifact as the version `shown`, with every version it had, newest first. */
export type Artifact = ArtifactHead & { shown: number; content: string; versions: ArtifactVersion[] };

/** The artifact a line of his was written beside (docs/api.md, Chat). */
export type ArtifactAbout = { id: string; version?: number; selection?: string; error?: string; line?: number };
