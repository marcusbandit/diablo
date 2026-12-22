import type { QueuedLine } from "@diablo/hub";
import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { placeAt } from "../../lib/lineup";
import { Icon } from "../../ui/Icon";
import type { Queue } from "./useQueue";
import { WORDS } from "./words";

type Drag = { id: string; dy: number; to: number; from: number; height: number };

/** A line on its way to the hub has nothing there to change yet. */
export type Lined = QueuedLine & { leaving?: boolean };

/** The lines he sent while Diablo works, over the composer until their turn comes. */
export function Lineup({ lines, queue, editing, joins, onEdit }: { lines: Lined[]; queue: Queue; editing: string | null; joins: (line: QueuedLine) => boolean; onEdit: (line: QueuedLine) => void }) {
  const list = useRef<HTMLOListElement>(null);
  const start = useRef({ y: 0, middles: [] as number[] });
  const [drag, setDrag] = useState<Drag | null>(null);
  if (!lines.length) return null;
  const first = lines.find((line) => line.state === "waiting");

  const place = (id: string, to: number) => {
    const others = lines.filter((line) => line.client_id !== id);
    if (lines.findIndex((line) => line.client_id === id) !== to) queue.move(id, others[to]?.client_id ?? null);
  };
  const grab = (e: PointerEvent, id: string) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    const rows = [...(list.current?.children ?? [])].map((row) => row.getBoundingClientRect());
    const from = lines.findIndex((line) => line.client_id === id);
    start.current = { y: e.clientY, middles: rows.filter((_, i) => i !== from).map((r) => r.top + r.height / 2) };
    setDrag({ id, dy: 0, from, to: from, height: rows[from].height });
  };
  const pull = (e: PointerEvent) => {
    if (!drag) return;
    const dy = e.clientY - start.current.y;
    setDrag({ ...drag, dy, to: placeAt(start.current.middles, e.clientY) });
  };
  const letGo = () => {
    if (!drag) return;
    setDrag(null);
    place(drag.id, drag.to);
  };
  const keys = (e: KeyboardEvent, i: number) => {
    if (e.key === "Escape") setDrag(null);
    const by = e.key === "ArrowUp" ? -1 : e.key === "ArrowDown" ? 1 : 0;
    if (!by) return;
    e.preventDefault();
    if (i + by >= 0 && i + by < lines.length) place(lines[i].client_id, i + by);
  };
  /** How far a row steps aside for the one being dragged. */
  const aside = (i: number): number => {
    if (!drag || i === drag.from) return 0;
    const at = i > drag.from ? i - 1 : i;
    return at >= drag.to && i < drag.from ? drag.height : at < drag.to && i > drag.from ? -drag.height : 0;
  };

  return (
    <section className={`lineup ${drag ? "dragging" : ""}`} aria-label={WORDS.waiting}>
      <ol ref={list}>
        {lines.map((line, i) => {
          const held = line.state === "held" && editing !== line.client_id;
          const mine = drag?.id === line.client_id;
          return (
            <li key={line.client_id} className={`${mine ? "drag" : ""} ${editing === line.client_id ? "editing" : ""}`} style={drag ? { transform: `translateY(${mine ? drag.dy : aside(i)}px)` } : undefined}>
              <button
                type="button"
                className="grip"
                title={WORDS.move}
                aria-label={WORDS.move}
                disabled={lines.length < 2 || line.leaving}
                onPointerDown={(e) => grab(e, line.client_id)}
                onPointerMove={pull}
                onPointerUp={letGo}
                onPointerCancel={() => setDrag(null)}
                onKeyDown={(e) => keys(e, i)}
              >
                <Icon name="grip" size={14} />
              </button>
              <span className="lineuptext" title={line.text}>
                {line.text}
              </span>
              {held ? <span className="held">{WORDS.held}</span> : null}
              {line === first && joins(line) ? (
                <button type="button" className="button small" disabled={line.leaving} onClick={() => queue.join(line.client_id)}>
                  {WORDS.join}
                </button>
              ) : null}
              {line === first || held ? (
                <button type="button" className="button small" disabled={line.leaving} onClick={() => queue.now(line.client_id)}>
                  {WORDS.sendNow}
                </button>
              ) : null}
              <button type="button" className="msgact" title={WORDS.edit} aria-label={WORDS.edit} disabled={line.leaving} onClick={() => onEdit(line)}>
                <Icon name="edit" size={15} />
              </button>
              <button type="button" className="msgact" title={WORDS.drop} aria-label={WORDS.drop} disabled={line.leaving} onClick={() => queue.remove(line.client_id)}>
                <Icon name="close" size={15} />
              </button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
