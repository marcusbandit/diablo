import { startActivityAsync } from "expo-intent-launcher";
import { Linking, Platform } from "react-native";

import { GMAIL_LINK_ACTIVITY, GMAIL_PACKAGE, openMail } from "./gmailOpen";

/** Opens a mail link in the Gmail app first and in the browser when the app is not there. */
export function openInGmail(url: string): void {
  void openMail(url, {
    os: Platform.OS,
    gmailApp: (u) => startActivityAsync("android.intent.action.VIEW", { data: u, packageName: GMAIL_PACKAGE, className: GMAIL_LINK_ACTIVITY }),
    link: (u) => Linking.openURL(u),
  });
}
