import type { GroupLine } from "@diablo/hub";
import type { CSSProperties } from "react";
import { Blocks, knownBlocks } from "../../blocks";
import { clock, fullDate } from "../../lib/format";
import { Markdown } from "../../ui/Markdown";
import { WORDS as W } from "./words";

/** One thing said in the room, in the colour of who said it, or in Diablo's own without one. */
export function Line({ line, tone }: { line: GroupLine; tone?: string }) {
  const his = line.who === "him";
  return (
    <article className={`msg ${his ? "user" : "assistant"}`} style={tone ? ({ "--diablo": tone } as CSSProperties) : undefined}>
      <div className="gutter">
        <span className="who">{his ? W.you : line.name}</span>
        <time title={fullDate(line.at)} dateTime={new Date(line.at * 1000).toISOString()}>
          {clock(line.at)}
        </time>
      </div>
      <div className="msgbody">
        {his ? <div className="you">{line.text}</div> : line.text ? <Markdown source={line.text} /> : null}
        {knownBlocks(line.objects).length ? (
          <div className="results">
            <Blocks blocks={line.objects} />
          </div>
        ) : null}
        {line.problem ? (
          <div className="ended failed">
            <span>{line.problem}</span>
          </div>
        ) : null}
      </div>
    </article>
  );
}
