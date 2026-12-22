import { HubError, type OnlineLook } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useState } from "react";
import { copyText } from "../../lib/copy";
import { errorText, useHub } from "../../lib/hub";
import { ONLINE_WORDS as W } from "../../lib/onlineWords";
import { useToast } from "../../lib/toast";
import { ApprovalDetail } from "../../ui/ApprovalDetail";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { OutPage } from "../../ui/OutPage";

/** An address people can open, with what he does with it. */
export function Address({ url }: { url: string }) {
  const toast = useToast();
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    if (!(await copyText(url))) return toast(W.copy_failed, "fail");
    setCopied(true);
    setTimeout(() => setCopied(false), 1400);
  };
  const said = copied ? W.copied : W.copy;
  return (
    <span className="out-address">
      <a href={url} target="_blank" rel="noopener noreferrer">
        {url.replace(/^https:\/\/|\/$/g, "")}
      </a>
      <button type="button" className="ghost arttool" aria-label={said} title={said} onClick={copy}>
        <Icon name={copied ? "done" : "copy"} size={16} />
      </button>
    </span>
  );
}

/** Exactly what goes online, before it does. The hub refuses anything but what is on the screen here. */
export function PutOnline({ artifact, version, onClose, onSetUp }: { artifact: string; version?: number; onClose: () => void; onSetUp?: () => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const [look, setLook] = useState<OnlineLook | null>(null);
  const [error, setError] = useState<{ text: string; off: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const see = useCallback(async () => {
    setError(null);
    try {
      setLook(await hub.onlineLook(artifact, version));
    } catch (e) {
      // The routes of a part that is not set up are not there.
      setError({ text: errorText(e), off: e instanceof HubError && e.status === 404 });
    }
  }, [hub, artifact, version]);
  useEffect(() => {
    void see();
  }, [see]);
  const known = useMemo(() => (look ? { page: look.page, kind: look.kind } : undefined), [look]);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (e) {
      toast(errorText(e), "fail");
      if (e instanceof HubError && e.status === 409) await see();
    } finally {
      setBusy(false);
    }
  };
  const put = (seen: OnlineLook) =>
    run(async () => {
      await hub.putOnline(artifact, seen.version, seen.mark);
      setDone(seen.address);
    });
  const down = () =>
    run(async () => {
      await hub.takeDown(artifact);
      toast(W.is_down);
      onClose();
    });

  return (
    <Modal label={W.put} className="out-modal" onClose={onClose}>
      <header className="out-head">
        <h2>{done ? W.is_online : (look?.question ?? W.put)}</h2>
        <button type="button" className="ghost arttool" aria-label={W.close} title={W.close} onClick={onClose}>
          <Icon name="close" size={17} />
        </button>
      </header>
      {done ? (
        <>
          <Address url={done} />
          <div className="out-go">
            <a className="button primary" href={done} target="_blank" rel="noopener noreferrer">
              {W.open}
              <Icon name="open" size={14} />
            </a>
          </div>
        </>
      ) : error ? (
        <>
          <div className="plan-trouble" role="alert">
            {error.text}
          </div>
          <div className="out-go">
            {error.off && onSetUp ? (
              <button type="button" className="button primary" onClick={onSetUp}>
                {W.set_up}
              </button>
            ) : (
              <button type="button" className="button" onClick={() => void see()}>
                {W.retry}
              </button>
            )}
          </div>
        </>
      ) : !look ? (
        <div className="empty-card" role="status">
          {W.looking}
        </div>
      ) : (
        <>
          <div className="out-card">
            <ApprovalDetail approval={{ fields: look.fields, body: look.body }} />
          </div>
          <div className="out-go">
            <button type="button" className="button primary" disabled={busy} onClick={() => void put(look)}>
              {look.online ? W.replace : W.put}
            </button>
            <OutPage artifact={artifact} version={look.version} known={known} />
            {look.online ? (
              <button type="button" className="button" disabled={busy} onClick={() => void down()}>
                {W.down}
              </button>
            ) : null}
          </div>
        </>
      )}
    </Modal>
  );
}
