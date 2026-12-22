import { changes, type Target } from "../../lib/draft";
import { spokenText } from "../../lib/spoken";
import { Icon } from "../../ui/Icon";
import { nameOf } from "../chat/Quote";
import { WORDS } from "../chat/words";

export function TargetBar({ target, onClear }: { target: Target; onClear: () => void }) {
  const editing = changes(target);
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
