import type { Section } from "@diablo/hub";
import { Icon } from "../../ui/Icon";
import { turnWords, type Turn } from "../turns";

export function SectionHead({
  section,
  turn,
  onStop,
  hasPanel,
  showPanel,
  onPanel,
}: {
  section: Section;
  turn: Turn | undefined;
  onStop: () => void;
  hasPanel: boolean;
  showPanel: boolean;
  onPanel: () => void;
}) {
  return (
    <header className="sectionhead">
      <span className="accent" />
      <h1 title={section.brief || section.name}>{section.name}</h1>
      {turn ? (
        <span className="headstate" title={turn.steps.map((s) => s.step).join("\n") || "Thinking"}>
          <span className="pulse" /> {turnWords(turn)}
        </span>
      ) : null}
      <span className="headright">
        {turn ? (
          <button type="button" className="button small" onClick={onStop} title="Stop the turn running here">
            <Icon name="stop" size={14} /> Stop
          </button>
        ) : null}
        {hasPanel ? (
          <button
            type="button"
            className={`button small panelswitch ${showPanel ? "on" : ""}`}
            onClick={onPanel}
            title={showPanel ? "Back to the conversation" : `Show the ${section.name} panel`}
          >
            {showPanel ? "Chat" : "Panel"}
          </button>
        ) : null}
      </span>
    </header>
  );
}
