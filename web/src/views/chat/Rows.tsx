import type { Message } from "@diablo/hub";
import { Fragment } from "react";
import { day, fullDate, sameDay } from "../../lib/format";
import { Entry } from "./Entry";

/** The stored messages with a line between days. */
export function Rows({ messages }: { messages: Message[] }) {
  return messages.map((m, i) => {
    const prev = messages[i - 1];
    return (
      <Fragment key={m.id}>
        {!prev || !sameDay(prev.ts, m.ts) ? (
          <div className="daysep">
            <span title={fullDate(m.ts)}>{day(m.ts)}</span>
          </div>
        ) : null}
        <Entry message={m} />
      </Fragment>
    );
  });
}
