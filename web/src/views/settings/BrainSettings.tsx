import type { BrainChoices, BrainInterface, BrainPart, FallbackCase, SettingRow } from "@diablo/hub";
import { useCallback, useEffect, useState } from "react";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { routeHash } from "../../lib/route";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Levels, ModelList, useModels } from "./ModelList";
import { useBrainPick } from "./ModelMenu";
import { Popover } from "./Popover";
import { Card, Failed, Line, Setting } from "./rows";
import { LEVELS, W } from "./words";

const CLAUDE = "claude";

function Interfaces({ all, value, onPick }: { all: BrainInterface[]; value: string; onPick: (id: string) => void }) {
  return (
    <div className="set-levels" role="radiogroup" aria-label={W.interface}>
      {all.map((each) => (
        <button key={each.id} type="button" role="radio" aria-checked={each.id === value} className={`set-level ${each.id === value ? "on" : ""}`} onClick={() => onPick(each.id)}>
          {each.name}
        </button>
      ))}
    </div>
  );
}

/** The interface, model and level that answer him. Another interface counts once a model of it is picked. */
function Main({ choices, onChange }: { choices: BrainChoices; onChange: () => void }) {
  const { now, busy, pick } = useBrainPick(choices);
  const [looking, setLooking] = useState(now.interface);
  useEffect(() => setLooking(now.interface), [now.interface]);
  const { models } = useModels(looking);
  const here = looking === now.interface;
  const levels = (here && !now.router && models?.find((m) => m.id === now.model)?.levels) || [];
  const problem = choices.interfaces.find((i) => i.id === CLAUDE)?.problem;
  const choose = (row: string, patch: Parameters<typeof pick>[1]) => void pick(row, patch).then((ok) => ok && onChange());
  const auto = { id: "auto", label: W.auto, on: here && !!now.router, onPick: () => choose("auto", { interface: CLAUDE, auto: true }) };

  return (
    <Card title={W.answers}>
      <div className="set-row-wrap">
        <Interfaces all={choices.interfaces.filter((i) => i.ready || i.id === now.interface)} value={looking} onPick={setLooking} />
        <a className="button small" href={routeHash({ view: "settings", section: "keys" })}>
          <Icon name="add" size={13} />
          {W.addKey}
        </a>
      </div>
      {looking === CLAUDE && problem ? <div className="set-problem">{problem === "signed_out" ? W.signedOut : W.notInstalled}</div> : null}
      <ModelList
        from={looking}
        value={here && !now.router ? now.model : null}
        extras={looking === CLAUDE ? [auto] : []}
        busy={busy}
        onPick={(m) => choose(m.id, { interface: looking, model: m.id })}
      />
      {levels.length ? (
        <Line label={W.level}>
          <Levels levels={levels} value={now.effort} disabled={busy !== null} onPick={(level) => choose("level", { effort: level })} />
        </Line>
      ) : null}
    </Card>
  );
}

function Face({ name, level }: { name: string; level?: string | null }) {
  return (
    <>
      <span className="brain-pick-name">{name}</span>
      {level ? <span className="brain-pick-level">{LEVELS[level] ?? level}</span> : null}
      <Icon name="chevron" size={12} />
    </>
  );
}

function PartPick({ part, onSave }: { part: BrainPart; onSave: (part: BrainPart, pick: { model?: string; effort?: string }) => Promise<void> }) {
  const [busy, setBusy] = useState<string | null>(null);
  const { models } = useModels(CLAUDE);
  const levels = models?.find((m) => m.id === part.model)?.levels ?? [];
  // One pick at a time: a level goes out with the model it is for.
  const save = (row: string, pick: { model?: string; effort?: string }) => {
    setBusy(row);
    void onSave(part, pick).finally(() => setBusy(null));
  };
  const usual = part.default;
  const standard = !!usual && part.model === usual.model && part.effort === usual.effort;
  const back = part.can_follow
    ? { id: "same", label: W.same, on: part.model === null, onPick: () => save("same", {}) }
    : { id: "usual", label: W.usual(usual?.name ?? ""), on: standard, onPick: () => save("usual", {}) };
  return (
    <Popover className="set-pick" title={part.label} now={`${part.name ?? W.same} ${part.effort ? (LEVELS[part.effort] ?? part.effort) : ""}`.trim()} face={<Face name={part.name ?? W.same} level={part.effort} />}>
      {() => (
        <>
          <ModelList from={CLAUDE} value={standard ? null : part.model} extras={[back]} busy={busy} onPick={(m) => save(m.id, { model: m.id })} />
          {part.model && levels.length ? (
            <div className="set-pop-foot">
              <Levels levels={levels} value={part.effort} disabled={busy !== null} onPick={(effort) => part.model && save("level", { model: part.model, effort })} />
            </div>
          ) : null}
        </>
      )}
    </Popover>
  );
}

function Fallback({ when, label, choices, onChange }: { when: FallbackCase; label: string; choices: BrainChoices; onChange: () => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const now = choices.fallbacks[when];
  const able = choices.interfaces.filter((i) => i.kind === "api" && i.ready);
  const [looking, setLooking] = useState(now?.interface ?? able[0]?.id ?? "");
  const [busy, setBusy] = useState<string | null>(null);

  const save = async (row: string, pick: { interface?: string; model?: string }, close: () => void) => {
    setBusy(row);
    try {
      await hub.setFallback(when, pick);
      onChange();
      close();
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(null);
    }
  };

  return (
    <Line label={label}>
      <Popover className="set-pick" title={label} now={now?.name ?? W.nobody} face={<Face name={now?.name ?? W.nobody} />}>
        {(close) => (
          <>
            <Interfaces all={able} value={looking} onPick={setLooking} />
            <ModelList
              from={looking}
              value={now?.interface === looking ? now.model : null}
              extras={[{ id: "nobody", label: W.nobody, on: !now, onPick: () => void save("nobody", {}, close) }]}
              busy={busy}
              onPick={(m) => void save(m.id, { interface: looking, model: m.id }, close)}
            />
          </>
        )}
      </Popover>
    </Line>
  );
}

export function BrainSettings({ rows, onSave }: { rows: SettingRow[]; onSave: (row: SettingRow, value: string) => void }) {
  const { hub, link } = useHub();
  const toast = useToast();
  const [choices, setChoices] = useState<BrainChoices | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    hub.brainChoices().then(
      (c) => {
        setChoices(c);
        setError("");
      },
      (e) => setError(errorText(e)),
    );
  }, [hub]);
  useEffect(load, [load]);
  // What changed while the page was cut off comes with no event.
  useEffect(() => {
    if (link === "live") load();
  }, [link, load]);
  useHubEvents((e) => {
    if (e.kind === "brain") load();
  });

  const savePart = async (part: BrainPart, pick: { model?: string; effort?: string }) => {
    try {
      const next = await hub.setBrainPart(part.id, pick);
      setChoices((c) => c && { ...c, parts: c.parts.map((p) => (p.id === next.id ? next : p)) });
    } catch (e) {
      toast(errorText(e), "fail");
    }
  };

  if (!choices) return error ? <Failed error={error} onRetry={load} /> : null;
  const parts = (group: BrainPart["group"]) =>
    choices.parts
      .filter((p) => p.group === group)
      .map((p) => (
        <Line key={p.id} label={p.label}>
          <PartPick part={p} onSave={savePart} />
        </Line>
      ));
  return (
    <>
      <Main choices={choices} onChange={load} />
      {choices.router ? (
        <Card title={W.auto}>
          {parts("auto")}
          {rows.map((row) => (
            <Setting key={row.key} row={row} onSave={(value) => onSave(row, value)} />
          ))}
        </Card>
      ) : null}
      <Card title={W.parts}>{parts("work")}</Card>
      {choices.interfaces.some((i) => i.kind === "api" && i.ready) ? (
        <Card title={W.fallbacks}>
          <Fallback when="failed" label={W.failed} choices={choices} onChange={load} />
          <Fallback when="signed_out" label={W.signedOutCase} choices={choices} onChange={load} />
        </Card>
      ) : null}
    </>
  );
}
