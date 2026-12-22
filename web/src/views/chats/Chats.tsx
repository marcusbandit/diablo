import type { ChatApp, ChatApps } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { ChatCard } from "./ChatCard";
import { ChatSetUp } from "./ChatSetUp";
import { WORDS as W } from "./words";

/** The chat apps he can write to Diablo in, and how each is set up. */
export function Chats() {
  const { hub, link } = useHub();
  const toast = useToast();
  const [list, setList] = useState<ChatApp[] | null>(null);
  const [error, setError] = useState("");
  const [left, setLeft] = useState("");
  const [open, setOpen] = useState<{ id: string; pairing: boolean } | null>(null);
  const asked = useRef(0);

  const reload = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const found = await hub.chatApps();
      if (mine !== asked.current) return;
      setList(found);
      setError("");
    } catch (e) {
      if (mine === asked.current) setError(errorText(e));
    }
  }, [hub]);
  /** One change, whose answer is the list. */
  const change = useCallback(async (work: () => Promise<ChatApps>) => {
    const mine = ++asked.current;
    const found = await work();
    if (mine === asked.current) setList(found.apps);
    setLeft(found.left);
  }, []);
  useEffect(() => {
    if (link === "live" || !asked.current) void reload();
  }, [link, reload]);
  useHubEvents((e) => {
    if (e.kind === "chats") void reload();
  });

  const app = open && list?.find((each) => each.id === open.id);
  return (
    <div className="page nod-page">
      <div className="pagehead">
        <h1>{W.title}</h1>
      </div>
      {error ? (
        <div className="plan-trouble" role="alert">
          {error}
        </div>
      ) : null}
      {left ? (
        <div className="plan-trouble" role="alert">
          {left}
        </div>
      ) : null}
      {list ? (
        <div className="stack-list">
          {list.map((each) => (
            <ChatCard
              key={each.id}
              app={each}
              onSetUp={(pairing) => setOpen({ id: each.id, pairing })}
              onChange={async (work) => {
                try {
                  await change(work);
                  return true;
                } catch (e) {
                  toast(errorText(e), "fail");
                  return false;
                }
              }}
              onDelivery={async (value) => {
                try {
                  await hub.putSetting(`delivery.${each.id}`, value);
                } catch (e) {
                  toast(errorText(e), "fail");
                }
                await reload();
              }}
            />
          ))}
        </div>
      ) : error ? null : (
        <div className="empty-card">{W.loading}</div>
      )}
      {app ? <ChatSetUp key={app.id} app={app} pairing={open.pairing} onChange={change} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}
