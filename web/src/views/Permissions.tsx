import type { Permission, PermissionPart, PermissionTool } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub, useHubEvents } from "../lib/hub";
import { useToast } from "../lib/toast";
import { fill, WORDS } from "../lib/words";
import { Icon } from "../ui/Icon";
import { ApprovalTabs } from "./Standing";

const W = WORDS.standing;

function Tool({ tool, picked, onPick }: { tool: PermissionTool; picked: Permission; onPick: (gate: Permission) => void }) {
  return (
    <li className="link-tool">
      <div>
        <span className="link-tool-name">
          <span>{tool.title}</span>
        </span>
        <span className="plan-select link-gate" data-gate={picked}>
          <select className="input" aria-label={fill(W.gate_of, { name: tool.title })} value={picked} onChange={(e) => onPick(e.target.value as Permission)}>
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
  const [picks, setPicks] = useState<Record<string, Permission>>({});
  const wanted = useRef<Record<string, Permission>>({});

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
    const sending = tool in wanted.current;
    wanted.current[tool] = gate;
    setPicks({ ...wanted.current });
    if (sending) return;
    let sent: Permission | undefined;
    try {
      while (sent !== wanted.current[tool]) {
        sent = wanted.current[tool] as Permission;
        setParts(await hub.permit(tool, sent));
      }
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      delete wanted.current[tool];
      setPicks({ ...wanted.current });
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
          <section key={part.id} className="nod-card">
            <h2>{part.title}</h2>
            <ul className="link-tools">
              {part.tools.map((tool) => (
                <Tool key={tool.name} tool={tool} picked={picks[tool.name] ?? tool.gate} onPick={(gate) => void pick(tool.name, gate)} />
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}
