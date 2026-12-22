/** The services he is connected to: docs/api.md, "Connections". */

export type Gate = "allow" | "ask" | "blocked";

/** `changed` marks one that says something else than when it was allowed. `print` names the tool as it is now. */
export type ConnectionTool = { tool: string; title: string; description: string; gate: Gate; changed: boolean; print: string };

export type ConnectionAuth = "none" | "bearer" | "header" | "oauth";

export type ConnectionState = "on" | "off" | "problem" | "new" | "waiting" | "unanswered";

/** A server at an address, or a program on the hub's computer. `question` is the card that waits for a yes. */
export type Connection = {
  id: string;
  name: string;
  kind: "http" | "stdio";
  url?: string;
  command?: string[];
  /** What it reaches or runs, whole, with every sign nobody sees written out. */
  shows: string;
  auth: ConnectionAuth;
  header: string;
  enabled: boolean;
  state: ConnectionState;
  question: string;
  problem: string;
  signed_out: boolean;
  checked: number | null;
  has_key: boolean;
  tools: ConnectionTool[];
};

export type NewConnection = { name: string; url?: string; command?: string[]; auth: ConnectionAuth; header?: string; secret?: string };

export type ConnectionChange = { name?: string; enabled?: boolean; url?: string; auth?: ConnectionAuth; header?: string; secret?: string };

/** The page he signs in on. With `paste` the page he ends on is not the hub's, and he brings its address back. */
export type SignInStart = { url: string; at: string; paste: boolean };
