import { WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { useNotifications } from "./store";

const W = WORDS.notifications;

export function NotifySwitch() {
  const { on, set } = useNotifications();
  return (
    <button type="button" className={`toggle ${on ? "on" : ""}`} role="switch" aria-checked={on} onClick={() => set(!on)} title={on ? W.turn_off : W.turn_on}>
      <Icon name="bell" size={16} />
      <span className="togglelabel">{on ? W.on : W.off}</span>
      <span className="knob" aria-hidden />
    </button>
  );
}
