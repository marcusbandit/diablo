import type { BrainInfo, BrainPatch } from "@diablo/hub";
import { useEffect, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Levels, ModelList, useModels } from "./ModelList";
import { Popover } from "./Popover";
import { LEVELS, W } from "./words";

/** His pick of model and level, saved on the hub, and what to say about it. */
export function useBrainPick(brain: BrainInfo) {
  const { hub } = useHub();
  const toast = useToast();
  const [now, setNow] = useState(brain);
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => setNow(brain), [brain]);

  const pick = async (row: string, patch: BrainPatch) => {
    setBusy(row);
    try {
      const next = await hub.setBrain(patch);
      setNow(next);
      const level = LEVELS[next.effort] ?? next.effort;
      toast(next.router ? W.autoOn : now.router ? W.autoOff(next.name) : patch.model ? W.picked(next.name) : W.leveled(level));
      return true;
    } catch (e) {
      toast(errorText(e), "fail");
      return false;
    } finally {
      setBusy(null);
    }
  };
  return { now, busy, pick };
}

function Menu({ now, busy, pick }: ReturnType<typeof useBrainPick>) {
  const { models } = useModels(now.interface);
  const levels = models?.find((m) => m.id === now.model)?.levels ?? [];
  const auto = { id: "auto", label: W.auto, on: !!now.router, onPick: () => void pick("auto", { auto: true }) };
  return (
    <>
      <ModelList
        from={now.interface}
        value={now.router ? null : now.model}
        extras={now.interface === "claude" ? [auto] : []}
        busy={busy}
        onPick={(m) => void pick(m.id, { interface: now.interface, model: m.id })}
      />
      {!now.router && levels.length ? (
        <div className="set-pop-foot">
          <Levels levels={levels} value={now.effort} disabled={busy !== null} onPick={(level) => void pick("level", { effort: level })} />
        </div>
      ) : null}
    </>
  );
}

/** The model and the level in the footer of the composer. A pick counts from the next message. */
export function ModelMenu({ brain }: { brain: BrainInfo }) {
  const picked = useBrainPick(brain);
  const { now, busy } = picked;
  const level = now.router ? "" : (LEVELS[now.effort] ?? now.effort);
  const name = now.router ? W.auto : now.name;
  return (
    <Popover
      className="icon-btn brain-pick"
      title={W.pick}
      now={`${name} ${level}`.trim()}
      face={
        <>
          <Icon name="sparkles" size={13} />
          <span className="brain-pick-name">{busy && busy !== "level" ? W.trying : name}</span>
          {level ? <span className="brain-pick-level">{level}</span> : null}
          <Icon name="chevron" size={12} />
        </>
      }
    >
      {() => <Menu {...picked} />}
    </Popover>
  );
}
