import type { CameraStatus } from "./engine/wire";

/** No new frame for this long and the picture counts as stalled. */
export const STALL_MS = 5000;

/** Width over height of a size such as 1280x720; 16:9 when it cannot be read. */
export function aspect(size?: string): number {
  const m = /^(\d+)x(\d+)$/.exec(size ?? "");
  const w = m ? Number(m[1]) : 0;
  const h = m ? Number(m[2]) : 0;
  return w > 0 && h > 0 ? w / h : 16 / 9;
}

/** The largest box of that aspect inside width by height. */
export function fit(width: number, height: number, ratio: number): { width: number; height: number } {
  if (width <= 0 || height <= 0) return { width: Math.max(0, width), height: Math.max(0, width / ratio) };
  return width / height > ratio ? { width: height * ratio, height } : { width, height: width / ratio };
}

/** What stands between the screen and the picture, or null while frames arrive. */
export type Why = "waking" | "hub" | "away" | "unplugged" | "failed" | "off";

export function why(status: CameraStatus | null): Why {
  if (!status) return "hub";
  if (status.state === "off") return "off";
  if (status.state === "away") return "away";
  if (status.state === "no_camera") return "unplugged";
  if (status.state === "failed") return "failed";
  return "waking";
}

/** What the detector on the camera's box saw, as fractions of the picture (docs/camera.md). */
export type VisionPerson = { id: number; box: number[]; score: number; keypoints: number[][]; gestures: string[] };
export type VisionObject = { label: string; box: number[]; score: number };
export type Vision = { seq: number; t: number; people: VisionPerson[]; objects: VisionObject[]; gestures: { person: number; name: string }[]; size?: [number, number] };

/** A keypoint counts as seen at this confidence. */
export const SEEN = 0.4;

/** The COCO skeleton: pairs of keypoint indexes joined by a bone. */
export const BONES: [number, number][] = [
  [5, 6], [5, 7], [7, 9], [6, 8], [8, 10], [5, 11], [6, 12], [11, 12], [11, 13], [13, 15], [12, 14], [14, 16], [0, 1], [0, 2], [1, 3], [2, 4],
];

/** The one gesture worth a chip: a wave over the raised hand it comes with, both hands over either. */
export function chip(gestures: string[]): string | null {
  for (const g of ["wave_left", "wave_right", "both_hands_up", "hand_up_left", "hand_up_right"]) if (gestures.includes(g)) return g;
  return null;
}

/** Reads an X-Vision header; null when it is not what the detector sends. */
export function readVision(text: string | undefined): Vision | null {
  if (!text) return null;
  try {
    const v = JSON.parse(text) as Vision;
    if (typeof v !== "object" || !v || !Array.isArray(v.people)) return null;
    const people = v.people.filter((p) => p && Array.isArray(p.box) && Array.isArray(p.keypoints) && p.keypoints.every((k) => Array.isArray(k)) && Array.isArray(p.gestures));
    const objects = Array.isArray(v.objects) ? v.objects.filter((o) => o && Array.isArray(o.box) && typeof o.label === "string") : [];
    const size = Array.isArray(v.size) && v.size.length === 2 && v.size[0] > 0 && v.size[1] > 0 ? (v.size as [number, number]) : undefined;
    return { seq: Number(v.seq) || 0, t: Number(v.t) || 0, people, objects, gestures: Array.isArray(v.gestures) ? v.gestures : [], size };
  } catch {
    return null;
  }
}

export type Part = { headers: Record<string, string>; body: Uint8Array };

const DASH = 45;
const CR = 13;
const LF = 10;

function find(buf: Uint8Array, from: number, test: (i: number) => boolean, end: number): number {
  for (let i = from; i < end; i++) if (test(i)) return i;
  return -1;
}

/**
 * Cuts a multipart/x-mixed-replace byte stream into its parts, read by Content-Length, whatever
 * the chunk edges. Push each chunk as it arrives; it answers the parts that are now whole.
 */
export class Parts {
  private buf = new Uint8Array(0);

  push(chunk: Uint8Array): Part[] {
    const joined = new Uint8Array(this.buf.length + chunk.length);
    joined.set(this.buf, 0);
    joined.set(chunk, this.buf.length);
    let buf = joined;
    const out: Part[] = [];
    for (;;) {
      const start = find(buf, 0, (i) => buf[i] === DASH && buf[i + 1] === DASH, buf.length - 1);
      if (start < 0) {
        buf = buf.slice(Math.max(0, buf.length - 1));
        break;
      }
      const end = find(buf, start, (i) => buf[i] === CR && buf[i + 1] === LF && buf[i + 2] === CR && buf[i + 3] === LF, buf.length - 3);
      if (end < 0) {
        buf = buf.slice(start);
        break;
      }
      const headers: Record<string, string> = {};
      let text = "";
      for (let i = start; i < end; i++) text += String.fromCharCode(buf[i]);
      for (const line of text.split("\r\n").slice(1)) {
        const at = line.indexOf(":");
        if (at > 0) headers[line.slice(0, at).trim().toLowerCase()] = line.slice(at + 1).trim();
      }
      const length = Number(headers["content-length"]);
      if (!Number.isFinite(length) || length < 0) {
        buf = buf.slice(end + 4);
        continue;
      }
      if (buf.length < end + 4 + length) {
        buf = buf.slice(start);
        break;
      }
      out.push({ headers, body: buf.slice(end + 4, end + 4 + length) });
      buf = buf.slice(end + 4 + length);
    }
    this.buf = buf;
    return out;
  }
}

const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/** Bytes as base64, for a data URL on a phone, where an Image cannot take bytes. */
export function base64(bytes: Uint8Array): string {
  const step = 0x2000;
  if (typeof btoa === "function") {
    let s = "";
    for (let i = 0; i < bytes.length; i += step) s += String.fromCharCode.apply(null, bytes.subarray(i, i + step) as unknown as number[]);
    return btoa(s);
  }
  const out: string[] = [];
  let i = 0;
  for (; i + 2 < bytes.length; i += 3) {
    const n = (bytes[i] << 16) | (bytes[i + 1] << 8) | bytes[i + 2];
    out.push(B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + B64[(n >> 6) & 63] + B64[n & 63]);
  }
  const rest = bytes.length - i;
  if (rest === 1) out.push(B64[bytes[i] >> 2] + B64[(bytes[i] & 3) << 4] + "==");
  if (rest === 2) out.push(B64[bytes[i] >> 2] + B64[((bytes[i] & 3) << 4) | (bytes[i + 1] >> 4)] + B64[(bytes[i + 1] & 15) << 2] + "=");
  return out.join("");
}
