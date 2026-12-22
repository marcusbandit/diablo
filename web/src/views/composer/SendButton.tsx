import { Icon } from "../../ui/Icon";

/** Send, or Stop while a turn runs and nothing is written. */
export function SendButton({ running, canSend, onStop }: { running: boolean; canSend: boolean; onStop: () => void }) {
  if (running && !canSend)
    return (
      <button type="button" className="send stop" onClick={onStop} title="Stop the turn running here">
        <Icon name="stop" size={15} />
        <span>Stop</span>
      </button>
    );
  return (
    <button type="submit" className="send" disabled={!canSend} title={canSend ? "Send (Enter). Shift+Enter for a new line" : "Write something first"}>
      <Icon name="send" size={15} />
      <span>Send</span>
    </button>
  );
}
