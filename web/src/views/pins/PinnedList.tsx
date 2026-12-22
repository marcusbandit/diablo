import { useContext } from "react";
import { excerpt } from "../../lib/find";
import { day, fullDate } from "../../lib/format";
import { WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { openPanel } from "../palette/store";
import { PinContext } from "./pins";

const W = WORDS.pins;
const WHO: Record<string, string> = { milim: "Milim", diablo: "Diablo" };

/** The pinned messages of the open room. One takes him to where it was said. */
export function PinnedList({ onOpen }: { onOpen: (id: number) => void }) {
  const { list, set } = useContext(PinContext);
  const close = () => openPanel(null);
  return (
    <Modal label={W.title} className="pinned" onClose={close}>
      <header>
        <h2>{W.title}</h2>
        <button type="button" className="ghost" onClick={close} aria-label={WORDS.shortcuts.close} title={WORDS.shortcuts.close}>
          <Icon name="close" />
        </button>
      </header>
      {list && !list.length ? <div className="empty-line">{W.none}</div> : null}
      <ul>
        {list?.map((p) => (
          <li key={p.id}>
            <button
              type="button"
              className="pinned-row"
              title={W.jump}
              onClick={() => {
                close();
                onOpen(p.id);
              }}
            >
              <span className="muted-text" title={fullDate(p.ts)}>
                {p.role === "user" ? "You" : (WHO[p.persona] ?? "Diablo")}, {day(p.ts)}
              </span>
              <span className="pinned-text">{excerpt(p.text, [], 280)}</span>
            </button>
            <button type="button" className="ghost" onClick={() => set(p.id, false)} title={W.unpin} aria-label={W.unpin}>
              <Icon name="close" size={14} />
            </button>
          </li>
        ))}
      </ul>
    </Modal>
  );
}
