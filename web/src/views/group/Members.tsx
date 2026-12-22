import type { GroupRoom } from "@diablo/hub";
import { useState, type CSSProperties } from "react";
import { errorText, useHub } from "../../lib/hub";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { filled, WORDS as W } from "./words";

/** Who is in the room, and how somebody comes or goes. */
export function Members({ room, tone, onRoom, onClose }: { room: GroupRoom; tone: (id: string) => string; onRoom: (work: () => Promise<GroupRoom>) => Promise<void>; onClose: () => void }) {
  const { hub } = useHub();
  const [name, setName] = useState("");
  const [brief, setBrief] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const full = room.members.length >= room.most;

  const work = async (job: () => Promise<GroupRoom>) => {
    setBusy(true);
    setProblem("");
    try {
      await onRoom(job);
      return true;
    } catch (e) {
      setProblem(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal label={W.members} className="group-modal" onClose={onClose}>
      <header>
        <h2>{W.members}</h2>
        <button type="button" className="icon-btn" onClick={onClose} title={W.close} aria-label={W.close}>
          <Icon name="close" size={18} />
        </button>
      </header>
      <ul className="group-list">
        {room.members.map((each) => (
          <li key={each.id} style={{ "--who": tone(each.id) } as CSSProperties}>
            <i aria-hidden />
            <span>
              <b>{each.name}</b>
              {each.brief ? <span>{each.brief}</span> : null}
            </span>
            {room.members.length > room.least ? (
              <button type="button" className="icon-btn" disabled={busy} onClick={() => void work(() => hub.removeFromGroup(each.id))} title={filled(W.remove, each.name)} aria-label={filled(W.remove, each.name)}>
                <Icon name="trash" size={16} />
              </button>
            ) : null}
          </li>
        ))}
      </ul>
      {problem ? (
        <div className="plan-trouble" role="alert">
          {problem}
        </div>
      ) : null}
      {full ? null : (
        <form
          className="group-add"
          onSubmit={async (e) => {
            e.preventDefault();
            if (await work(() => hub.addToGroup(name, brief))) {
              setName("");
              setBrief("");
            }
          }}
        >
          <h3>{W.add}</h3>
          {room.away.length ? (
            <div className="buttons">
              {room.away.map((each) => (
                <button key={each.id} type="button" className="button small" disabled={busy} onClick={() => void work(() => hub.addToGroup(each.name))}>
                  {filled(W.back, each.name)}
                </button>
              ))}
            </div>
          ) : null}
          <label className="plan-field">
            {W.name}
            <input className="input" value={name} maxLength={20} onChange={(e) => setName(e.target.value)} placeholder="Scout" autoComplete="off" />
          </label>
          <label className="plan-field">
            {W.brief}
            <input className="input" value={brief} maxLength={600} onChange={(e) => setBrief(e.target.value)} placeholder={W.brief_like} autoComplete="off" />
          </label>
          <button type="submit" className="button primary" disabled={busy || !name.trim() || !brief.trim()}>
            {W.save}
          </button>
        </form>
      )}
    </Modal>
  );
}
