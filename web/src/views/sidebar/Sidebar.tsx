import type { PartScreen, Section } from "@diablo/hub";
import type { CSSProperties, ReactNode } from "react";
import { useEffect } from "react";
import type { Link } from "../../lib/hub";
import { routeHash, type Route } from "../../lib/route";
import type { Theme } from "../../lib/theme";
import { fill, WORDS } from "../../lib/words";
import { Brand } from "../../ui/Brand";
import { Icon } from "../../ui/Icon";
import { NotifySwitch } from "../notify/NotifySwitch";
import { PaletteButton } from "../palette/Palette";
import { SpeakingSwitch } from "../Speaking";
import { runningIn, turnWords, type Turn } from "../turns";
import { groupOf, grouped } from "./groups";
import { MEMORY } from "../parts";
import { useOpenGroups, useTidy } from "./prefs";
import { useSpentToday } from "./spend";

const W = WORDS.sidebar;
const WORD = W as Record<string, string>;

export const LINK_WORDS: Record<Link, string> = { live: "live", connecting: "connecting", down: "offline" };

export type SidebarProps = {
  route: Route;
  main: string;
  screens: PartScreen[];
  screen: PartScreen | undefined;
  rooms: Section[];
  openId: string | null;
  turns: Turn[];
  unread: (id: string) => boolean;
  pendingCount: number;
  activeTasks: number;
  collapsed: boolean;
  onCollapse: () => void;
  onClose: () => void;
  theme: Theme;
  onTheme: () => void;
  hubName: string;
  link: Link;
  secure: string | null;
};

function NavLink({ href, icon, label, title, on, end }: { href: string; icon: string; label: string; title?: string; on: boolean; end?: ReactNode }) {
  return (
    <li>
      <a href={href} className={`nav-link ${on ? "on" : ""}`} title={title ?? label} aria-current={on ? "page" : undefined}>
        <Icon name={icon} size={16} />
        <span className="nav-label">{label}</span>
        {end}
      </a>
    </li>
  );
}

function Folder({ id, icon, flat, open, holds, onToggle, children }: { id: string; icon: string; flat: boolean; open: boolean; holds: boolean; onToggle: (open: boolean) => void; children: ReactNode }) {
  const name = WORD[id];
  if (flat) return <ul className="nav-list">{children}</ul>;
  return (
    <div className={`navgroup ${open ? "open" : ""}`} data-group={id}>
      <button
        type="button"
        className={`navgroup-head ${holds ? "holds" : ""}`}
        aria-expanded={open}
        aria-controls={`navgroup-${id}`}
        title={fill(open ? W.hide : W.show, { name })}
        onClick={() => onToggle(!open)}
      >
        <Icon name={icon} size={16} />
        <span className="nav-label">{name}</span>
        <span className="navgroup-chevron nav-label" aria-hidden>
          <Icon name="chevron" size={14} />
        </span>
      </button>
      <ul className="nav-list navgroup-body" id={`navgroup-${id}`} hidden={!open}>
        {children}
      </ul>
    </div>
  );
}

/** The navigation of the shell: the pages that need him on top, the rooms, the rest of the pages in groups that fold. */
export function Sidebar(p: SidebarProps) {
  const { route } = p;
  const [tidy] = useTidy();
  const [opened, setOpened] = useOpenGroups();
  const spent = useSpentToday(tidy);
  const page = route.view === "part" ? route.id : undefined;
  const inside = groupOf(page);
  const settingsPage = route.view === "devices" || route.view === "character" ? "more" : null;
  const here = inside ?? settingsPage;

  useEffect(() => {
    if (tidy && here && !opened.has(here)) setOpened(here, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [here, tidy]);

  const link = (s: PartScreen) => (
    <NavLink key={s.id} href={routeHash({ view: "part", id: s.id })} icon={s.icon} label={s.title} title={s.hint || s.title} on={p.screen === s} />
  );
  const groups = tidy ? grouped(p.screens) : [];
  const flat = !tidy;
  const isOpen = (id: string) => opened.has(id);
  const offer = p.secure ? (
    <a href={p.secure} className="sidelink offer" title={WORDS.secure.open}>
      <Icon name="lock" size={16} />
      <span className="nav-label">{WORDS.secure.open}</span>
    </a>
  ) : null;
  const more = (
    <Folder id="more" icon="more" flat={flat} open={isOpen("more")} holds={here === "more"} onToggle={(on) => setOpened("more", on)}>
      {p.secure && !flat ? <li>{offer}</li> : null}
      <li>
        <a href={routeHash({ view: "devices" })} className={`sidelink ${route.view === "devices" ? "on" : ""}`} title="Pair or revoke devices">
          <Icon name="devices" size={16} />
          <span className="nav-label">Devices</span>
        </a>
      </li>
      <li>
        <a href={routeHash({ view: "character" })} className={`sidelink ${route.view === "character" ? "on" : ""}`} title="Diablo's character">
          <Icon name="sparkles" size={16} />
          <span className="nav-label">Character</span>
        </a>
      </li>
      <li className="navswitch">
        <SpeakingSwitch />
      </li>
      <li className="navswitch">
        <NotifySwitch />
      </li>
      <li className="navswitch">
        <button type="button" className="sidelink" onClick={p.onTheme} title="Switch theme">
          <Icon name={p.theme === "dark" ? "sun" : "moon"} size={16} />
          <span className="nav-label">{p.theme === "dark" ? "Light mode" : "Dark mode"}</span>
        </button>
      </li>
    </Folder>
  );

  return (
    <nav className={`sidebar ${tidy ? "tidy" : ""}`} aria-label="Workspace navigation">
      <div className="sidehead">
        <a href={routeHash({ view: "section", id: p.main })} title="Diablo">
          <Brand compact={p.collapsed} />
        </a>
        <button
          type="button"
          className="ghost collapse-btn"
          onClick={p.onCollapse}
          aria-label={p.collapsed ? "Expand sidebar" : "Collapse sidebar"}
          title={p.collapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          <Icon name="sidebar" size={16} />
        </button>
        <button type="button" className="ghost drawerclose" onClick={p.onClose} aria-label="Close menu" title="Close">
          <Icon name="close" />
        </button>
      </div>

      <PaletteButton />
      {flat ? <div className="sidegroup">Workspace</div> : null}
      <ul className="nav-list nav-top">
        <NavLink
          href={routeHash({ view: "approvals" })}
          icon="shield"
          label="Approvals"
          title="Approvals and pending questions"
          on={route.view === "approvals"}
          end={p.pendingCount > 0 ? <span className="nav-badge warn">{p.pendingCount}</span> : null}
        />
        <NavLink
          href={routeHash({ view: "tasks" })}
          icon="tasks"
          label="Tasks"
          title="Watched T3 threads and background tasks"
          on={route.view === "tasks"}
          end={p.activeTasks > 0 ? <span className={tidy ? "nav-count" : "nav-badge"}>{p.activeTasks}</span> : null}
        />
        {flat ? p.screens.filter((s) => s.place < MEMORY).map(link) : null}
        <NavLink href={routeHash({ view: "memory" })} icon="memory" label="Memory" title="What Diablo remembers" on={route.view === "memory"} />
        {flat ? p.screens.filter((s) => s.place >= MEMORY).map(link) : null}
        <NavLink
          href={routeHash({ view: "usage" })}
          icon="usage"
          label="Usage"
          title={spent ? `${W.spent}: ${spent}` : "Spend, models, and rate limits"}
          on={route.view === "usage"}
          end={spent ? <span className="nav-count nav-spent">{spent}</span> : null}
        />
      </ul>

      <div className="sidegroup">Rooms</div>
      <ul className="sections">
        {p.rooms.map((s) => {
          const turn = runningIn(p.turns, s.id);
          const on = p.openId === s.id;
          return (
            <li key={s.id}>
              <a
                href={routeHash({ view: "section", id: s.id })}
                className={`sectionlink ${on ? "on" : ""}`}
                style={{ "--section": s.accent } as CSSProperties}
                title={turn ? `${s.name}: ${turnWords(turn)}` : s.brief ? `${s.name}: ${s.brief}` : s.name}
                aria-current={on ? "page" : undefined}
              >
                <span className="accent" />
                <Icon name={s.icon} size={16} />
                <span className="sectionname">{s.name}</span>
                {turn ? <span className="pulse" /> : !on && p.unread(s.id) ? <span className="unread" aria-label="new" /> : null}
              </a>
            </li>
          );
        })}
      </ul>

      {groups.length ? (
        <div className="navgroups">
          {groups.map((g) => (
            <Folder key={g.id} id={g.id} icon={g.icon} flat={false} open={isOpen(g.id)} holds={here === g.id} onToggle={(on) => setOpened(g.id, on)}>
              {g.items.map(link)}
            </Folder>
          ))}
        </div>
      ) : null}

      <div className="sidefoot">
        {flat ? offer : null}
        <a href={routeHash({ view: "settings" })} className={`sidelink ${route.view === "settings" ? "on" : ""}`} title="Settings">
          <Icon name="settings" size={16} />
          <span className="nav-label">Settings</span>
        </a>
        {more}
        <div className="hubline" title={p.hubName ? `${p.hubName}: ${LINK_WORDS[p.link]}` : LINK_WORDS[p.link]}>
          <span className={`linkdot ${p.link}`} />
          <span className="nav-label">{p.hubName || "hub"}</span>
          {p.link !== "live" || flat ? <span className="mono nav-label">{LINK_WORDS[p.link]}</span> : null}
        </div>
      </div>
    </nav>
  );
}
