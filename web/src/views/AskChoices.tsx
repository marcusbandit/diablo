import { useState } from "react";
import { togglePick, type AskOption } from "../lib/asks";

/**
 * The options of one question and a box for his own words. A single choice answers on the tap;
 * a multi one toggles picks and sends them with Answer.
 */
export function AskChoices({
  options,
  multi,
  allowText,
  busy,
  onAnswer,
  onDismiss,
}: {
  options: AskOption[];
  multi: boolean;
  allowText: boolean;
  busy: boolean;
  onAnswer: (choices: number[], text: string) => Promise<boolean>;
  onDismiss?: () => void;
}) {
  const [picked, setPicked] = useState<number[]>([]);
  const [words, setWords] = useState("");

  const send = async (choices: number[], text: string) => {
    if (await onAnswer(choices, text.trim())) {
      setPicked([]);
      setWords("");
    }
  };

  const ready = picked.length > 0 || words.trim().length > 0;
  const showForm = multi || allowText;

  return (
    <>
      {options.length > 0 ? (
        <div className={`ask-options ${multi ? "multi" : ""}`} role={multi ? "group" : undefined}>
          {options.map((opt) => {
            const idx = opt.index;
            const on = picked.includes(idx);
            return (
              <button
                key={idx}
                type="button"
                className={`ask-option ${opt.recommended ? "recommended" : ""} ${on ? "on" : ""}`}
                aria-pressed={multi ? on : undefined}
                disabled={busy}
                onClick={() => (multi ? setPicked((p) => togglePick(p, idx, true)) : send([idx], allowText ? words : ""))}
              >
                <span className="ask-option-head">
                  {multi ? <span className="ask-check" aria-hidden="true" /> : null}
                  <b>{opt.label}</b>
                  {opt.recommended ? <span className="mini-tag">Recommended</span> : null}
                </span>
                {opt.description ? <span className="ask-option-desc">{opt.description}</span> : null}
              </button>
            );
          })}
        </div>
      ) : null}
      {showForm || onDismiss ? (
        <form
          className="approval-reply"
          onSubmit={(e) => {
            e.preventDefault();
            if (ready) send(picked, words);
          }}
        >
          {allowText ? (
            <input
              className="input"
              type="text"
              value={words}
              disabled={busy}
              placeholder={options.length ? "Or answer in your own words" : "Your answer"}
              onChange={(e) => setWords(e.target.value)}
            />
          ) : null}
          {showForm ? (
            <button type="submit" className={`button ${multi && picked.length ? "primary" : ""}`} disabled={busy || !ready}>
              {multi && picked.length ? `Answer with ${picked.length}` : "Send"}
            </button>
          ) : null}
          {onDismiss ? (
            <button type="button" className="ghost" disabled={busy} onClick={onDismiss}>
              Dismiss
            </button>
          ) : null}
        </form>
      ) : null}
    </>
  );
}
