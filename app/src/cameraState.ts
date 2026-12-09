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
export type Why = "waking" | "hub" | "away" | "unplugged" | "failed";

export function why(status: CameraStatus | null): Why {
  if (!status) return "hub";
  if (status.state === "away") return "away";
  if (status.state === "no_camera") return "unplugged";
  if (status.state === "failed") return "failed";
  return "waking";
}
