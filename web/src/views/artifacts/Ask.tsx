import { useState } from "react";
import { ARTIFACT_WORDS as W } from "../../lib/artifactWords";
import { Icon } from "../../ui/Icon";

/** What goes with his words besides the artifact itself. */
export type Asked = { selection?: string; error?: string; line?: number };

/** The line under an artifact where he says what to change. The words stay when the hub did not get them. */
export function Ask({ asking, marked, onForget, onSend }: { asking: boolean; marked: string; onForget: () => void; onSend: (text: string) => Promise<boolean> }) {
  const [text, setText] = useState("");
  const send = async () => {
    const words = text.trim();
    if (!words || asking) return;
    setText("");
    if (!(await onSend(words))) setText((now) => now || words);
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
