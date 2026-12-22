import { type BrowserTouch, type BrowserView, StreamParts } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { newer, pressed, sizeFor, TouchLine, within } from "./touch";
import { WORDS } from "./words";

const L = WORDS.live;
const MOVED = 8;
const AGAIN_MS = 1200;
const LEAVE_MS = 5000;

/** The page of his browser in the owner's hands: what he sees is live, and his clicks, scrolling and typing go to it. */
export function Live({ conv, address, leave: left = false, onEnd }: { conv: string; address?: string; leave?: boolean; onEnd: (done: boolean) => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const room = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const [view, setView] = useState<BrowserView | null>(null);
  const [drawn, setDrawn] = useState(false);
  const [error, setError] = useState("");
  const [words, setWords] = useState("");
  const [leaving, setLeaving] = useState(false);
  const hold = useRef("");
  const line = useRef<TouchLine>(null);
  const told = useCallback((next: BrowserView) => setView((held) => newer(held, next)), []);

  useEffect(() => {
    const stop = new AbortController();
    /** Whether it is worth reading again: a page that is gone or no longer his is not. */
    const read = async (): Promise<boolean> => {
      const { uri, headers } = hub.browserStream(conv, hold.current);
      const reply = await fetch(uri, { headers, signal: stop.signal, cache: "no-store" });
      if (!reply.ok || !reply.body) {
        setError(((await reply.json().catch(() => ({}))) as { detail?: string }).detail || L.lost);
        return reply.status >= 500;
      }
      const parts = new StreamParts();
      const reader = reply.body.getReader();
      for (;;) {
        const { done, value } = await reader.read();
        if (done) return true;
        const came = parts.push(value);
        for (const each of came) if (each.headers["content-type"] === "application/json" && !stop.signal.aborted) told(JSON.parse(new TextDecoder().decode(each.body)) as BrowserView);
        const last = came.filter((each) => each.headers["content-type"] === "image/jpeg").at(-1);
        if (!last) continue;
        const picture = await createImageBitmap(new Blob([last.body], { type: "image/jpeg" }));
        const el = canvas.current;
        if (el && !stop.signal.aborted) {
          if (el.width !== picture.width || el.height !== picture.height) Object.assign(el, { width: picture.width, height: picture.height });
          el.getContext("2d")?.drawImage(picture, 0, 0);
          setDrawn(true);
          setError("");
        }
        picture.close();
      }
    };
    void (async () => {
      await new Promise(requestAnimationFrame);
      const size = sizeFor(room.current?.clientWidth ?? 0, window.innerHeight);
      if (stop.signal.aborted) return;
      try {
        const taken = await hub.takeBrowser({ conv, ...size, ...(address ? { address } : {}) });
        hold.current = taken.hold;
        if (stop.signal.aborted) return void hub.leaveBrowser(conv, taken.hold).catch(() => undefined);
        setView(taken);
      } catch (e) {
        if (!stop.signal.aborted) setError(errorText(e));
        return;
      }
      while (!stop.signal.aborted) {
        try {
          if (!(await read())) return;
        } catch (e) {
          if (!stop.signal.aborted) setError(errorText(e));
        }
        await new Promise((r) => setTimeout(r, AGAIN_MS));
      }
    })();
    return () => stop.abort();
  }, [hub, conv, address, told]);

  const touch = useCallback(
    (what: BrowserTouch) => {
      line.current ??= new TouchLine(async (next) => {
        try {
          told(await hub.touchBrowser(conv, hold.current, next));
        } catch (e) {
          toast(errorText(e), "fail");
        }
      });
      line.current.push(what);
    },
    [hub, conv, toast, told],
  );
  const scroll = useCallback((x: number, y: number, dx: number, dy: number) => touch({ do: "scroll", x, y, dx, dy }), [touch]);
  const placed = useCallback((e: { clientX: number; clientY: number }) => {
    const box = canvas.current!.getBoundingClientRect();
    return { x: (e.clientX - box.left) / box.width, y: (e.clientY - box.top) / box.height, scale: canvas.current!.width / box.width };
  }, []);
  useEffect(() => {
    const el = canvas.current;
    if (!el) return;
    const turned = (e: WheelEvent) => {
      e.preventDefault();
      const { x, y } = placed(e);
      const by = e.deltaMode === 1 ? 33 : 1;
      scroll(x, y, e.deltaX * by, e.deltaY * by);
    };
    el.addEventListener("wheel", turned, { passive: false });
    return () => el.removeEventListener("wheel", turned);
  }, [placed, scroll]);

  const finger = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const writes = view?.writes ?? "";
  useEffect(() => {
    setWords("");
    if (writes && matchMedia("(pointer: coarse)").matches) field.current?.focus();
  }, [writes, view?.field, view?.address]);

  const leave = async (done: boolean) => {
    setLeaving(true);
    await line.current?.finish(LEAVE_MS);
    if (hold.current) await within(LEAVE_MS, hub.leaveBrowser(conv, hold.current));
    onEnd(done);
  };
  useEffect(() => {
    if (left) void leave(false);
  }, [left]);

  return (
    <section className="web-live" ref={room} aria-label={WORDS.title}>
      <header>
        <button type="button" className="icon-btn" disabled={!view} onClick={() => touch({ do: "back" })} title={L.back} aria-label={L.back}>
          <Icon name="back" size={16} />
        </button>
        <button type="button" className="icon-btn" disabled={!view} onClick={() => touch({ do: "reload" })} title={L.reload} aria-label={L.reload}>
          <Icon name="retry" size={16} />
        </button>
        <span className="web-where">{view?.address ?? address ?? ""}</span>
        <button type="button" className="button small" disabled={leaving} onClick={() => void leave(false)}>
          {L.cancel}
        </button>
        <button type="button" className="button primary small" disabled={leaving || !view} onClick={() => void leave(true)}>
          {L.done}
        </button>
      </header>
      {error ? (
        <div className="plan-trouble" role="alert">
          {error}
        </div>
      ) : null}
      <div className="web-glass" data-drawn={drawn}>
        {drawn || error ? null : <span className="web-opening">{L.opening}</span>}
        <canvas
          ref={canvas}
          tabIndex={0}
          role="application"
          aria-label={view?.title || L.page}
          onPointerDown={(e) => {
            finger.current = { x: e.clientX, y: e.clientY, moved: false };
            e.currentTarget.setPointerCapture(e.pointerId);
          }}
          onPointerMove={(e) => {
            const from = finger.current;
            if (!from || e.pointerType === "mouse") return;
            const dx = from.x - e.clientX;
            const dy = from.y - e.clientY;
            if (!from.moved && Math.hypot(dx, dy) < MOVED) return;
            finger.current = { x: e.clientX, y: e.clientY, moved: true };
            const { x, y, scale } = placed(e);
            scroll(x, y, dx * scale, dy * scale);
          }}
          onPointerUp={(e) => {
            const from = finger.current;
            finger.current = null;
            if (!from || from.moved || e.button) return;
            const { x, y } = placed(e);
            setWords("");
            touch({ do: "tap", x, y });
          }}
          onPointerCancel={() => (finger.current = null)}
          onKeyDown={(e) => {
            const what = pressed(e);
            if (!what) return;
            e.preventDefault();
            touch(what);
          }}
          onPaste={(e) => {
            const text = e.clipboardData.getData("text/plain");
            if (text) touch({ do: "type", text });
          }}
        />
        {view?.dialog ? (
          <div className="web-dialog" role="alertdialog" aria-label={view.dialog.text}>
            <p>{view.dialog.text}</p>
            <div className="buttons">
              <button type="button" className="button primary small" onClick={() => touch({ do: "answer", yes: true })}>
                {L.yes}
              </button>
              {view.dialog.kind === "alert" ? null : (
                <button type="button" className="button small" onClick={() => touch({ do: "answer", yes: false })}>
                  {L.no}
                </button>
              )}
            </div>
          </div>
        ) : null}
      </div>
      {writes ? (
        <form
          className="web-write"
          autoComplete="off"
          onSubmit={(e) => {
            e.preventDefault();
            const text = words;
            setWords("");
            touch(text ? { do: "type", text } : { do: "key", text: "Enter" });
          }}
        >
          <input ref={field} className="input" type={writes === "secret" ? "password" : "text"} autoComplete="off" autoCapitalize="off" spellCheck={false} aria-label={L.write} placeholder={L.write} value={words} onChange={(e) => setWords(e.target.value)} />
          <button type="submit" className="button">
            {words ? L.put : L.enter}
          </button>
        </form>
      ) : null}
    </section>
  );
}
