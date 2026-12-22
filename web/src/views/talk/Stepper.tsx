import { Icon } from "../../ui/Icon";
import { WORDS as W } from "./words";

/** A number he raises and lowers. */
export function Stepper({ label, value, busy, less, more }: { label: string; value: string; busy: boolean; less?: () => void; more?: () => void }) {
  return (
    <div className="pic-pick">
      <span>{label}</span>
      <span className="pic-limit">
        <button type="button" className="button small" aria-label={`${W.less}: ${label}`} disabled={busy || !less} onClick={less}>
          <Icon name="minus" size={15} />
        </button>
        <output>{value}</output>
        <button type="button" className="button small" aria-label={`${W.more}: ${label}`} disabled={busy || !more} onClick={more}>
          <Icon name="add" size={15} />
        </button>
      </span>
    </div>
  );
}
