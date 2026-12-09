import { Linking } from "react-native";

import { openMail } from "./gmailOpen";

/** In a browser the web link is the whole answer. */
export function openInGmail(url: string): void {
  void openMail(url, {
    os: "web",
    gmailApp: () => Promise.reject(new Error("no app in a browser")),
    link: (u) => Linking.openURL(u),
  });
}
