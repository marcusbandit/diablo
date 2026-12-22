import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { ARTIFACT_WORDS as W } from "../../lib/artifactWords";
import { BESIDE, closeArtifact, useOpenArtifact } from "../../lib/openArtifact";
import { Viewer } from "./Viewer";

const KEY = "diablo.artifact-width";
const SMALLEST = 380;

function readWidth(): number | null {
  try {
    return Number(localStorage.getItem(KEY)) || null;
  } catch {
    return null;
  }
}

function writeWidth(width: number): void {
  try {
    localStorage.setItem(KEY, String(width));
  } catch {
    // the width is then only kept while the app is open
  }
}

function useMedia(query: string): boolean {
  return useSyncExternalStore(
    (changed) => {
      const media = window.matchMedia(query);
      media.addEventListener("change", changed);
      return () => media.removeEventListener("change", changed);
    },
    () => window.matchMedia(query).matches,
  );
}

/** Takes what lies under `pane` out of reach of Tab and a screen reader, up to `until` or the whole page. Toasts stay. */
function cover(pane: Element, until: Element | null): () => void {
  const under: HTMLElement[] = [];
  for (let at: Element = pane; at !== until && at.parentElement && at !== document.body; at = at.parentElement)
    for (const other of at.parentElement.children)
      if (other !== at && other instanceof HTMLElement && !other.inert && !other.matches("dialog, script, [role=status]")) under.push(other);
  for (const other of under) other.inert = true;
  return () => {
    for (const other of under) other.inert = false;
  };
}

/** The room he is in, and beside it the artifact that is open. Going to another room closes it. */
export function BesideChat({ place, section, chat, children }: { place: string; section: string; chat: boolean; children: ReactNode }) {
  const open = useOpenArtifact();
  const [full, setFull] = useState(false);
  const [width, setWidth] = useState(readWidth);
  const [dragging, setDragging] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const pane = useRef<HTMLElement>(null);

  useEffect(() => closeArtifact, [place]);
  useEffect(() => setFull(false), [open?.id]);
  // The keys go to what he opened, and back to where they were when it closes.
  const from = useRef<Element | null>(null);
  useEffect(() => {
    if (!open?.byHim) return;
    if (!pane.current?.contains(document.activeElement)) from.current = document.activeElement;
    pane.current?.focus({ preventScroll: true });
  }, [open]);
  const beside = useMedia(BESIDE);
  const narrow = useMedia("(max-width: 760px)");
  const isOpen = open !== null;
  useEffect(() => {
    if (!isOpen || !pane.current) return;
    if (full || !beside) return cover(pane.current, full || narrow ? null : box.current);
  }, [isOpen, full, beside, narrow]);
  useEffect(() => {
    if (isOpen) return () => {
      const back = from.current;
      from.current = null;
      if (back instanceof HTMLElement && back.isConnected && (!document.activeElement || document.activeElement === document.body)) back.focus({ preventScroll: true });
    };
  }, [isOpen]);

  // Where the viewer covers the room, the browser's back closes it and stays in the room.
  useEffect(() => {
    if (!isOpen || beside) return;
    window.history.pushState({ artifact: true }, "");
    window.addEventListener("popstate", closeArtifact);
    return () => {
      window.removeEventListener("popstate", closeArtifact);
      if (window.history.state?.artifact) window.history.back();
    };
  }, [isOpen, beside]);

  const leave = useCallback(() => {
    if (full) setFull(false);
    else closeArtifact();
  }, [full]);
  useEffect(() => {
    if (!open) return;
    const key = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || document.querySelector("dialog[open]")) return;
      if (full || pane.current?.contains(document.activeElement)) leave();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [open, full, leave]);

  const fits = (wide: number) => Math.round(Math.max(SMALLEST, Math.min(wide, (box.current?.clientWidth ?? 1200) - SMALLEST)));
  const onDrag = (e: PointerEvent) => {
    if (dragging && box.current) setWidth(fits(box.current.getBoundingClientRect().right - e.clientX));
  };
  const onDrop = () => {
    setDragging(false);
    if (width) writeWidth(width);
  };
  const onKey = (e: KeyboardEvent) => {
    const step = { ArrowLeft: 32, ArrowRight: -32 }[e.key];
    if (!step || !pane.current) return;
    e.preventDefault();
    const next = fits(pane.current.offsetWidth + step);
    setWidth(next);
    writeWidth(next);
  };

  return (
    <div className={`beside ${open ? "open" : ""} ${dragging ? "dragging" : ""}`} ref={box} style={width ? ({ "--pane": `${width}px` } as React.CSSProperties) : undefined}>
      <div className="besidemain">{children}</div>
      {open ? (
        <>
          <div
            className="besidegrip"
            role="separator"
            aria-orientation="vertical"
            aria-label={W.resize}
            tabIndex={0}
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              setDragging(true);
            }}
            onPointerMove={onDrag}
            onPointerUp={onDrop}
            onPointerCancel={onDrop}
            onKeyDown={onKey}
          />
          <aside className={`artpane ${full ? "full" : ""}`} aria-label={W.viewer} ref={pane} tabIndex={-1}>
            <Viewer key={open.id} id={open.id} version={open.version} ask={open} section={section} chat={chat} full={full} onFull={() => setFull((f) => !f)} onEscape={leave} onClose={closeArtifact} />
          </aside>
        </>
      ) : null}
    </div>
  );
}

/** An artifact in a window of its own. */
export function ArtifactAlone({ id, version, section, onLeave }: { id: string; version: number | null; section: string; onLeave: () => void }) {
  return (
    <main className="artalone">
      <Viewer id={id} version={version} section={section} alone onClose={() => (window.opener ? window.close() : onLeave())} />
    </main>
  );
}
