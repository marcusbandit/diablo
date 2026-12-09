const str = (v: unknown) => (typeof v === "string" ? v : v == null ? "" : String(v));

export type Mail = {
  from: string;
  address: string;
  subject: string;
  summary: string;
  account: string;
  url: string;
  unread: boolean;
  dueWords: string;
  dueState: "past" | "soon" | "later" | "";
  note: string;
  code: string;
};

/** The hub's mail block as the card reads it; a field it lacks is empty. */
export function parseMail(b: Record<string, unknown>): Mail {
  const due = str(b.due_state);
  return {
    from: str(b.from) || str(b.address),
    address: str(b.address),
    subject: str(b.subject),
    summary: str(b.summary),
    account: str(b.account),
    url: /^https:\/\//.test(str(b.url)) ? str(b.url) : "",
    unread: b.unread === true,
    dueWords: str(b.due_words),
    dueState: due === "past" || due === "soon" || due === "later" ? due : "",
    note: str(b.note),
    code: str(b.code),
  };
}
