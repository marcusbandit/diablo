import { useEffect, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { addDays, wallNow } from "../schedules/when";
import { WORDS } from "../schedules/words";
import { Popover } from "../settings/Popover";
import { goesOut, laterTimes } from "./later";

const W = WORDS.later;

function Times({ busy, onPick }: { busy: boolean; onPick: (due: string, zone: string) => void }) {
  const { hub } = useHub();
  const [zone, setZone] = useState("");
  const [error, setError] = useState("");
  const [picking, setPicking] = useState(false);
  const [at, setAt] = useState({ date: "", time: "09:00" });

  useEffect(() => {
    hub.comingTimes("+60m", "none", 1).then(
      (found) => {
        setZone(found.timezone);
        setAt((a) => ({ ...a, date: addDays(wallNow(found.timezone).date, 1) }));
      },
      (e) => setError(errorText(e)),
    );
  }, [hub]);

  if (error) return <p className="later-error">{error}</p>;
  if (!zone) return <div className="later-rows" aria-busy="true" />;
  const now = wallNow(zone);
  const pick = () => at.date && at.time && !busy && onPick(`${at.date}T${at.time}`, zone);
  return (
    <div className="later-rows">
      {laterTimes(now).map(({ label, due }) => (
        <button key={due} type="button" className="later-row" disabled={busy} onClick={() => onPick(due, zone)}>
          <span>{label}</span>
          <span className="later-at">{due.startsWith("+") ? wallNow(zone, new Date(Date.now() + 3600_000)).time : due.slice(11)}</span>
        </button>
      ))}
      {picking ? (
        <div
          className="later-pick"
          onKeyDown={(e) => {
            // This sits inside the composer's form, where Enter would send the message now.
            if (e.key !== "Enter" || !(e.target instanceof HTMLInputElement)) return;
            e.preventDefault();
            pick();
          }}
        >
          <input className="input" type="date" aria-label={WORDS.form.date} min={now.date} value={at.date} onChange={(e) => setAt({ ...at, date: e.target.value })} autoFocus />
          <input className="input" type="time" aria-label={WORDS.form.time} value={at.time} onChange={(e) => setAt({ ...at, time: e.target.value })} />
          <button type="button" className="button primary" disabled={busy || !at.date || !at.time} onClick={pick}>
            {W.send}
          </button>
        </div>
      ) : (
        <button type="button" className="later-row" onClick={() => setPicking(true)}>
          <span>{W.pick}</span>
          <Icon name="calendar" size={14} />
        </button>
      )}
    </div>
  );
}

/** Beside Send: the message he wrote goes out at a time he picks. */
export function SendLater({ text, ready, onScheduled }: { text: string; ready: boolean; onScheduled: () => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  const schedule = async (due: string, zone: string, close: () => void) => {
    setBusy(true);
    try {
      const { schedule: made } = await hub.addSchedule({ kind: "message", text: text.trim(), due });
      close();
      onScheduled();
      toast(goesOut(made.next ?? "", zone));
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Popover className="icon-btn send-later" title={W.open} disabled={!ready || !text.trim()} face={<Icon name="clock" size={16} />}>
      {(close) => <Times busy={busy} onPick={(due, zone) => void schedule(due, zone, close)} />}
    </Popover>
  );
}
