import type { Message } from "@diablo/hub";
import { memo } from "react";
import { Blocks, knownBlocks } from "../../blocks";
import { AboutArtifact } from "../../blocks/artifact";
import { clock, fullDate } from "../../lib/format";
import { blocksOf, notesOf, stepsOf } from "../../lib/messages";
import type { Row } from "../../lib/versions";
import { Icon } from "../../ui/Icon";
import { Markdown } from "../../ui/Markdown";
import { filesIn, SentFiles } from "../attach/Sent";
import { Actions, type OnMessage } from "./Actions";
import { nameOf, Quote } from "./Quote";
import { Steps } from "./Steps";
import { WORDS } from "./words";

/** A reply that never came: he stopped it, or it went wrong. The hub stores what went wrong as text. */
function outcome(message: Message): "stopped" | "failed" | null {
  if (message.role !== "assistant") return null;
  if (message.meta?.stopped) return "stopped";
  return message.meta?.failed ? "failed" : null;
}

const NO_WORDS = "That failed: stopped";

/** One stored message in the conversation. */
export const Entry = memo(function Entry({ row, busy, on }: { row: Row; busy: boolean; on: OnMessage }) {
  const { message } = row;
  const blocks = blocksOf(message);
  const role = message.role === "user" || message.role === "assistant" ? message.role : "system";
  const milim = role === "assistant" && message.meta?.persona === "milim";
  const ended = outcome(message);
  const text = ended === "stopped" && message.text === NO_WORDS ? "" : message.text;
  return (
    <article className={`msg ${role}${milim ? " milim" : ""}`} data-id={message.id}>
      <div className="gutter">
        {role === "system" ? null : <span className="who">{nameOf(message)}</span>}
        <time title={fullDate(message.ts)} dateTime={new Date(message.ts * 1000).toISOString()}>
          {clock(message.ts)}
        </time>
      </div>
      <div className="msgbody">
        {role === "user" ? (
          <>
            <AboutArtifact about={message.meta?.about} />
            <Quote meta={message.meta} />
            <div className="you">{message.text}</div>
            <SentFiles files={filesIn(message.meta)} />
          </>
        ) : role === "assistant" ? (
          <>
            {text ? <Markdown source={text} /> : null}
            <Steps steps={stepsOf(message)} notes={notesOf(message)} />
            {knownBlocks(blocks).length ? (
              <div className="results">
                <Blocks blocks={blocks} />
              </div>
            ) : null}
            {ended ? (
              <div className={`ended ${ended}`}>
                {ended === "stopped" || !text ? <span>{WORDS[ended]}</span> : null}
                {row.message.id === row.root ? (
                  <button type="button" className="button small" disabled={busy} onClick={() => on.retry(message)}>
                    <Icon name="retry" size={14} /> {WORDS.retry}
                  </button>
                ) : null}
              </div>
            ) : null}
          </>
        ) : (
          <div className="sysline">{message.text}</div>
        )}
      </div>
      {role === "system" ? null : <Actions row={row} busy={busy} on={on} text={text} ended={ended !== null} />}
    </article>
  );
});
