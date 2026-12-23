import type { Talk } from "@diablo/hub";
import { useState, type ReactNode } from "react";
import { ago } from "../../lib/format";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Lines } from "./Lines";
import { WORDS as W } from "./words";

type Props = { title: string; pill?: string; running?: boolean; side: string; at: number; now: number; dialogue: string; actions?: ReactNode; children: ReactNode };

/** One conversation of the past, a call or a meeting. A tap opens what came of it and what was said. */
export function PastTalk({ title, pill, running, side, at, now, dialogue, actions, children }: Props) {
  const { hub } = useHub();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [talk, setTalk] = useState<Talk | null>(null);
  const show = () => {
    setOpen(!open);
    if (!open && dialogue) hub.talk(dialogue).then(setTalk, (e: unknown) => toast(errorText(e), "fail"));
  };
  const forget = async () => {
    try {
      await hub.forgetTalk(dialogue);
      setTalk(await hub.talk(dialogue));
      toast(W.forgotten);
    } catch (e) {
      toast(errorText(e), "fail");
    }
  };
  return (
    <li className="call-row">
      <button type="button" className="call-open" aria-expanded={open} onClick={show}>
        <span className="web-title">
          {title}
          {pill ? <span className={`status-pill plan-state ${running ? "" : "muted"}`}>{pill}</span> : null}
        </span>
        <span className="web-site">{side}</span>
        <time dateTime={new Date(at * 1000).toISOString()}>{ago(at, now)}</time>
        <Icon name="chevron" size={13} />
      </button>
      {open ? (
        <div className="call-said">
          <p>{children}</p>
          {actions}
          {talk?.lines.length ? (
            <>
              <Lines talk={talk} />
              {talk.live ? null : (
                <button type="button" className="button small" onClick={() => void forget()}>
                  {W.forget}
                </button>
              )}
            </>
          ) : talk ? (
            <span className="web-site">{W.no_words}</span>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}
