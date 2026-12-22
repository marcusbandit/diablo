import type { Approval } from "@diablo/hub";
import { OutPage } from "./OutPage";

/** All of what a yes covers: each field with its label, then the text. Nothing is cut. */
export function ApprovalDetail({ approval }: { approval?: Approval | null }) {
  const fields = approval?.fields ?? [];
  if (!approval || (!fields.length && !approval.body)) return null;
  return (
    <div className="approval-detail">
      {fields.length ? (
        <dl>
          {fields.map((field, i) => (
            <div key={`${field.label}:${i}`}>
              <dt>{field.label}</dt>
              <dd>{field.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {approval.body ? <pre>{approval.body}</pre> : null}
      {approval.page ? <OutPage artifact={approval.page.artifact} version={approval.page.version} /> : null}
    </div>
  );
}
