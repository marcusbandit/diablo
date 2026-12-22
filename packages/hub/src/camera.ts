/** The room camera as the hub sees it: `away` when the box it hangs on does not answer. */
export type CameraState = "idle" | "starting" | "live" | "no_camera" | "failed" | "away";
export type CameraStatus = { state: CameraState; detail?: string; host?: string; rotate?: number; size?: string; view?: string; vision_age_s?: number | null };
