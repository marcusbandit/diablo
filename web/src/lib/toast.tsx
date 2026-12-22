import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";

type Action = { label: string; run: () => void };
type Toast = { id: number; text: string; tone: "ok" | "fail"; action?: Action };
const ToastContext = createContext<(text: string, tone?: Toast["tone"], action?: Action) => void>(() => {});

export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(1);
  const show = useCallback((text: string, tone: Toast["tone"] = "ok", action?: Action) => {
    const id = next.current++;
    setToasts((t) => [...t.slice(-2), { id, text, tone, action }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), action ? 9000 : 4500);
  }, []);
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.tone}`} onClick={() => setToasts((all) => all.filter((x) => x.id !== t.id))} title="Dismiss">
            {t.text}
            {t.action ? (
              <button type="button" className="button small" onClick={t.action.run}>
                {t.action.label}
              </button>
            ) : null}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
