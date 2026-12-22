import { useState } from "react";
import { ARTIFACT_WORDS as W } from "../../lib/artifactWords";
import { Icon } from "../../ui/Icon";

/** What he wrote under each artifact and has not sent, so closing it, or a send that fails after, loses nothing. */
const drafts = new Map<string, string>();
export const hasDraft = (id: string): boolean => Boolean(drafts.get(id)?.trim());

/** What goes with his words besides the artifact itself. */
export type Asked = { selection?: string; error?: string; line?: number };

/** The line under an artifact where he says what to change. The words stay when the hub did not get them. */
export function Ask({ id, asking, marked, onForget, onSend }: { id: string; asking: boolean; marked: string; onForget: () => void; onSend: (text: string) => Promise<boolean> }) {
  const [text, show] = useState(() => drafts.get(id) ?? "");
  const setText = (words: string) => {
    drafts.set(id, words);
    show(words);
  };
  const send = async () => {
    const words = text.trim();
    if (!words || asking) return;
    setText("");
    if (!(await onSend(words)) && !hasDraft(id)) setText(words);
  };
  return (
    <form
      className="artask"
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
    >
      {marked ? (
        <div className="artmark">
          <span>{W.selected}</span>
          <q>{marked}</q>
          <button type="button" className="ghost arttool" aria-label={W.drop_selected} title={W.drop_selected} onClick={onForget}>
            <Icon name="close" size={14} />
          </button>
        </div>
      ) : null}
      <div className="artaskline">
        {asking ? (
          <span className="artasking" role="status">
            <span className="pulse" /> {W.changing}
          </span>
        ) : (
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder={W.ask} aria-label={W.ask} enterKeyHint="send" maxLength={8000} />
        )}
        <button type="submit" className="artsend" aria-label={W.send} title={W.send} disabled={asking || !text.trim()}>
          <Icon name="send" size={17} />
        </button>
      </div>
    </form>
  );
}
