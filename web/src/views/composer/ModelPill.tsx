import type { BrainInfo } from "@diablo/hub";
import { Icon } from "../../ui/Icon";

export function ModelPill({ brain }: { brain?: BrainInfo | null }) {
  if (!brain?.model) return null;
  return (
    <span className="brain-pill" title={brain.describe || `${brain.backend}: ${brain.model}`}>
      <Icon name="sparkles" size={12} />
      <span>{brain.router ? "Auto" : brain.model}</span>
    </span>
  );
}
