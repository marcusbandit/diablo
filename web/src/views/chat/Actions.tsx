import type { Message } from "@diablo/hub";
import { useEffect, useRef, useState } from "react";
import { readAloud, stopReading, useReading } from "../../lib/aloud";
import { copyText } from "../../lib/copy";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import type { Row } from "../../lib/versions";
import { Icon } from "../../ui/Icon";
import { PinAct } from "../pins/pins";
import { WORDS } from "./words";

export type OnMessage = {
  edit: (message: Message) => void;
  retry: (message: Message) => void;
  reply: (message: Message) => void;
  /** Shows another version: the newest one's id, and the one to show. */
  version: (root: number, id: number) => void;
};

function Act({ name, label, onClick, disabled, on }: { name: string; label: string; onClick: () => void; disabled?: boolean; on?: boolean }) {
  return (
    <button type="button" className={`msgact ${on ? "on" : ""}`} title={label} aria-label={label} onClick={onClick} disabled={disabled}>
      <Icon name={name} size={15} />
    </button>
  );
}

/** What he can do with one message. `busy` while a reply runs here: nothing is replaced under it.
 * A reply that `ended` early has its own Retry. */
export function Actions({ row, busy, on, text, ended }: { row: Row; busy: boolean; on: OnMessage; text: string; ended: boolean }) {
  const { hub } = useHub();
  const toast = useToast();
  const { message, root, at, ids } = row;
  const his = message.role === "user";
  const newest = message.id === root;
  const answers = !his && message.meta?.pushed === undefined;
  const reading = useReading() === message.id;
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  // Another version, or an answer again, takes the button to stop it away.
  useEffect(() => () => stopReading(message.id), [message.id]);

  const copy = async () => {
    if (!(await copyText(text))) return;
    setCopied(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setCopied(false), 2000);
  };
  const read = () => {
    if (reading) stopReading();
    else readAloud(hub, message.id, message.text, message.meta?.persona as string | undefined).catch((e) => toast(errorText(e), "fail"));
  };

  return (
    <div className={`msgacts ${reading || copied ? "held" : ""}`}>
      {ids.length > 1 ? (
        <span className="versions">
          <Act name="back" label={WORDS.older} disabled={at <= 1} onClick={() => on.version(root, ids[at - 2])} />
          <span className="mono">
            {at} / {ids.length}
          </span>
          <Act name="chevron" label={WORDS.newer} disabled={at >= ids.length} onClick={() => on.version(root, ids[at])} />
        </span>
      ) : null}
      {text ? <Act name={copied ? "done" : "copy"} label={copied ? WORDS.copied : WORDS.copy} onClick={copy} /> : null}
      {newest && his ? <Act name="edit" label={WORDS.edit} disabled={busy} onClick={() => on.edit(message)} /> : null}
      {newest && answers && !ended ? <Act name="retry" label={WORDS.retry} disabled={busy} onClick={() => on.retry(message)} /> : null}
      {newest && text ? <Act name="reply" label={WORDS.reply} onClick={() => on.reply(message)} /> : null}
      {newest && text ? <PinAct message={message} /> : null}
      {!his && text && !ended ? <Act name={reading ? "stop" : "speaking"} label={reading ? WORDS.stopReading : WORDS.readAloud} onClick={read} on={reading} /> : null}
    </div>
  );
}
