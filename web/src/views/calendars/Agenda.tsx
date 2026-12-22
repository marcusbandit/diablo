import type { Agenda as Planned } from "@diablo/hub";
import type { CSSProperties } from "react";
import { byDay, dayAfter } from "./lists";
import { WORDS as W } from "./words";

const weekday = new Intl.DateTimeFormat("en-GB", { weekday: "long", timeZone: "UTC" });
const date = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", timeZone: "UTC" });
const read = (day: string) => new Date(`${day}T12:00:00Z`);

/** The days ahead, every calendar in one. */
export function Agenda({ agenda }: { agenda: Planned }) {
  const days = byDay(agenda.today, agenda.entries);
  const word = (day: string) => (day === agenda.today ? W.today : day === dayAfter(agenda.today) ? W.tomorrow : weekday.format(read(day)));
  if (!days.length) return <p className="cal-nothing">{W.nothing}</p>;
  return (
    <div className="cal-days">
      {days.map(({ day, entries }) => (
        <section key={day} className={`cal-day ${day === agenda.today ? "now" : ""}`}>
          <h3>
            {word(day)}
            <span>{date.format(read(day))}</span>
          </h3>
          <ul>
            {entries.map((e, i) => (
              <li key={i} className={e.unconfirmed ? "maybe" : ""} style={{ "--cal": e.color || "var(--muted)" } as CSSProperties}>
                <time>{e.at ? [e.at, e.end].filter(Boolean).join(" - ") : W.all_day}</time>
                <b>{e.title}</b>
                <span>{e.source || W.kinds[e.kind] || W.hub}</span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
