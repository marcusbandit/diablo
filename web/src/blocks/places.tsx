import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";
import { Icon } from "../ui/Icon";
import {
  between,
  clampView,
  ease,
  fitView,
  howFar,
  inside,
  MAX_ZOOM,
  MIN_ZOOM,
  normalizePlaces,
  panBy,
  project,
  tiles,
  tileUrl,
  toScreen,
  zoomAt,
  type LatLon,
  type Origin,
  type Place,
  type View,
} from "../lib/places";
import { Card, type BlockProps } from "./core";

const NARROW = 560;

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    setWidth(el.getBoundingClientRect().width);
    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) setWidth(entry.contentRect.width);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

function reducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

type Focus = { at: LatLon; seq: number };

function PlaceMap({
  places,
  origin,
  selected,
  hovered,
  focus,
  height,
  label,
  onPick,
}: {
  places: Place[];
  origin: Origin | null;
  selected: number | null;
  hovered: number | null;
  focus: Focus | null;
  height: number;
  label: string;
  onPick: (index: number) => void;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const points = useMemo(() => [...places.flatMap((p) => (p.at ? [p.at] : [])), ...(origin ? [origin] : [])], [places, origin]);
  const fitted = useCallback((w: number) => fitView(points, w, height, Math.min(56, Math.max(32, Math.min(w, height) * 0.14))), [points, height]);
  const [view, setView] = useState<View | null>(null);
  const viewRef = useRef<View | null>(null);
  const touched = useRef(false);
  const handled = useRef(0);
  const frame = useRef(0);
  const drag = useRef<{ id: number; x: number; y: number; start: View; moved: boolean } | null>(null);
  const [dragging, setDragging] = useState(false);
  const wheel = useRef({ sum: 0, at: 0 });

  const show = useCallback((next: View) => {
    viewRef.current = next;
    setView(next);
  }, []);

  const stop = useCallback(() => {
    if (frame.current) cancelAnimationFrame(frame.current);
    frame.current = 0;
  }, []);

  const glide = useCallback(
    (target: View) => {
      stop();
      const from = viewRef.current;
      if (!from || reducedMotion() || from.zoom !== target.zoom) {
        show(target);
        return;
      }
      const start = performance.now();
      const step = (now: number) => {
        const t = Math.min(1, (now - start) / 240);
        show(between(from, target, ease(t)));
        frame.current = t < 1 ? requestAnimationFrame(step) : 0;
      };
      frame.current = requestAnimationFrame(step);
    },
    [show, stop],
  );

  useEffect(() => stop, [stop]);

  useLayoutEffect(() => {
    if (!width) return;
    if (!viewRef.current || !touched.current) show(fitted(width));
  }, [width, fitted, show]);

  useEffect(() => {
    const current = viewRef.current;
    if (!focus || !current || !width || handled.current === focus.seq) return;
    handled.current = focus.seq;
    const margin = Math.min(width, height) * 0.18;
    if (inside(current, focus.at, width, height, margin)) return;
    touched.current = true;
    const p = project(focus.at);
    glide(clampView({ x: p.x, y: p.y, zoom: current.zoom }, height));
  }, [focus, width, height, glide]);

  const zoomBy = useCallback(
    (delta: number, px?: number, py?: number) => {
      const current = viewRef.current;
      if (!current || !width) return;
      stop();
      touched.current = true;
      show(zoomAt(current, delta, px ?? width / 2, py ?? height / 2, width, height));
    },
    [width, height, show, stop],
  );

  const refit = () => {
    touched.current = false;
    glide(fitted(width));
  };

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const now = performance.now();
      if (now - wheel.current.at > 250) wheel.current.sum = 0;
      wheel.current.at = now;
      wheel.current.sum += e.deltaY * (e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? 400 : 1);
      if (Math.abs(wheel.current.sum) < 50) return;
      const box = el.getBoundingClientRect();
      zoomBy(wheel.current.sum < 0 ? 1 : -1, e.clientX - box.left, e.clientY - box.top);
      wheel.current.sum = 0;
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [ref, zoomBy]);

  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0 || !viewRef.current) return;
    if ((e.target as HTMLElement).closest("button, a")) return;
    stop();
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { id: e.pointerId, x: e.clientX, y: e.clientY, start: viewRef.current, moved: false };
  };

  const onPointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 3) return;
    if (!d.moved) {
      d.moved = true;
      setDragging(true);
    }
    touched.current = true;
    show(panBy(d.start, dx, dy, height));
  };

  const onPointerUp = (e: ReactPointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    drag.current = null;
    setDragging(false);
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
  };

  const onDoubleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("button, a")) return;
    const box = e.currentTarget.getBoundingClientRect();
    zoomBy(e.shiftKey ? -1 : 1, e.clientX - box.left, e.clientY - box.top);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget || !viewRef.current) return;
    const pan: Record<string, [number, number]> = { ArrowLeft: [80, 0], ArrowRight: [-80, 0], ArrowUp: [0, 80], ArrowDown: [0, -80] };
    if (e.key in pan) {
      e.preventDefault();
      touched.current = true;
      glide(panBy(viewRef.current, pan[e.key][0], pan[e.key][1], height));
    } else if (e.key === "+" || e.key === "=") {
      e.preventDefault();
      zoomBy(1);
    } else if (e.key === "-" || e.key === "_") {
      e.preventDefault();
      zoomBy(-1);
    }
  };

  const order = places.map((_, i) => i).filter((i) => i !== selected && i !== hovered);
  if (hovered !== null && hovered !== selected) order.push(hovered);
  if (selected !== null) order.push(selected);

  return (
    <div
      ref={ref}
      className={`placemap ${dragging ? "dragging" : ""}`}
      style={{ height }}
      role="region"
      aria-label={label}
      tabIndex={0}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onDoubleClick={onDoubleClick}
      onKeyDown={onKeyDown}
    >
      {view && width ? (
        <>
          <div className="placetiles" aria-hidden>
            {tiles(view, width, height).map((t) => (
              <img
                key={t.key}
                src={tileUrl(t)}
                alt=""
                draggable={false}
                width={t.size}
                height={t.size}
                style={{ width: t.size, height: t.size, transform: `translate(${t.left}px, ${t.top}px)` }}
                onLoad={(e) => e.currentTarget.classList.add("on")}
                onError={(e) => e.currentTarget.classList.add("gone")}
              />
            ))}
          </div>
          {origin
            ? (() => {
                const s = toScreen(view, origin, width, height);
                const name = origin.label || "You are here";
                return <span className="placehere" role="img" aria-label={name} title={name} style={{ transform: `translate(${s.left}px, ${s.top}px)` }} />;
              })()
            : null}
          {order.map((i) => {
            const place = places[i];
            if (!place.at) return null;
            const s = toScreen(view, place.at, width, height);
            if (s.left < -40 || s.top < -40 || s.left > width + 40 || s.top > height + 40) return null;
            return (
              <button
                key={i}
                type="button"
                className={`placepin ${i === selected ? "on" : ""} ${i === hovered ? "near" : ""}`}
                style={{ transform: `translate(${s.left}px, ${s.top}px)` }}
                aria-label={`${i + 1}. ${place.name}`}
                aria-pressed={i === selected}
                title={place.name}
                onClick={() => onPick(i)}
              >
                <span>{i + 1}</span>
              </button>
            );
          })}
        </>
      ) : null}
      <div className="placectl">
        <button type="button" title="Zoom in" aria-label="Zoom in" disabled={!view || view.zoom >= MAX_ZOOM} onClick={() => zoomBy(1)}>
          <Icon name="add" size={16} />
        </button>
        <button type="button" title="Zoom out" aria-label="Zoom out" disabled={!view || view.zoom <= MIN_ZOOM} onClick={() => zoomBy(-1)}>
          <Icon name="minus" size={16} />
        </button>
        <button type="button" title="Show all" aria-label="Show all" disabled={!view} onClick={refit}>
          <Icon name="fit" size={15} />
        </button>
      </div>
      <div className="placecredit">
        <a href="https://www.esri.com/" target="_blank" rel="noopener noreferrer">
          © Esri
        </a>{" "}
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">
          © OpenStreetMap
        </a>
      </div>
    </div>
  );
}

function PlaceCard({
  place,
  index,
  selected,
  onPick,
  onHover,
  cardRef,
}: {
  place: Place;
  index: number;
  selected: boolean;
  onPick: (index: number) => void;
  onHover: (index: number | null) => void;
  cardRef: (el: HTMLElement | null) => void;
}) {
  const far = howFar(place);
  const meta = [place.price, place.hours].filter(Boolean);
  return (
    <article
      ref={cardRef}
      className={`placecard ${selected ? "on" : ""} ${place.at ? "" : "nopin"}`}
      onClick={() => onPick(index)}
      onPointerEnter={() => onHover(index)}
      onPointerLeave={() => onHover(null)}
    >
      <div className="placetop">
        <button type="button" className="placehead" aria-pressed={selected}>
          <span className="placeno">{index + 1}</span>
          <span className="placename">
            {place.name}
            {place.kindLabel ? <span className="placekind">{place.kindLabel}</span> : null}
          </span>
        </button>
      </div>
      {place.note ? <p className="placenote">{place.note}</p> : null}
      {far || meta.length || place.url ? (
        <div className="placemeta">
          {far ? <span className="placefar">{far}</span> : null}
          {meta.map((m, i) => (
            <span key={i}>{m}</span>
          ))}
          {place.url ? (
            <a href={place.url} target="_blank" rel="noopener noreferrer" className="placeweb">
              Website
            </a>
          ) : null}
        </div>
      ) : null}
      <a className="button placego" href={place.mapsUrl} target="_blank" rel="noopener noreferrer">
        <Icon name="open" size={15} />
        Open in Google Maps
      </a>
    </article>
  );
}

export function Places({ block }: BlockProps) {
  const data = useMemo(() => normalizePlaces(block), [block]);
  const [ref, width] = useWidth<HTMLDivElement>();
  const [selected, setSelected] = useState<number | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);
  const [focus, setFocus] = useState<Focus | null>(null);
  const list = useRef<HTMLDivElement>(null);
  const cards = useRef<(HTMLElement | null)[]>([]);
  const { places, origin, title } = data;
  const hasMap = !!origin || places.some((p) => p.at);
  const narrow = width < NARROW;
  const mapHeight = narrow ? 240 : Math.round(Math.max(340, Math.min(460, width * 0.46)));

  const pickCard = (i: number) => {
    setSelected(i);
    const at = places[i]?.at;
    if (at) setFocus((f) => ({ at, seq: (f?.seq ?? 0) + 1 }));
  };

  const pickPin = (i: number) => {
    setSelected(i);
    const box = list.current;
    const card = cards.current[i];
    if (!box || !card) return;
    const behavior: ScrollBehavior = reducedMotion() ? "auto" : "smooth";
    const outer = box.getBoundingClientRect();
    const inner = card.getBoundingClientRect();
    if (box.scrollWidth > box.clientWidth + 1) {
      const left = inner.left - outer.left + box.scrollLeft;
      if (left < box.scrollLeft || left + card.offsetWidth > box.scrollLeft + box.clientWidth) box.scrollTo({ left, behavior });
    } else if (box.scrollHeight > box.clientHeight + 1) {
      const top = inner.top - outer.top + box.scrollTop;
      if (top < box.scrollTop || top + card.offsetHeight > box.scrollTop + box.clientHeight) box.scrollTo({ top: top - 8, behavior });
    }
  };

  if (!places.length) return null;
  const layout = !width ? "" : !hasMap ? "plain" : narrow ? "narrow" : "wide";

  return (
    <Card block={block} title="" className="flush places">
      <div ref={ref} className={`placesbody ${layout}`} style={{ ["--placemap-h" as string]: `${mapHeight}px` }}>
        {title ? <h3 className="placestitle">{title}</h3> : null}
        {width ? (
          <div className="placesgrid">
            {hasMap ? (
              <PlaceMap
                places={places}
                origin={origin}
                selected={selected}
                hovered={hovered}
                focus={focus}
                height={mapHeight}
                label={title ? `Map of ${title}` : "Map"}
                onPick={pickPin}
              />
            ) : null}
            <div ref={list} className={`placelist ${places.length === 1 ? "single" : ""}`}>
              {places.map((place, i) => (
                <PlaceCard
                  key={i}
                  place={place}
                  index={i}
                  selected={selected === i}
                  onPick={pickCard}
                  onHover={setHovered}
                  cardRef={(el) => {
                    cards.current[i] = el;
                  }}
                />
              ))}
            </div>
          </div>
        ) : null}
      </div>
    </Card>
  );
}
