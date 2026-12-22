import type { Message } from "@diablo/hub";
import { Blocks, knownBlocks } from "../../blocks";
import { AboutArtifact } from "../../blocks/artifact";
import { clock, fullDate } from "../../lib/format";
import { blocksOf, stepsOf } from "../../lib/messages";
import { Markdown } from "../../ui/Markdown";
import { SentFiles } from "./SentFiles";
import { Steps } from "./Steps";

/** One stored message in the conversation. */
export function Entry({ message }: { message: Message }) {
  const blocks = blocksOf(message);
  const role = message.role === "user" || message.role === "assistant" ? message.role : "system";
  const milim = role === "assistant" && message.meta?.persona === "milim";
  return (
    <article className={`msg ${role}${milim ? " milim" : ""}`}>
      <div className="gutter">
        {role === "system" ? null : <span className="who">{role === "user" ? "You" : milim ? "Milim" : "Diablo"}</span>}
        <time title={fullDate(message.ts)} dateTime={new Date(message.ts * 1000).toISOString()}>
          {clock(message.ts)}
        </time>
      </div>
      <div className="msgbody">
        {role === "user" ? (
          <>
            <AboutArtifact about={message.meta?.about} />
            <div className="you">{message.text}</div>
            <SentFiles meta={message.meta} />
          </>
        ) : role === "assistant" ? (
          <>
            {message.text ? <Markdown source={message.text} /> : null}
            <Steps steps={stepsOf(message)} />
            {knownBlocks(blocks).length ? (
              <div className="results">
                <Blocks blocks={blocks} />
              </div>
            ) : null}
          </>
        ) : (
          <div className="sysline">{message.text}</div>
        )}
      </div>
    </article>
  );
}
