import type { Permission, PermissionPart, PermissionTool } from "@diablo/hub";
import { useCallback, useEffect, useState } from "react";
import { errorText, useHub, useHubEvents } from "../lib/hub";
import { useToast } from "../lib/toast";
import { fill, WORDS } from "../lib/words";
import { Icon } from "../ui/Icon";
import { ApprovalTabs } from "./Standing";

const W = WORDS.standing;

function Tool({ tool, busy, onPick }: { tool: PermissionTool; busy: boolean; onPick: (gate: Permission) => void }) {
  return (
    <li className="link-tool">
      <div>
        <span className="link-tool-name">
          <span>{tool.title}</span>
        </span>
        <span className="plan-select link-gate" data-gate={tool.gate}>
          <select className="input" aria-label={fill(W.gate_of, { name: tool.title })} value={tool.gate} disabled={busy} onChange={(e) => onPick(e.target.value as Permission)}>
            {tool.ways.map((way) => (
              <option key={way} value={way}>
                {W.gates[way]}
              </option>
            ))}
          </select>
          <Icon name="chevron" size={13} />
        </span>
      </div>
    </li>
  );
}

/** What each tool may do without him, by the part it belongs to. */
export function Permissions() {
  const { hub } = useHub();
  const toast = useToast();
  const [parts, setParts] = useState<PermissionPart[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState("");

  const load = useCallback(() => {
    hub.permissions().then(
      (found) => {
        setParts(found);
        setFailed(false);
      },
      (e) => {
        setFailed(true);
        toast(errorText(e), "fail");
      },
    );
  }, [hub, toast]);
  useEffect(load, [load]);
  useHubEvents((e) => {
    if (e.kind === "permissions") load();
  });

  const pick = async (tool: string, gate: Permission) => {
    setBusy(tool);
    try {
      setParts(await hub.permit(tool, gate));
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="page nod-page">
      <header className="pagehead">
        <h1>Approvals and asks</h1>
      </header>
      <ApprovalTabs on="tools" />
      {parts === null && failed ? (
        <div className="empty-card">
          <Icon name="shield" size={24} />
          <strong>{W.failed}</strong>
          <button type="button" className="button" onClick={load}>
            {W.retry}
          </button>
        </div>
      ) : null}
      <div className="stack-list">
        {parts?.map((part) => (
          <section key={part.id} className="nod-card permission-card">
            <h2>{part.title}</h2>
            <ul className="link-tools">
              {part.tools.map((tool) => (
                <Tool key={tool.name} tool={tool} busy={busy === tool.name} onPick={(gate) => void pick(tool.name, gate)} />
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}
