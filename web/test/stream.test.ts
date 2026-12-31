import { HubError, type HubEvent } from "@diablo/hub";
import { describe, expect, test } from "bun:test";
import { follow, type Link } from "../src/lib/stream";

const WAITS = { again: 5, down: 5, silent: 40 };
const rest = (ms: number) => new Promise((done) => setTimeout(done, ms));
type Opts = { ping?: number; text?: boolean; signal?: AbortSignal; onBytes?: () => void };

function setup(streams: ((on: (event: HubEvent) => void, opts: Opts) => Promise<void>)[], whoami: () => Promise<unknown> = async () => ({})) {
  const links: Link[] = [];
  const events: string[] = [];
  const seen: Opts[] = [];
  let revoked = 0;
  const hub = {
    events: (on: (event: HubEvent) => void, opts: Opts = {}) => {
      seen.push(opts);
      return streams[Math.min(seen.length, streams.length) - 1](on, opts);
    },
    whoami,
  };
  const stop = follow(hub as never, { event: (e) => events.push(e.kind), link: (l) => links.push(l), revoked: () => revoked++ }, WAITS);
  return { links, events, seen, stop, revoked: () => revoked };
}

const held = (opts: Opts) => new Promise<void>((_, fail) => opts.signal?.addEventListener("abort", () => fail(new Error("aborted"))));

describe("the live stream", () => {
  test("hands on events and asks for typed words", async () => {
    const run = setup([
      (on, opts) => {
        opts.onBytes?.();
        on({ kind: "message" } as HubEvent);
        return held(opts);
      },
    ]);
    await rest(10);
    run.stop();
    expect(run.events).toEqual(["message"]);
    expect(run.links).toEqual(["live"]);
    expect([run.seen[0].ping, run.seen[0].text]).toEqual([30, true]);
    expect(run.seen[0].signal?.aborted).toBe(true);
  });

  test("opens a new one when it ends", async () => {
    const run = setup([async (_, opts) => opts.onBytes?.(), (_, opts) => (opts.onBytes?.(), held(opts))]);
    await rest(30);
    run.stop();
    expect(run.links).toEqual(["live", "connecting", "live"]);
  });

  test("a stream that says nothing counts as gone", async () => {
    const run = setup([(_, opts) => (opts.onBytes?.(), held(opts))]);
    await rest(70);
    run.stop();
    expect(run.seen.length).toBeGreaterThan(1);
    expect(run.links.slice(0, 2)).toEqual(["live", "down"]);
  });

  test("a browser the hub no longer knows is signed out and asks no more", async () => {
    const refused = async () => {
      throw new HubError(403, "forbidden");
    };
    const run = setup([refused], refused);
    await rest(30);
    expect([run.revoked(), run.seen.length]).toEqual([1, 1]);
    run.stop();
  });

  test("a hub that is down is asked again", async () => {
    const run = setup(
      [async () => Promise.reject(new HubError(0, "cannot reach the hub")), (_, opts) => (opts.onBytes?.(), held(opts))],
      async () => Promise.reject(new HubError(0, "cannot reach the hub")),
    );
    await rest(30);
    run.stop();
    expect(run.links).toEqual(["down", "live"]);
    expect(run.revoked()).toBe(0);
  });
});
