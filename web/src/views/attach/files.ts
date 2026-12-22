import type { UploadedFile } from "@diablo/hub";
import { fill, WORDS } from "../../lib/words";

const W = WORDS.attachments;

export const FILE_BYTES = 20 * 1024 * 1024;
export const PER_MESSAGE = 8;
const SEEN = ["image/png", "image/jpeg", "image/webp", "image/gif", "image/svg+xml"];

export type Attached = {
  key: string;
  name: string;
  file: File;
  state: "uploading" | "failed" | "ready";
  sent?: UploadedFile;
  error?: string;
  stop?: AbortController;
};

export function fitting<F extends Pick<File, "name" | "size" | "type">>(picked: F[], have: number): { files: F[]; problems: string[] } {
  const files: F[] = [];
  const problems: string[] = [];
  let full = false;
  for (const f of picked) {
    if (!f.size) problems.push(fill(W.empty, { name: f.name }));
    else if (isImage(f.type) && !SEEN.includes(f.type)) problems.push(fill(W.wrong_kind, { name: f.name }));
    else if (f.size > FILE_BYTES) problems.push(fill(W.too_big, { name: f.name }));
    else if (have + files.length >= PER_MESSAGE) full = true;
    else files.push(f);
  }
  if (full) problems.push(W.too_many);
  return { files, problems };
}

const PLACE = /^(https?:|file:|blob:|data:)\S+$|^(\/|[a-z]:\\).+$/i;

export function pasted(data: Pick<DataTransfer, "files" | "getData">): File[] {
  const files = Array.from(data.files);
  const lines = data.getData("text/plain").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  return lines.every((l) => PLACE.test(l) || files.some((f) => f.name === l)) ? files : [];
}

const isImage = (type?: string) => !!type?.startsWith("image/");
export const pictures = <F extends { media_type?: string }>(files: F[]): F[] => files.filter((f) => isImage(f.media_type));

export function sizeWords(bytes?: number): string {
  if (!bytes) return "";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return bytes >= 1024 ? `${Math.round(bytes / 1024)} KB` : `${bytes} bytes`;
}
