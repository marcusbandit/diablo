import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";

const GAP = 8;

/** A button with a panel over the page. The browser closes it on Escape or a click elsewhere and hands the focus back. */
export function Popover({
  face,
  className,
  title,
  now,
  disabled,
  children,
}: {
  face: ReactNode;
  className: string;
  title: string;
  /** What is picked, for a screen reader, which hears the label in place of the face. */
  now?: string;
  disabled?: boolean;
  children: (close: () => void) => ReactNode;
}) {
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const id = useId();
  const [open, setOpen] = useState(false);

  const place = useCallback(() => {
    const at = button.current?.getBoundingClientRect();
    const el = panel.current;
    if (!at || !el) return;
    const width = Math.min(340, window.innerWidth - 2 * GAP);
    const above = at.top - 2 * GAP;
    const below = window.innerHeight - at.bottom - 2 * GAP;
    const up = above > below;
    const start = at.left + at.right > window.innerWidth ? at.right - width : at.left;
    const left = Math.min(Math.max(GAP, start), window.innerWidth - width - GAP);
    Object.assign(el.style, {
      width: `${width}px`,
      left: `${left}px`,
      top: up ? "auto" : `${at.bottom + GAP}px`,
      bottom: up ? `${window.innerHeight - at.top + GAP}px` : "auto",
      maxHeight: `${Math.min(480, up ? above : below)}px`,
    });
  }, []);

  useEffect(() => {
    if (!open) return;
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open, place]);

  const close = useCallback(() => panel.current?.hidePopover(), []);

  return (
    <>
      <button
        ref={button}
        type="button"
        className={className}
        title={title}
        aria-label={now ? `${title}: ${now}` : title}
        aria-haspopup="dialog"
        aria-expanded={open}
        disabled={disabled}
        popoverTarget={id}
      >
        {face}
      </button>
      <div
        ref={panel}
        id={id}
        popover="auto"
        role="dialog"
        aria-label={title}
        className="set-pop"
        onBeforeToggle={(e) => {
          if (e.newState === "open") place();
        }}
        onToggle={(e) => setOpen(e.newState === "open")}
        onKeyDown={(e) => e.stopPropagation()}
      >
        {open ? children(close) : null}
      </div>
    </>
  );
}
