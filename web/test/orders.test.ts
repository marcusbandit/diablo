import { describe, expect, test } from "bun:test";
import type { Order, OrderTrigger } from "@diablo/hub";
import { emptyOrder, mayOf, orderDraft, orderOf, orderReady } from "../src/views/schedules/order";

const field = (name: string) => ({ name, label: name, hint: "" });
const mail = { kind: "mail", label: "A new mail", who: "from", fields: [field("from"), field("subject")] } as unknown as OrderTrigger;
const build = { kind: "github.build", label: "A build", who: "", fields: [field("repo")] } as unknown as OrderTrigger;
const draft = { ...emptyOrder("mail"), text: " Put it on my list " };

describe("a standing order", () => {
  test("needs a sentence, a trigger and a cap within bounds", () => {
    expect(orderReady(draft, mail)).toBe(true);
    expect(orderReady({ ...draft, text: "  " }, mail)).toBe(false);
    expect(orderReady(draft, undefined)).toBe(false);
    for (const cap of ["0", "101", "1.5", "", "many"]) expect(orderReady({ ...draft, cap }, mail)).toBe(false);
  });
  test("never writes to someone or starts work with nobody named", () => {
    expect(orderReady({ ...draft, mail: " , " }, mail)).toBe(false);
    expect(orderReady({ ...draft, work: "" }, mail)).toBe(false);
    expect(orderReady({ ...draft, kind: "github.build", work: "" }, build)).toBe(true);
  });
  test("may do what is switched on and nothing more", () => {
    expect(mayOf(draft, mail)).toEqual([]);
    expect(mayOf({ ...draft, does: ["add_task"], sender: true, mail: "alex@example.com, sam@example.com" }, mail)).toEqual([
      { do: "add_task", to: "" }, { do: "send_mail", to: "sender" }, { do: "send_mail", to: "alex@example.com" }, { do: "send_mail", to: "sam@example.com" },
    ]);
  });
  test("answers the sender only where there is one", () => {
    expect(mayOf({ ...draft, sender: true }, build)).toEqual([]);
  });
  test("starts work in the repo of the event only when none is named", () => {
    expect(mayOf({ ...draft, work: "" }, build)).toEqual([{ do: "start_work", to: "" }]);
    expect(mayOf({ ...draft, work: "garden" }, build)).toEqual([{ do: "start_work", to: "garden" }]);
  });
  test("leaves behind the filters of another trigger", () => {
    const sent = orderOf({ ...draft, filters: { from: " shop@example.com ", subject: " ", repo: "garden" } }, mail);
    expect(sent.filters).toEqual({ from: "shop@example.com" });
    expect(sent.text).toBe("Put it on my list");
  });
  test("looks at a connection with all its tool needs", () => {
    const poll = { kind: "connection.poll", label: "", who: "", fields: [field("text")] } as unknown as OrderTrigger;
    const tools = [{ tool: "board-list", title: "Board, List", inputs: ["column", "limit"], required: ["column"] }];
    const start = { ...draft, kind: "connection.poll" };
    expect(orderReady(start, poll, tools)).toBe(false);
    const look = { tool: "board-list", inputs: { limit: "5" }, every: "30", key: "", changed: false };
    expect(orderReady({ ...start, look }, poll, tools)).toBe(false);
    const whole = { ...start, look: { ...look, inputs: { column: " Doing ", limit: "" } } };
    expect(orderReady(whole, poll, tools)).toBe(true);
    expect(orderOf(whole, poll).look).toEqual({ tool: "board-list", arguments: { column: "Doing" }, every: 30, key: "", changed: false });
    expect(orderOf(draft, mail).look).toBeUndefined();
    const kept = { tool: "board-list", arguments: { limit: 5, filter: { state: "open" }, ids: [1, 2] }, every: 30, key: "", changed: false };
    const row = orderDraft({ title: "Cards", text: "Tell me", kind: "connection.poll", filters: {}, only_if: "", look: kept, may: [], cap: 5, model: "", effort: "", lands: "room", notify: false } as unknown as Order);
    expect(orderOf({ ...row, title: "New" }, poll).look).toBeUndefined();
    expect(orderOf({ ...row, look: { ...row.look, inputs: { ...row.look.inputs, limit: "6" } } }, poll).look?.arguments).toEqual({ limit: "6", filter: { state: "open" }, ids: [1, 2] });
  });
  test("keeps a call as his yes fixed it, or takes it away whole", () => {
    const may = [{ do: "call_make", to: "Example Bikes", given: { who: "Example Bikes", number: "+4520123456", most: 0.6 } }];
    const row = orderDraft({ title: "Bike", text: "Call Example Bikes", kind: "mail", filters: {}, only_if: "", look: {}, may, cap: 1, model: "", effort: "", lands: "room", notify: false } as unknown as Order);
    expect(row.does).toEqual([]);
    expect(mayOf(row, mail)).toEqual(may);
    expect(mayOf({ ...row, whole: [] }, mail)).toEqual([]);
  });
  test("comes back from the form the way it went in", () => {
    const may = [{ do: "add_task", to: "" }, { do: "send_mail", to: "sender" }, { do: "send_mail", to: "alex@example.com" }];
    const row = { title: "Parcels", text: "Put it on my list", kind: "mail", filters: { from: "shop@example.com" }, only_if: "", look: {}, may, cap: 5, model: "", effort: "", lands: "room", notify: false } as unknown as Order;
    const sent = orderOf(orderDraft(row), mail);
    expect(sent).toMatchObject({ title: "Parcels", text: "Put it on my list", kind: "mail", filters: { from: "shop@example.com" }, may, cap: 5 });
  });
});
