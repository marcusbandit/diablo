import { Icon } from "../../ui/Icon";
import { called, Lasted } from "./LiveTalk";
import { useLive } from "./useLive";
import { WORDS as W } from "./words";

const PAGE: Record<string, string> = { call: "#/calls", meeting: "#/meetings" };

/** On every page while he talks with somebody, and one tap from the words. The page of the talk itself shows more than this. */
export function LiveStrip({ route }: { route: string }) {
  const talk = useLive()[0];
  const page = talk ? PAGE[talk.kind] : undefined;
  if (!talk || !page || route === page) return null;
  return (
    <a className="talk-strip" href={page}>
      <Icon name={talk.kind === "call" ? "call" : "meeting"} size={16} />
      <span>{called(talk)}</span>
      {talk.began ? <Lasted since={talk.began} /> : null}
      <b>{W.open}</b>
    </a>
  );
}
