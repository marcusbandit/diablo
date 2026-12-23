import { routeHash, type Route } from "../../lib/route";
import type { Theme } from "../../lib/theme";
import { desktop } from "../../lib/desktop";
import { BrainSettings } from "./BrainSettings";
import { DesktopSettings } from "./DesktopSettings";
import { KeySettings } from "./KeySettings";
import { Card, Failed, Line, Setting, Switch, useSettings } from "./rows";
import { WORDS } from "../../lib/words";
import { useTidy } from "../sidebar/prefs";
import { W } from "./words";

const LINKS: [Route, string][] = [
  [{ view: "devices" }, W.devices],
  [{ view: "character" }, W.character],
  [{ view: "intro" }, W.intro],
];

function AppSettings({ theme, onTheme }: { theme: Theme; onTheme: () => void }) {
  const [tidy, setTidy] = useTidy();
  return (
    <>
      <Card>
        <Switch label={W.darkMode} on={theme === "dark"} onFlip={onTheme} />
        <Switch label={WORDS.sidebar.switch} on={tidy} onFlip={() => setTidy(!tidy)} />
        {LINKS.map(([route, label]) => (
          <Line key={label} label={label}>
            <a className="button small" href={routeHash(route)} aria-label={`${W.open} ${label}`}>
              {W.open}
            </a>
          </Line>
        ))}
      </Card>
      {desktop() ? <DesktopSettings /> : null}
    </>
  );
}

/** Everything he can choose about Diablo. The hub describes its own settings; the model, the keys and this app have pages of their own. */
export function Settings({ section, theme, onTheme }: { section?: string; theme: Theme; onTheme: () => void }) {
  const { rows, groups, error, load, save } = useSettings();
  const shown = (group: string) => (rows ?? []).filter((r) => r.group === group && r.on);
  const own = groups.filter((g) => g.id !== "auto" && shown(g.id).length);
  const tabs = [{ id: "model", label: W.model }, ...own, { id: "keys", label: W.keys }, { id: "app", label: W.app }];
  const open = section ?? "model";

  let body;
  if (open === "model") body = <BrainSettings rows={shown("auto")} onSave={save} />;
  else if (open === "keys") body = <KeySettings onChange={load} />;
  else if (open === "app") body = <AppSettings theme={theme} onTheme={onTheme} />;
  else if (error) body = <Failed error={error} onRetry={load} />;
  else if (rows)
    body = (
      <Card>
        {shown(open).map((row) => (
          <Setting key={row.key} row={row} onSave={(value) => void save(row, value)} />
        ))}
      </Card>
    );

  return (
    <div className="page nod-page set-page">
      <header className="pagehead">
        <h1>{W.settings}</h1>
      </header>
      <nav className="pill-tabs" aria-label={W.settings}>
        {tabs.map((tab) => (
          <a key={tab.id} className={`pill-tab ${tab.id === open ? "on" : ""}`} href={routeHash({ view: "settings", section: tab.id })} aria-current={tab.id === open ? "page" : undefined}>
            {tab.label}
          </a>
        ))}
      </nav>
      {body}
    </div>
  );
}
