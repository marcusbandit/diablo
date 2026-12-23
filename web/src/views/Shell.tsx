import type { BrainInfo, HubEvent, PartsShown, Section } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useState } from "react";
import { answerable } from "../lib/asks";
import { errorText, useHub, useHubEvents } from "../lib/hub";
import { roomsKept, roomsShown, wakesRoom } from "../lib/rooms";
import { parseRoute, routeHash, type Route } from "../lib/route";
import { hubAnswers, secureAddress } from "../lib/secure";
import { applyTheme, readSidebarCollapsed, readTheme, writeSidebarCollapsed, type Theme } from "../lib/theme";
import { useToast } from "../lib/toast";
import { Icon } from "../ui/Icon";
import { Approvals } from "./Approvals";
import { ArtifactAlone, BesideChat } from "./artifacts/Host";
import { Character } from "./Character";
import { Devices } from "./Devices";
import { Memory } from "./memory/Memory";
import { IntroAgain } from "./Onboarding";
import { NotifyHost } from "./notify/NotifyHost";
import { useReadMarks } from "./notify/reading";
import { useNotifications } from "./notify/store";
import { PaletteHost } from "./palette/Palette";
import { Search } from "./search/Search";
import { drawn, SCREENS } from "./parts";
import { SectionView } from "./Section";
import { Permissions } from "./Permissions";
import { Standing } from "./Standing";
import { Tasks } from "./Tasks";
import { Settings } from "./settings/Settings";
import { LINK_WORDS, Sidebar } from "./sidebar/Sidebar";
import { Usage } from "./Usage";
import { LiveStrip } from "./talk/LiveStrip";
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

export function Shell() {
  const { hub, link } = useHub();
  const toast = useToast();
  const [route, go] = useRoute();
  const [all, setAll] = useState<Section[] | null>(null);
  const sections = useMemo(() => (all ? roomsKept(all) : null), [all]);
  const rooms = useMemo(() => roomsShown(all ?? []), [all]);
  const { marks, unread, read } = useReadMarks(useMemo(() => (sections ?? []).map((s) => s.id), [sections]));
  const notifications = useNotifications();
  const [found, setFound] = useState<PartsShown | null>(null);
  const parts = found?.shown ?? [];
  const screens = useMemo(() => drawn(found?.screens ?? []), [found]);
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
    hub.partsShown().then(setFound, () => {});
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

  const page = route.view === "part" ? route.id : SCREENS[route.view] && route.view;
  const screen = screens.find((s) => s.id === page);
  const lost = route.view === "part" && !SCREENS[route.id];
  const openId = route.view === "section" ? route.id : lost ? MAIN : null;

  useHubEvents((e: HubEvent) => {
    if (e.kind === "sections") loadSections();
    if (e.kind === "brain") loadBrain();
    if (e.kind === "panel" && wakesRoom(all ?? [], e.modules)) loadSections(true);
    if (Object.entries(SCREENS).some(([id, one]) => one.wakes === e.kind && !screens.some((s) => s.id === id))) loadSections(true);
    if (e.kind === "question" || e.kind === "task") loadCounts();
  });

  useEffect(() => {
    setDrawer(false);
  }, [openId, route.view, page]);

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
        : route.view === "memory"
          ? "Memory"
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
                    : section?.name ?? screen?.title ?? "Diablo";

  const goSection = useCallback((id: string) => go({ view: "section", id }), [go]);

  let main;
  if (route.view === "approvals" && route.always) main = <Standing />;
  else if (route.view === "approvals" && route.tools) main = <Permissions />;
  else if (route.view === "approvals") main = <Approvals onCount={setPendingCount} onOpenSection={goSection} />;
  else if (route.view === "tasks") main = <Tasks onActiveCount={setActiveTasks} />;
  else if (route.view === "memory") main = <Memory />;
  else if (page && !lost) main = SCREENS[page].draw(route);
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
  const palette = { hub, go, route, rooms, sections: sections ?? [], screens, toast, theme, toggleTheme, toggleSidebar: toggleCollapse, notifications };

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
      <Sidebar
        route={route}
        main={MAIN}
        screens={screens}
        screen={screen}
        rooms={rooms}
        openId={openId}
        turns={turns}
        unread={unread}
        pendingCount={pendingCount}
        activeTasks={activeTasks}
        collapsed={collapsed}
        onCollapse={toggleCollapse}
        onClose={() => setDrawer(false)}
        theme={theme}
        onTheme={toggleTheme}
        hubName={hubName}
        link={link}
        secure={secure}
      />
      <main className="main">
        <LiveStrip route={routeHash(route)} />
        <BesideChat place={routeHash(route)} section={openId ?? MAIN} chat={openId !== null}>{main}</BesideChat>
      </main>
      <NotifyHost rooms={rooms} room={openId} title={pageTitle} open={(id, at) => go({ view: "section", id, at })} />
      <PaletteHost context={palette} />
    </div>
  );
}
