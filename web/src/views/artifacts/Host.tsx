import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { ARTIFACT_WORDS as W } from "../../lib/artifactWords";
import { closeArtifact, useOpenArtifact } from "../../lib/openArtifact";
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

/** The room he is in, and beside it the artifact that is open. Going to another room closes it. */
export function BesideChat({ place, section, children }: { place: string; section: string; children: ReactNode }) {
  const open = useOpenArtifact();
  const [full, setFull] = useState(false);
  const [width, setWidth] = useState(readWidth);
  const [dragging, setDragging] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const pane = useRef<HTMLElement>(null);

  useEffect(() => closeArtifact, [place]);
  useEffect(() => setFull(false), [open?.id]);
  useEffect(() => {
    if (open?.byHim) pane.current?.focus({ preventScroll: true });
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const key = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || document.querySelector("dialog[open]")) return;
      if (full) setFull(false);
      else if (pane.current?.contains(document.activeElement)) closeArtifact();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [open, full]);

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
            <Viewer key={open.id} id={open.id} version={open.version} ask={open} section={section} full={full} onFull={() => setFull((f) => !f)} onClose={closeArtifact} />
          </aside>
        </>
      ) : null}
    </div>
  );
}

/** An artifact in a window of its own. */
export function ArtifactAlone({ id, section, onLeave }: { id: string; section: string; onLeave: () => void }) {
  return (
    <main className="artalone">
      <Viewer id={id} version={null} section={section} alone onClose={() => (window.opener ? window.close() : onLeave())} />
    </main>
  );
}
