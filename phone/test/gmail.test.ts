import { describe, expect, test } from "bun:test";

import { GMAIL_IOS_SCHEME, openMail, type MailLaunchers } from "../src/gmailOpen";

const URL = "https://mail.google.com/mail/u/?authuser=you%40example.com#search/rfc822msgid%3Aone%40example.com";

function fake(os: string, fail: { app?: boolean; link?: string[] } = {}) {
  const calls: string[] = [];
  const l: MailLaunchers = {
    os,
    gmailApp: async (u) => {
      calls.push(`app ${u}`);
      if (fail.app) throw new Error("no activity");
    },
    link: async (u) => {
      calls.push(`link ${u}`);
      if (fail.link?.includes(u)) throw new Error("cannot open");
    },
  };
  return { l, calls };
}

describe("open mail", () => {
  test("android goes to the Gmail app with the message's address and stops there", async () => {
    const { l, calls } = fake("android");
    expect(await openMail(URL, l)).toBe("gmail-app");
    expect(calls).toEqual([`app ${URL}`]);
  });

  test("android falls back to the web link when the app is missing", async () => {
    const { l, calls } = fake("android", { app: true });
    expect(await openMail(URL, l)).toBe("web");
    expect(calls).toEqual([`app ${URL}`, `link ${URL}`]);
  });

  test("ios tries the Gmail scheme first, then the web link", async () => {
    const ok = fake("ios");
    expect(await openMail(URL, ok.l)).toBe("gmail-app");
    expect(ok.calls).toEqual([`link ${GMAIL_IOS_SCHEME}`]);
    const missing = fake("ios", { link: [GMAIL_IOS_SCHEME] });
    expect(await openMail(URL, missing.l)).toBe("web");
    expect(missing.calls).toEqual([`link ${GMAIL_IOS_SCHEME}`, `link ${URL}`]);
  });

  test("a browser opens the web link only", async () => {
    const { l, calls } = fake("web");
    expect(await openMail(URL, l)).toBe("web");
    expect(calls).toEqual([`link ${URL}`]);
  });

  test("reports a failure instead of throwing when nothing opens", async () => {
    const { l } = fake("android", { app: true, link: [URL] });
    expect(await openMail(URL, l)).toBe("failed");
  });

  test("never hands a link that is not https to anything", async () => {
    const { l, calls } = fake("android");
    expect(await openMail("javascript:alert(1)", l)).toBe("failed");
    expect(calls).toEqual([]);
  });
});
