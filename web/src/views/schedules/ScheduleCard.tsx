import type { Schedule } from "@diablo/hub";
import { useHub } from "../../lib/hub";
import { howWords } from "./fields";
import { PlanCard, type CardAct } from "./PlanCard";
import { StatePill } from "./Runs";
import { repeatsWords, whenWords } from "./when";
import { WORDS } from "./words";

const A = WORDS.actions;
const T = WORDS.toasts;
export const KIND_ICON = { task: "tasks", message: "chat", remind: "alarm", order: "bolt" } as const;

export function ScheduleCard({ row, zone, writable, onEdit, onChanged }: { row: Schedule; zone: string; writable: boolean; onEdit: () => void; onChanged: () => Promise<void> }) {
  const { hub } = useHub();
  const act = async (what: "pause" | "resume" | "run" | "delete", said: string) => {
    await hub.actOnSchedule(row.id, what);
    return said;
  };
  const paused = row.status === "paused";
  const broken = row.status === "broken";
  const last = row.last && row.last.state !== "done" ? row.last : null;
  const acts: CardAct[] = broken
    ? []
    : [
        { icon: "play", label: A.run, run: () => act("run", T.started) },
        paused ? { icon: "clock", label: A.resume, run: () => act("resume", T.resumed) } : { icon: "pause", label: A.pause, run: () => act("pause", T.paused) },
        { icon: "edit", label: A.edit, run: onEdit },
      ];
  return (
    <PlanCard
      title={row.title}
      icon={KIND_ICON[row.kind]}
      kind={WORDS.kinds[row.kind]}
      when={
        <>
          {row.next && !paused ? <span className="plan-card-next">{whenWords(new Date(row.next), zone)}</span> : null}
          {row.recurrence !== "none" || !row.next || paused ? <span>{repeatsWords(row)}</span> : null}
          {broken ? <StatePill state="failed" /> : last ? <StatePill state={last.state} /> : null}
        </>
      }
      text={row.text}
      set={howWords(row)}
      paused={paused}
      writable={writable}
      zone={zone}
      acts={acts}
      remove={() => act("delete", T.deleted)}
      runs={() => hub.scheduleRuns({ schedule: row.id, limit: 10 })}
      fresh={row}
      onChanged={onChanged}
    />
  );
}
