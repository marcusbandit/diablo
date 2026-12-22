/** His own calendars: docs/api.md, "Calendars". */

export type AccountKind = "google" | "outlook" | "caldav" | "ics";

export type OwnCalendar = { id: number; name: string; color: string; shown: boolean; writes: boolean };

/** One account. `problem` says in plain words why it cannot be read, and `fixed` that it is set in the hub's own files. */
export type CalendarAccount = {
  id: string;
  kind: AccountKind;
  name: string;
  user: string;
  problem: string;
  signed_out: boolean;
  checked: number | null;
  fixed: boolean;
  calendars: OwnCalendar[];
};

export type NewCalendarAccount = { kind: "ics" | "caldav"; address: string; name?: string; user?: string; password?: string };

/** What he needs to make an app of his own: the page to open, the address it is to send him back to, whether that is one
 *  nobody answers so he brings it back by hand, and whether the hub has an app already. */
export type Door = { open: string; back: string; paste: boolean; known: boolean };

/** Something planned. `at` is empty for a whole day, `until` the last day of what takes several, and `source` the calendar it is in, empty
 *  for what the hub keeps itself. */
export type Planned = { kind: string; title: string; day: string; until: string; at: string; end: string; source: string; color: string; note: string; unconfirmed: boolean };

export type Agenda = { today: string; entries: Planned[] };
