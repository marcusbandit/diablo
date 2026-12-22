import type { UploadedFile } from "@diablo/hub";
import { fill, WORDS } from "../../lib/words";

const W = WORDS.attachments;

/** What the hub takes (hub/files.py). */
export const FILE_BYTES = 20 * 1024 * 1024;
export const PER_MESSAGE = 8;

export type Attached = {
  key: string;
  name: string;
  file: File;
  state: "uploading" | "failed" | "ready";
  /** What the hub called it, once it has it. */
  sent?: UploadedFile;
  error?: string;
};

/** Which of the picked files fit in a message that holds `have` already, and what to say about the rest. */
export function fitting<F extends Pick<File, "name" | "size">>(picked: F[], have: number): { files: F[]; problems: string[] } {
  const files: F[] = [];
  const problems: string[] = [];
  let full = false;
  for (const f of picked) {
    if (!f.size) problems.push(fill(W.empty, { name: f.name }));
    else if (f.size > FILE_BYTES) problems.push(fill(W.too_big, { name: f.name }));
    else if (have + files.length >= PER_MESSAGE) full = true;
    else files.push(f);
  }
  if (full) problems.push(W.too_many);
  return { files, problems };
}

/** The files a paste brings. Copied text or cells often carry a picture of themselves; the words win. */
export function pasted(data: Pick<DataTransfer, "files" | "getData">): File[] {
  const files = Array.from(data.files);
  return files.length && !data.getData("text/plain").trim() ? files : [];
}

const isImage = (type?: string) => !!type?.startsWith("image/");
export const pictures = <F extends { media_type?: string }>(files: F[]): F[] => files.filter((f) => isImage(f.media_type));

export function sizeWords(bytes?: number): string {
  if (!bytes) return "";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return bytes >= 1024 ? `${Math.round(bytes / 1024)} KB` : `${bytes} bytes`;
}
