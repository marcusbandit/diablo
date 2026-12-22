import { useEffect, useRef, useState } from "react";
import { desktop, shortcutFrom, shortcutWords, type DesktopState } from "../../lib/desktop";
import { errorText } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Card, Line, Switch } from "./rows";
import { W } from "./words";

/** The app around the page: how it starts, the keys that bring it up, its version and its hub. */
export function DesktopSettings() {
  const app = useRef(desktop()).current;
  const toast = useToast();
  const [now, setNow] = useState<DesktopState | null>(null);
  const [pressing, setPressing] = useState(false);
  const [leaving, setLeaving] = useState(false);

  const take = (work: Promise<DesktopState> | undefined) => work?.then(setNow, (e) => toast(errorText(e), "fail"));

  useEffect(() => {
    void take(app?.read());
    return app?.watch(setNow);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [app]);

  useEffect(() => {
    if (!pressing || !now) return;
    const press = (e: KeyboardEvent) => {
      e.preventDefault();
      e.stopPropagation();
      if (e.key === "Escape") return setPressing(false);
      const shortcut = e.key === "Backspace" ? "" : shortcutFrom(e, now.platform === "darwin");
      if (shortcut === null) return;
      setPressing(false);
      void take(app?.change({ shortcut }));
    };
    window.addEventListener("keydown", press, true);
    return () => window.removeEventListener("keydown", press, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [app, pressing, now?.platform]);

  if (!app || !now) return null;
  return (
    <Card title={W.thisComputer}>
      <Switch label={W.login} on={now.login} onFlip={() => void take(app.change({ login: !now.login }))} />
      <Line label={W.shortcut}>
        {now.taken && !pressing ? <span className="set-state">{W.taken}</span> : null}
        <button type="button" className="button small" aria-label={W.shortcut} aria-pressed={pressing} onClick={() => setPressing(true)} onBlur={() => setPressing(false)}>
          {pressing ? (
            W.pressKeys
          ) : now.shortcut ? (
            <span className="keys">
              {shortcutWords(now.shortcut, now.platform).map((k) => (
                <kbd key={k}>{k}</kbd>
              ))}
            </span>
          ) : (
            W.noShortcut
          )}
        </button>
      </Line>
      <Line label={W.version}>
        <span className="set-state">{now.version}</span>
        <button type="button" className="button small" disabled={now.checking} onClick={() => void take(app.update())}>
          {now.update ? (now.update.ready ? W.restartUpdate : W.download)(now.update.version) : now.checking ? W.checking : W.checkUpdate}
        </button>
      </Line>
      <Line label={W.hub}>
        {leaving ? (
          <>
            <span className="set-sure">{W.leaveSure}</span>
            <button type="button" className="button danger small" onClick={() => void app.leave().catch((e) => toast(errorText(e), "fail"))}>
              {W.leave}
            </button>
            <button type="button" className="button small" onClick={() => setLeaving(false)}>
              {W.keep}
            </button>
          </>
        ) : (
          <>
            <span className="set-state">{now.hub.replace(/^https?:\/\//, "")}</span>
            <button type="button" className="button small" onClick={() => setLeaving(true)}>
              {W.otherHub}
            </button>
          </>
        )}
      </Line>
    </Card>
  );
}
