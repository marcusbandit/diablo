import type { BrainInfo } from "@diablo/hub";
import { ModelMenu } from "../settings/ModelMenu";

export function ModelPill({ brain }: { brain?: BrainInfo | null }) {
  return brain?.model ? <ModelMenu brain={brain} /> : null;
}
