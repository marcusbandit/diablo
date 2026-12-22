import { Icon } from "../../ui/Icon";
import { WORDS } from "../chat/words";

/** Send, and Stop beside it for as long as he works here. */
export function SendButton({ running, canSend, onStop }: { running: boolean; canSend: boolean; onStop: () => void }) {
  return (
    <>
      {running ? (
        <button type="button" className="send stop" onClick={onStop} title={WORDS.stop} aria-label={WORDS.stop}>
          <Icon name="stop" size={15} />
        </button>
      ) : null}
      {running && !canSend ? null : (
        <button type="submit" className="send" disabled={!canSend} title={WORDS.send} aria-label={WORDS.send}>
          <Icon name="send" size={15} />
        </button>
      )}
    </>
  );
}
