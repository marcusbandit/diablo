import { describe, expect, test } from "bun:test";
import { hubAnswers, secureAddress } from "../src/lib/secure";

const HTTPS = "https://diablo.example.ts.net";

describe("the https address", () => {
  test("a page on plain http is offered the same room there", () => {
    expect(secureAddress(false, HTTPS, "/app/#/s/house")).toBe(`${HTTPS}/app/#/s/house`);
  });

  test("nothing is offered on https, or by a hub without the address", () => {
    expect(secureAddress(true, HTTPS, "/app/")).toBeNull();
    expect(secureAddress(false, "", "/app/")).toBeNull();
    expect(secureAddress(false, undefined, "/app/")).toBeNull();
  });

  test("never an address that is not https, nor another host", () => {
    expect(secureAddress(false, "http://diablo.example.ts.net", "/app/")).toBeNull();
    expect(secureAddress(false, HTTPS, "//elsewhere.example/app/")).toBeNull();
    expect(secureAddress(false, "nonsense", "/app/")).toBeNull();
  });

  test("it counts once a hub has answered there", async () => {
    const asked: string[] = [];
    const says = (body: unknown, status = 200) =>
      (async (url: string) => {
        asked.push(url);
        return new Response(JSON.stringify(body), { status });
      }) as unknown as typeof fetch;
    expect(await hubAnswers(HTTPS, says({ ok: true }))).toBe(true);
    expect(asked).toEqual([`${HTTPS}/v1/health`]);
    expect(await hubAnswers(HTTPS, says({ detail: "mirror" }, 503))).toBe(false);
    expect(await hubAnswers(HTTPS, says({}))).toBe(false);
    expect(await hubAnswers(HTTPS, (async () => { throw new TypeError("no route"); }) as unknown as typeof fetch)).toBe(false);
  });
});
