import type { Order } from "@diablo/hub";
import { useHub } from "../../lib/hub";
import { fill } from "../../lib/words";
import { howWords } from "./fields";
import { PlanCard } from "./PlanCard";
import { StatePill } from "./Runs";
import { KIND_ICON } from "./ScheduleCard";
import { WORDS } from "./words";

const A = WORDS.actions;
const T = WORDS.toasts;
const O = WORDS.order;
const L = WORDS.look;

export function OrderCard({ row, zone, writable, onEdit, onChanged }: { row: Order; zone: string; writable: boolean; onEdit: () => void; onChanged: () => Promise<void> }) {
  const { hub } = useHub();
  const act = async (what: "pause" | "resume" | "try" | "delete", said: string) => {
    await hub.actOnOrder(row.id, what);
    return said;
  };
  const paused = row.status === "paused";
  return (
    <PlanCard
      title={row.title}
      icon={KIND_ICON.order}
      kind={WORDS.kinds.order}
      when={
        <>
          <span className="plan-card-next">{row.when}</span>
          {row.only_if ? <span>{fill(O.only_if_tag, { condition: row.only_if })}</span> : null}
          {row.there ? null : <span className="status-pill plan-state warn">{O.off}</span>}
          {row.looks?.error ? <span className="status-pill plan-state warn">{fill(L.failed, { why: row.looks.error.replace(/\.$/, "") })}</span> : null}
          {row.last && row.last.state !== "done" ? <StatePill state={row.last.state} /> : null}
        </>
      }
      text={row.text}
      set={[...row.may_words, fill(O.today, { count: row.today, cap: row.cap }), ...(row.looks ? [fill(L.today, { count: row.looks.count, cap: row.looks.cap })] : []), ...howWords(row)]}
      paused={paused}
      writable={writable}
      zone={zone}
      acts={[
        ...(row.newest ? [{ icon: "play", label: fill(O.try, { what: row.newest }), run: () => act("try", T.started) }] : []),
        paused ? { icon: "clock", label: A.resume, run: () => act("resume", T.resumed) } : { icon: "pause", label: A.pause, run: () => act("pause", T.paused) },
        { icon: "edit", label: A.edit, run: onEdit },
      ]}
      remove={() => act("delete", T.deleted)}
      runs={() => hub.orderRuns(row.id)}
      fresh={row}
      onChanged={onChanged}
    />
  );
}
