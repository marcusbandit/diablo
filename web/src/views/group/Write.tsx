import { useEffect, useRef } from "react";
import { SendButton } from "../composer/SendButton";
import { MicButton, useVoiceNote } from "../composer/VoiceNote";
import { WORDS as W } from "./words";

/** The line he writes to the room. */
export function Write({ value, focus, running, sending, onChange, onSend, onStop }: { value: string; focus: number; running: boolean; sending: boolean; onChange: (text: string) => void; onSend: () => void; onStop: () => void }) {
  const area = useRef<HTMLTextAreaElement>(null);
  const note = useVoiceNote((heard) => {
    onChange(value ? `${value.trimEnd()} ${heard}` : heard);
    area.current?.focus();
  });
  useEffect(() => {
    const el = area.current;
    el?.focus();
    el?.setSelectionRange(el.value.length, el.value.length);
  }, [focus]);
  const ready = value.trim().length > 0 && !sending && !note.transcribing;
  const submit = () => ready && onSend();
  return (
    <form
      className={`composer nod-composer ${ready ? "typed" : ""}`}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <div className="composer-field" data-value={value}>
        <textarea
          ref={area}
          rows={1}
          value={value}
          placeholder={W.placeholder}
          aria-label={W.placeholder}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
            e.preventDefault();
            submit();
          }}
        />
      </div>
      <div className="composer-bar">
        <div className="composer-tools">
          <MicButton note={note} />
        </div>
        <div className="composer-actions">
          <SendButton running={running} canSend={ready} onStop={onStop} />
        </div>
      </div>
    </form>
  );
}
