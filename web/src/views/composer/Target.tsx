import type { Message } from "@diablo/hub";
import { spokenText } from "../../lib/spoken";
import { Icon } from "../../ui/Icon";
import { nameOf } from "../chat/Quote";
import { WORDS } from "../chat/words";

/** The message the next line is about: one of his being edited, or one he replies to. */
export type Target = { kind: "edit" | "reply"; message: Message };

export function TargetBar({ target, onClear }: { target: Target; onClear: () => void }) {
  const editing = target.kind === "edit";
  const label = editing ? WORDS.editing : target.message.role === "user" ? WORDS.replyingToSelf : WORDS.replyingTo(nameOf(target.message));
  const clear = editing ? WORDS.cancelEdit : WORDS.cancelReply;
  return (
    <div className="target">
      <Icon name={editing ? "edit" : "reply"} size={14} />
      <span className="targetwords">
        <strong>{label}</strong>
        {editing ? null : <span>{spokenText(target.message.text).replace(/\s+/g, " ")}</span>}
      </span>
      <button type="button" className="ghost small" title={clear} aria-label={clear} onClick={onClear}>
        <Icon name="close" size={14} />
      </button>
    </div>
  );
}
