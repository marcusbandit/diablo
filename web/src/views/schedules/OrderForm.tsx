import type { Order, OrderList } from "@diablo/hub";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { fill } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { Field, HowFields, Pick } from "./fields";
import { LookFields } from "./LookFields";
import { CAP_MOST, MAIL, orderOf, orderReady, POLL, type OrderDraft } from "./order";
import { sentence } from "./ScheduleForm";
import { WORDS } from "./words";

const F = WORDS.form;
const O = WORDS.order;

function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" className={`plan-chip ${on ? "on" : ""}`} aria-pressed={on} onClick={onClick}>
      {on ? <Icon name="done" size={13} /> : null}
      {children}
    </button>
  );
}

/** Adds a standing order, or changes the one it is given. kinds is what switches a new one to scheduled work. */
export function OrderForm({ row, start, list, kinds, onClose, onSaved }: { row?: Order; start: OrderDraft; list: OrderList; kinds?: ReactNode; onClose: () => void; onSaved: () => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const [draft, setDraft] = useState(start);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");
  const text = useRef<HTMLTextAreaElement>(null);
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    text.current?.focus();
    return () => {
      here.current = false;
    };
  }, []);
  const set = (change: Partial<OrderDraft>) => {
    setDraft((d) => ({ ...d, ...change }));
    setProblem("");
  };

  const trigger = list.triggers.find((each) => each.kind === draft.kind);
  const made = orderOf(draft, trigger);
  const ready = orderReady(draft, trigger, list.looks.tools) && (!row || JSON.stringify(made) !== JSON.stringify(orderOf(start, list.triggers.find((each) => each.kind === start.kind))));
  const can = (what: string) => list.may.find((each) => each.do === what)?.title;
  const mail = can("send_mail");
  const work = can("start_work");
  const flip = (what: string) => set({ does: draft.does.includes(what) ? draft.does.filter((each) => each !== what) : [...draft.does, what] });

  const save = async () => {
    if (!ready || saving) return;
    setSaving(true);
    try {
      if (row) await hub.changeOrder(row.id, made);
      else await hub.addOrder(made);
      toast(WORDS.toasts.order_saved);
      onSaved();
      if (here.current) onClose();
    } catch (e) {
      if (!here.current) return toast(errorText(e), "fail");
      setProblem(errorText(e));
      setSaving(false);
    }
  };

  const title = row ? O.title_edit : O.title_new;
  return (
    <Modal label={title} className="plan-modal" onClose={onClose}>
      <form
        className="plan-form"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void save();
        }}
      >
        <header>
          <h2>{title}</h2>
          <button type="button" className="ghost" onClick={onClose} aria-label={F.cancel} title={F.cancel}>
            <Icon name="close" size={16} />
          </button>
        </header>
        <div className="plan-body">
          {kinds}
          <Field label={O.when} wide>
            <Pick value={trigger ? draft.kind : ""} onChange={(kind) => set({ kind, filters: {} })}>
              {trigger ? null : <option value="">{O.off}</option>}
              {list.triggers.filter((each) => each.kind !== POLL || each.kind === draft.kind || list.looks.tools.length > 0).map((each) => (
                <option key={each.kind} value={each.kind}>
                  {each.title}
                </option>
              ))}
            </Pick>
          </Field>
          {trigger?.kind === POLL ? <LookFields value={draft.look} looks={list.looks} onChange={(look) => set({ look })} /> : null}
          {trigger?.fields.map((field) => (
            <Field key={field.name} label={field.label}>
              {field.options.length && !draft.filters[field.name]?.includes(",") ? (
                <Pick value={draft.filters[field.name] ?? ""} onChange={(value) => set({ filters: { ...draft.filters, [field.name]: value } })}>
                  <option value="">{O.any}</option>
                  {draft.filters[field.name] && !field.options.some(([value]) => value === draft.filters[field.name]) ? <option value={draft.filters[field.name]}>{draft.filters[field.name]}</option> : null}
                  {field.options.map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </Pick>
              ) : (
                <input className="input" value={draft.filters[field.name] ?? ""} maxLength={200} placeholder={O.any} onChange={(e) => set({ filters: { ...draft.filters, [field.name]: e.target.value } })} />
              )}
            </Field>
          ))}
          <Field label={O.only_if} wide>
            <input className="input" value={draft.only_if} maxLength={300} placeholder={O.only_if_example} onChange={(e) => set({ only_if: e.target.value })} />
          </Field>
          <Field label={F.task_text} wide>
            <textarea ref={text} className="input" rows={3} value={draft.text} maxLength={2000} onChange={(e) => set({ text: e.target.value })} />
          </Field>

          <div className="plan-field wide" role="group" aria-label={O.may}>
            <span>{O.may}</span>
            <div className="plan-chips">
              {list.may.filter((each) => each.do !== "send_mail" && each.do !== "start_work").map((each) => (
                <Chip key={each.do} on={draft.does.includes(each.do)} onClick={() => flip(each.do)}>
                  {each.title}
                </Chip>
              ))}
              {list.reads.filter((each) => start.does.includes(each.do)).map((each) => (
                <Chip key={each.do} on={draft.does.includes(each.do)} onClick={() => flip(each.do)}>
                  {each.title}
                </Chip>
              ))}
              {start.whole.map((each) => (
                <Chip key={each.do} on={draft.whole.includes(each)} onClick={() => set({ whole: draft.whole.includes(each) ? draft.whole.filter((one) => one !== each) : [...draft.whole, each] })}>
                  {fill(each.do === "call_make" ? O.call : O.join, { name: each.to })}
                </Chip>
              ))}
              {mail && trigger?.kind === MAIL ? (
                <Chip on={draft.sender} onClick={() => set({ sender: !draft.sender })}>
                  {O.sender}
                </Chip>
              ) : null}
              {mail ? (
                <Chip on={draft.mail !== null} onClick={() => set({ mail: draft.mail === null ? "" : null })}>
                  {O.mail}
                </Chip>
              ) : null}
              {work ? (
                <Chip on={draft.work !== null} onClick={() => set({ work: draft.work === null ? "" : null })}>
                  {O.work}
                </Chip>
              ) : null}
            </div>
          </div>
          {draft.mail !== null ? (
            <Field label={O.mail_to} wide>
              <input className="input" value={draft.mail} placeholder="alex@example.com" spellCheck={false} onChange={(e) => set({ mail: e.target.value })} />
            </Field>
          ) : null}
          {draft.work !== null ? (
            <Field label={O.work_in} wide>
              <input className="input" value={draft.work} placeholder={trigger?.fields.some((field) => field.name === "repo") ? O.work_same : ""} spellCheck={false} onChange={(e) => set({ work: e.target.value })} />
            </Field>
          ) : null}

          <Field label={F.name}>
            <input className="input" value={draft.title} maxLength={80} onChange={(e) => set({ title: e.target.value })} />
          </Field>
          <Field label={O.cap}>
            <input className="input" type="number" min={1} max={CAP_MOST} value={draft.cap} onChange={(e) => set({ cap: e.target.value })} />
          </Field>
          <HowFields value={draft} onChange={set} />
        </div>
        <footer>
          {problem ? <span className="plan-problem" role="alert">{sentence(problem)}</span> : null}
          <button type="button" className="button" onClick={onClose}>
            {F.cancel}
          </button>
          <button type="submit" className="button primary" disabled={!ready || saving}>
            {saving ? F.saving : F.save}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
