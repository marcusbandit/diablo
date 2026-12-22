import type { BrainInfo, HubEvent, Section } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useState } from "react";
import { answerable } from "../lib/asks";
import { errorText, useHub, useHubEvents, type Link } from "../lib/hub";
import { roomsKept, roomsShown, wakesRoom } from "../lib/rooms";
import { parseRoute, routeHash, type Route } from "../lib/route";
import { hubAnswers, secureAddress } from "../lib/secure";
import { applyTheme, readSidebarCollapsed, readTheme, writeSidebarCollapsed, type Theme } from "../lib/theme";
import { useToast } from "../lib/toast";
import { WORDS } from "../lib/words";
import { Brand } from "../ui/Brand";
import { Icon } from "../ui/Icon";
import { Approvals } from "./Approvals";
import { ArtifactAlone, BesideChat } from "./artifacts/Host";
import { Room as Artifacts } from "./artifacts/Room";
import { Character } from "./Character";
import { Devices } from "./Devices";
import { Japanese } from "./Japanese";
import { Memory } from "./memory/Memory";
import { IntroAgain } from "./Onboarding";
import { NotifyHost } from "./notify/NotifyHost";
import { NotifySwitch } from "./notify/NotifySwitch";
import { useReadMarks } from "./notify/reading";
import { useNotifications } from "./notify/store";
import { PaletteButton, PaletteHost } from "./palette/Palette";
import { Schedules } from "./schedules/Schedules";
import { Skills } from "./skills/Skills";
import { Search } from "./search/Search";
import { SectionView } from "./Section";
import { SpeakingSwitch } from "./Speaking";
import { Standing } from "./Standing";
import { Tasks } from "./Tasks";
import { Settings } from "./settings/Settings";
import { Usage } from "./Usage";
import { runningIn, turnWords } from "./turns";
import { useTurns } from "./useTurns";

const MAIN = "diablo";

function useRoute(): [Route, (r: Route) => void] {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash, MAIN));
  useEffect(() => {
    const on = () => setRoute(parseRoute(window.location.hash, MAIN));
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const go = useCallback((r: Route) => {
    const hash = routeHash(r);
    if (window.location.hash !== hash) window.location.hash = hash;
    else setRoute(r);
  }, []);
  return [route, go];
}

const LINK_WORDS: Record<Link, string> = { live: "live", connecting: "connecting", down: "offline" };

export function Shell() {
  const { hub, link } = useHub();
  const toast = useToast();
  const [route, go] = useRoute();
  const [all, setAll] = useState<Section[] | null>(null);
  const sections = useMemo(() => (all ? roomsKept(all) : null), [all]);
  const rooms = useMemo(() => roomsShown(all ?? []), [all]);
  const { marks, unread, read } = useReadMarks(useMemo(() => (sections ?? []).map((s) => s.id), [sections]));
  const notifications = useNotifications();
  const [parts, setParts] = useState<string[]>([]);
  const turns = useTurns();
  const [drawer, setDrawer] = useState(false);
  const [collapsed, setCollapsed] = useState(() => readSidebarCollapsed());
  const [theme, setTheme] = useState<Theme>(() => readTheme());
  const [hubName, setHubName] = useState("");
  const [https, setHttps] = useState("");
  const [brain, setBrain] = useState<BrainInfo | null>(null);
  const [pendingCount, setPendingCount] = useState(0);
  const [activeTasks, setActiveTasks] = useState(0);

  const loadSections = useCallback((quiet = false) => {
    hub.sections().then(
      setAll,
      (e) => {
        setAll((s) => s ?? []);
        if (!quiet) toast(errorText(e), "fail");
      },
    );
    hub.shownComponents().then(setParts, () => {});
  }, [hub, toast]);

  const loadCounts = useCallback(() => {
    hub.questions().then((q) => setPendingCount(q.filter(answerable).length), () => {});
    hub.tasks().then(
      (t) => setActiveTasks(t.filter((x) => x.state === "queued" || x.state === "working" || x.state === "waiting").length),
      () => {},
    );
  }, [hub]);

  const loadBrain = useCallback(() => {
    hub.brain().then(setBrain, () => {});
  }, [hub]);

  useEffect(() => {
    loadSections();
    loadCounts();
    hub.whoami().then((me) => setHubName(me.hub), () => {});
    loadBrain();
  }, [hub, loadSections, loadCounts, loadBrain]);

  useEffect(() => {
    const back = () => {
      if (document.visibilityState !== "visible") return;
      loadSections(true);
      loadBrain();
    };
    document.addEventListener("visibilitychange", back);
    window.addEventListener("online", back);
    return () => {
      document.removeEventListener("visibilitychange", back);
      window.removeEventListener("online", back);
    };
  }, [loadSections, loadBrain]);

  useEffect(() => {
    if (link !== "live") return;
    loadSections(true);
    loadBrain();
  }, [link, loadSections, loadBrain]);

  useEffect(() => {
    if (window.isSecureContext || link !== "live") return;
    let left = false;
    hub.whoami().then(async ({ https: at }) => {
      const answers = !!at && (await hubAnswers(at));
      if (!left) setHttps(answers ? at : "");
    }, () => {});
    return () => {
      left = true;
    };
  }, [hub, link]);

  const openId = route.view === "section" ? route.id : null;

  useHubEvents((e: HubEvent) => {
    if (e.kind === "sections") loadSections();
    if (e.kind === "brain") loadBrain();
    if (e.kind === "panel" && wakesRoom(all ?? [], e.modules)) loadSections(true);
    if (e.kind === "coach" && !parts.includes("practice")) loadSections(true);
    if (e.kind === "question" || e.kind === "task") loadCounts();
  });

  useEffect(() => {
    setDrawer(false);
  }, [openId, route.view]);

  useEffect(() => {
    if (!drawer) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setDrawer(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawer]);

  const toggleTheme = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    applyTheme(next);
  };

  const toggleCollapse = () => {
    setCollapsed((c) => {
      const next = !c;
      writeSidebarCollapsed(next);
      return next;
    });
  };

  const section = openId ? sections?.find((s) => s.id === openId) : undefined;
  const pageTitle =
    route.view === "approvals"
      ? "Approvals"
      : route.view === "tasks"
        ? "Tasks"
        : route.view === "schedules"
          ? "Schedules"
        : route.view === "skills"
          ? "Skills"
        : route.view === "memory"
          ? "Memory"
          : route.view === "japanese"
            ? "Japanese"
            : route.view === "usage"
              ? "Usage"
              : route.view === "devices"
                ? "Devices"
                : route.view === "character"
                  ? "Character"
                  : route.view === "settings"
                    ? "Settings"
                  : route.view === "intro"
                    ? "Introduction"
                    : route.view === "search"
                      ? "Search"
                    : route.view === "artifacts"
                      ? "Artifacts"
                    : section?.name ?? "Diablo";

  const goSection = useCallback((id: string) => go({ view: "section", id }), [go]);

  let main;
  if (route.view === "approvals" && route.always) main = <Standing />;
  else if (route.view === "approvals") main = <Approvals onCount={setPendingCount} onOpenSection={goSection} />;
  else if (route.view === "tasks") main = <Tasks onActiveCount={setActiveTasks} />;
  else if (route.view === "schedules") main = <Schedules />;
  else if (route.view === "skills") main = <Skills />;
  else if (route.view === "memory") main = <Memory />;
  else if (route.view === "artifacts") main = <Artifacts route={route} />;
  else if (route.view === "japanese") main = <Japanese />;
  else if (route.view === "usage") main = <Usage />;
  else if (route.view === "devices") main = <Devices />;
  else if (route.view === "character") main = <Character />;
  else if (route.view === "settings") main = <Settings section={route.section} theme={theme} onTheme={toggleTheme} />;
  else if (route.view === "intro") main = <IntroAgain onClose={() => goSection(MAIN)} />;
  else if (route.view === "search") main = <Search route={route} rooms={sections ?? []} />;
  else if (!sections) main = <div className="page nod-page"><div className="empty-card">Reaching the hub</div></div>;
  else if (!section)
    main = (
      <div className="page nod-page">
        <div className="empty-card">
          <strong>No such section</strong>
          <button type="button" className="button primary" onClick={() => goSection(MAIN)}>
            Open Diablo
          </button>
        </div>
      </div>
    );
  else
    main = (
      <SectionView
        key={section.id}
        section={section}
        route={route.view === "section" ? route : {}}
        mark={marks?.[section.id] ?? null}
        onRead={(id) => read(section.id, id)}
        turns={turns}
        sections={sections}
        go={goSection}
        brain={brain}
        canAttach={!parts.length || parts.includes("attachments")}
        onOpenApprovals={() => go({ view: "approvals" })}
      />
    );

  if (route.view === "artifact")
    return <ArtifactAlone key={route.id} id={route.id} version={route.version ?? null} section={route.section ?? MAIN} onLeave={() => goSection(MAIN)} />;

  const secure = secureAddress(window.isSecureContext, https, window.location.pathname + routeHash(route));
  const palette = { hub, go, route, rooms, sections: sections ?? [], parts, toast, theme, toggleTheme, toggleSidebar: toggleCollapse, notifications };

  return (
    <div className={`shell ${drawer ? "drawer-open" : ""} ${collapsed ? "sidebar-collapsed" : ""}`}>
      <header className="topbar">
        <button type="button" className="ghost" onClick={() => setDrawer(true)} title="Open menu" aria-label="Open menu">
          <Icon name="menu" size={20} />
        </button>
        <span className="toptitle" style={section ? ({ "--section": section.accent } as React.CSSProperties) : undefined}>
          {section ? <span className="accent" /> : null}
          {pageTitle}
        </span>
        <span className={`linkdot ${link}`} title={LINK_WORDS[link]} />
      </header>
      <div className="scrim" onClick={() => setDrawer(false)} />
      <nav className="sidebar" aria-label="Workspace navigation">
        <div className="sidehead">
          <a href={routeHash({ view: "section", id: MAIN })} title="Diablo">
            <Brand compact={collapsed} />
          </a>
          <button
            type="button"
            className="ghost collapse-btn"
            onClick={toggleCollapse}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            <Icon name="sidebar" size={16} />
          </button>
          <button type="button" className="ghost drawerclose" onClick={() => setDrawer(false)} aria-label="Close menu" title="Close">
            <Icon name="close" />
          </button>
        </div>

        <PaletteButton />
        <div className="sidegroup">Workspace</div>
        <ul className="nav-list">
          <li>
            <a
              href={routeHash({ view: "approvals" })}
              className={`nav-link ${route.view === "approvals" ? "on" : ""}`}
              title="Approvals and pending questions"
            >
              <Icon name="shield" size={16} />
              <span className="nav-label">Approvals</span>
              {pendingCount > 0 ? <span className="nav-badge warn">{pendingCount}</span> : null}
            </a>
          </li>
          <li>
            <a
              href={routeHash({ view: "tasks" })}
              className={`nav-link ${route.view === "tasks" ? "on" : ""}`}
              title="Watched T3 threads and background tasks"
            >
              <Icon name="tasks" size={16} />
              <span className="nav-label">Tasks</span>
              {activeTasks > 0 ? <span className="nav-badge">{activeTasks}</span> : null}
            </a>
          </li>
          <li>
            <a href={routeHash({ view: "schedules" })} className={`nav-link ${route.view === "schedules" ? "on" : ""}`} title="Schedules">
              <Icon name="calendar" size={16} />
              <span className="nav-label">Schedules</span>
            </a>
          </li>
          <li>
            <a
              href={routeHash({ view: "memory" })}
              className={`nav-link ${route.view === "memory" ? "on" : ""}`}
              title="What Diablo remembers"
            >
              <Icon name="memory" size={16} />
              <span className="nav-label">Memory</span>
            </a>
          </li>
          <li>
            <a href={routeHash({ view: "skills" })} className={`nav-link ${route.view === "skills" ? "on" : ""}`} title="Skills">
              <Icon name="skills" size={16} />
              <span className="nav-label">Skills</span>
            </a>
          </li>
          {parts.includes("artifacts") ? (
            <li>
              <a href={routeHash({ view: "artifacts" })} className={`nav-link ${route.view === "artifacts" ? "on" : ""}`} title="Artifacts">
                <Icon name="artifacts" size={16} />
                <span className="nav-label">Artifacts</span>
              </a>
            </li>
          ) : null}
          {parts.includes("practice") ? (
            <li>
              <a href={routeHash({ view: "japanese" })} className={`nav-link ${route.view === "japanese" ? "on" : ""}`} title="How your Japanese sounds">
                <Icon name="japanese" size={16} />
                <span className="nav-label">Japanese</span>
              </a>
            </li>
          ) : null}
          <li>
            <a
              href={routeHash({ view: "usage" })}
              className={`nav-link ${route.view === "usage" ? "on" : ""}`}
              title="Spend, models, and rate limits"
            >
              <Icon name="usage" size={16} />
              <span className="nav-label">Usage</span>
            </a>
          </li>
        </ul>

        <div className="sidegroup">Rooms</div>
        <ul className="sections">
          {rooms.map((s) => {
            const turn = runningIn(turns, s.id);
            const on = openId === s.id;
            return (
              <li key={s.id}>
                <a
                  href={routeHash({ view: "section", id: s.id })}
                  className={`sectionlink ${on ? "on" : ""}`}
                  style={{ "--section": s.accent } as React.CSSProperties}
                  title={turn ? `${s.name}: ${turnWords(turn)}` : s.brief ? `${s.name}: ${s.brief}` : s.name}
                  aria-current={on ? "page" : undefined}
                >
                  <span className="accent" />
                  <Icon name={s.icon} size={16} />
                  <span className="sectionname">{s.name}</span>
                  {turn ? <span className="pulse" /> : !on && unread(s.id) ? <span className="unread" aria-label="new" /> : null}
                </a>
              </li>
            );
          })}
        </ul>

        <div className="sidefoot">
          {secure ? (
            <a href={secure} className="sidelink offer" title={WORDS.secure.open}>
              <Icon name="lock" size={16} />
              <span className="nav-label">{WORDS.secure.open}</span>
            </a>
          ) : null}
          <a href={routeHash({ view: "settings" })} className={`sidelink ${route.view === "settings" ? "on" : ""}`} title="Settings">
            <Icon name="settings" size={16} />
            <span className="nav-label">Settings</span>
          </a>
          <a href={routeHash({ view: "devices" })} className={`sidelink ${route.view === "devices" ? "on" : ""}`} title="Pair or revoke devices">
            <Icon name="devices" size={16} />
            <span className="nav-label">Devices</span>
          </a>
          <a href={routeHash({ view: "character" })} className={`sidelink ${route.view === "character" ? "on" : ""}`} title="Diablo's character">
            <Icon name="sparkles" size={16} />
            <span className="nav-label">Character</span>
          </a>
          <SpeakingSwitch />
          <NotifySwitch />
          <button type="button" className="sidelink" onClick={toggleTheme} title="Switch theme">
            <Icon name={theme === "dark" ? "sun" : "moon"} size={16} />
            <span className="nav-label">{theme === "dark" ? "Light mode" : "Dark mode"}</span>
          </button>
          <div className="hubline" title={hubName ? `${hubName}: ${LINK_WORDS[link]}` : LINK_WORDS[link]}>
            <span className={`linkdot ${link}`} />
            <span className="nav-label">{hubName || "hub"}</span>
            <span className="mono nav-label">{LINK_WORDS[link]}</span>
          </div>
        </div>
      </nav>
      <main className="main">
        <BesideChat place={routeHash(route)} section={openId ?? MAIN} chat={openId !== null}>{main}</BesideChat>
      </main>
      <NotifyHost rooms={rooms} room={openId} title={pageTitle} open={(id, at) => go({ view: "section", id, at })} />
      <PaletteHost context={palette} />
    </div>
  );
}
