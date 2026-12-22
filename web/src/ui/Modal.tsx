import { useEffect, useRef, type ReactNode } from "react";

/** A dialog over the page: it keeps the focus, and Escape or a click beside it closes it. */
export function Modal({ label, className = "", onClose, children }: { label: string; className?: string; onClose: () => void; children: ReactNode }) {
  const box = useRef<HTMLDialogElement>(null);
  /** The browser closes it by itself on a second Escape. When the page still wants it, it opens again. */
  const closed = () => {
    if (box.current?.open) return;
    onClose();
    requestAnimationFrame(() => box.current && !box.current.open && box.current.showModal());
  };
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const before = document.activeElement;
    el.showModal();
    return () => {
      el.close();
      if (before instanceof HTMLElement && before.isConnected) before.focus();
    };
  }, []);
  return (
    <dialog
      ref={box}
      className={`modal ${className}`}
      aria-label={label}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClose={closed}
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="modal-box">{children}</div>
    </dialog>
  );
}
