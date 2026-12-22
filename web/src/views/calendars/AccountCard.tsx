import type { CalendarAccount, OwnCalendar } from "@diablo/hub";
import { useRef, useState, type CSSProperties } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Popover } from "../settings/Popover";
import { named } from "../connections/lists";
import { COLORS } from "./lists";
import { WORDS as W } from "./words";

type Change = (work: () => Promise<CalendarAccount[]>) => Promise<CalendarAccount[]>;

function CalendarRow({ calendar, busy, onShow, onColor }: { calendar: OwnCalendar; busy: boolean; onShow: () => void; onColor: (color: string) => void }) {
  return (
    <li className="cal-row">
      <Popover className="cal-color" title={named(W.color, calendar.name)} now="" face={<i style={{ "--cal": calendar.color } as CSSProperties} />}>
        {(close) => (
          <div className="cal-colors">
            {COLORS.map((color) => (
              <button
                key={color}
                type="button"
                className={color === calendar.color ? "on" : ""}
                style={{ "--cal": color } as CSSProperties}
                aria-label={W.colors[color]}
                aria-pressed={color === calendar.color}
                disabled={busy}
                onClick={() => {
                  onColor(color);
                  close();
                }}
              />
            ))}
          </div>
        )}
      </Popover>
      <span className="cal-name">
        <span>{calendar.name}</span>
        {calendar.writes ? null : <span className="status-pill muted plan-state">{W.read_only}</span>}
      </span>
      <button type="button" className={`toggle skill-switch ${calendar.shown ? "on" : ""}`} role="switch" aria-checked={calendar.shown} aria-label={named(W.show, calendar.name)} disabled={busy} onClick={onShow}>
        <span className="knob" aria-hidden />
      </button>
    </li>
  );
}

export function AccountCard({ account, onChange, onGone, onSignIn }: { account: CalendarAccount; onChange: Change; onGone: () => void; onSignIn: () => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState(false);
  const bin = useRef<HTMLSpanElement>(null);
  const change = async (work: () => Promise<CalendarAccount[]>, done?: (found: CalendarAccount[]) => void) => {
    setBusy(true);
    try {
      done?.(await onChange(work));
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
    }
  };
  const alone = account.calendars.length === 1 && account.calendars[0]!.name === account.name;

  return (
    <article className="nod-card cal-card">
      <header>
        <span className="cal-card-words">
          <b>{account.name}</b>
          {account.user && account.user !== account.name ? <span>{account.user}</span> : null}
        </span>
        {account.problem ? <span className="status-pill fail plan-state">{account.signed_out ? W.signed_out : W.not_read}</span> : null}
        {sure ? (
          <>
            <button
              type="button"
              className="button small danger"
              disabled={busy}
              onClick={() =>
                void change(
                  () => hub.removeCalendars(account.id),
                  () => {
                    toast(W.removed);
                    onGone();
                  },
                )
              }
            >
              {W.remove_sure}
            </button>
            <button
              type="button"
              className="button small"
              autoFocus
              onClick={() => {
                setSure(false);
                requestAnimationFrame(() => bin.current?.querySelector("button")?.focus());
              }}
            >
              {W.keep}
            </button>
          </>
        ) : (
          <>
            <button
              type="button"
              className="icon-btn"
              disabled={busy}
              title={W.check}
              aria-label={`${W.check}: ${account.name}`}
              onClick={() =>
                void change(
                  () => hub.checkCalendars(account.id),
                  (found) => !found.find((a) => a.id === account.id)?.problem && toast(W.works),
                )
              }
            >
              <Icon name="retry" size={16} />
            </button>
            {account.fixed ? null : (
              <span ref={bin}>
                <button type="button" className="icon-btn" disabled={busy} onClick={() => setSure(true)} title={W.remove} aria-label={`${W.remove}: ${account.name}`}>
                  <Icon name="trash" size={16} />
                </button>
              </span>
            )}
          </>
        )}
      </header>
      {account.problem ? (
        <p className="plan-run-error" role="status">
          {account.problem}
        </p>
      ) : null}
      {account.signed_out ? (
        <button type="button" className="button primary small cal-again" disabled={busy} onClick={onSignIn}>
          {W.sign_in}
        </button>
      ) : null}
      {account.calendars.length ? (
        <ul className="cal-rows">
          {account.calendars.map((calendar) => (
            <CalendarRow
              key={calendar.id}
              calendar={alone ? { ...calendar, name: account.name } : calendar}
              busy={busy}
              onShow={() => void change(() => hub.changeCalendar(account.id, calendar.id, { shown: !calendar.shown }))}
              onColor={(color) => void change(() => hub.changeCalendar(account.id, calendar.id, { color }))}
            />
          ))}
        </ul>
      ) : null}
    </article>
  );
}
