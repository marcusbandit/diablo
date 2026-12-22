import { useEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { readDraft, writeDraft } from "../../lib/theme";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { addDays, wallNow } from "../schedules/when";
import { WORDS } from "../schedules/words";
import { Popover } from "../settings/Popover";
import { goesOut, inAnHour, laterTimes, putBack } from "./later";

const W = WORDS.later;

function Times({ onPick }: { onPick: (due: string, zone: string) => void }) {
  const { hub } = useHub();
  const [zone, setZone] = useState("");
  const [error, setError] = useState("");
  const [picking, setPicking] = useState(false);
  const [at, setAt] = useState({ date: "", time: "09:00" });
  const [, setTick] = useState(0);

  useEffect(() => {
    hub.comingTimes("+60m", "none", 1).then(
      (found) => {
        setZone(found.timezone);
        setAt((a) => ({ ...a, date: addDays(wallNow(found.timezone).date, 1) }));
      },
      (e) => setError(errorText(e)),
    );
  }, [hub]);

  // The menu may stay open past a full minute, 18:00 or midnight.
  useEffect(() => {
    const timer = setInterval(() => setTick((n) => n + 1), 10_000);
    return () => clearInterval(timer);
  }, []);

  if (error) return <p className="later-error">{error}</p>;
  if (!zone) return <div className="later-rows" aria-busy="true" />;
  const now = wallNow(zone);
  const pick = () => at.date && at.time && onPick(`${at.date}T${at.time}`, zone);
  return (
    <div className="later-rows">
      {laterTimes(now).map(({ label, due }) => (
        <button key={due} type="button" className="later-row" onClick={() => onPick(due, zone)}>
          <span>{label}</span>
          <span className="later-at">{due.startsWith("+") ? inAnHour(zone) : due.slice(11)}</span>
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
          <button type="button" className="button primary" disabled={!at.date || !at.time} onClick={pick}>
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
export function SendLater({ text, ready, editing, onTake, onBack }: { text: string; ready: boolean; editing: boolean; onTake: () => void; onBack: (text: string) => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const [back, setBack] = useState("");
  const left = useRef(false);
  const waiting = useRef("");
  waiting.current = back;

  // What the hub refused goes in front of what he wrote since, and never into a message he is editing.
  useEffect(() => {
    if (!back || editing) return;
    setBack("");
    onBack(putBack(back, text));
  }, [back, editing, text, onBack]);

  useEffect(() => {
    left.current = false;
    return () => {
      left.current = true;
      if (waiting.current) writeDraft("diablo", putBack(waiting.current, readDraft("diablo")));
    };
  }, []);

  const schedule = async (due: string, zone: string, close: () => void) => {
    const taken = text.trim();
    if (!taken) return;
    close();
    onTake();
    try {
      const { schedule: made } = await hub.addSchedule({ kind: "message", text: taken, due });
      toast(goesOut(made.next ?? "", zone));
    } catch (e) {
      toast(errorText(e), "fail");
      if (left.current) writeDraft("diablo", putBack(taken, readDraft("diablo")));
      else setBack((earlier) => (earlier ? putBack(earlier, taken) : taken));
    }
  };

  return (
    <Popover className="icon-btn send-later" title={W.open} disabled={!ready || !text.trim()} face={<Icon name="clock" size={16} />}>
      {(close) => <Times onPick={(due, zone) => void schedule(due, zone, close)} />}
    </Popover>
  );
}
