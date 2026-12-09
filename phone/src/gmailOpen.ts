export const GMAIL_PACKAGE = "com.google.android.gm";
export const GMAIL_LINK_ACTIVITY = "com.google.android.gm.InterceptedAppLinkAlias";
export const GMAIL_IOS_SCHEME = "googlegmail://";

/** What the platform can do for a mail link. Each call rejects when it could not open anything. */
export type MailLaunchers = {
  os: string;
  /** Android: a VIEW intent for the address, aimed at the Gmail app's own link activity so no browser can take it. */
  gmailApp(url: string): Promise<unknown>;
  /** The system's handler for an address or a scheme: the browser, or an app that claims it. */
  link(url: string): Promise<unknown>;
};

/** Which way in a mail link took, for the tests and for anyone reading a log. */
export type MailRoute = "gmail-app" | "web" | "failed";

/**
 * Opens a mail link in the Gmail app when there is one and in the browser when not. On Android the
 * app gets the same address the web gets, so it lands on the same message. iOS has no address for
 * a message, so there the app is only brought up when it is installed. A browser keeps the link.
 */
export async function openMail(url: string, l: MailLaunchers): Promise<MailRoute> {
  if (!/^https:\/\//i.test(url)) return "failed";
  const apps =
    l.os === "android" ? [() => l.gmailApp(url)] : l.os === "ios" ? [() => l.link(GMAIL_IOS_SCHEME)] : [];
  for (const go of apps) {
    try {
      await go();
      return "gmail-app";
    } catch {
      continue;
    }
  }
  try {
    await l.link(url);
    return "web";
  } catch {
    return "failed";
  }
}
