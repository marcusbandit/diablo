import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/roboto/400.css";
import "@fontsource/roboto/500.css";
import "@fontsource/bricolage-grotesque/500.css";
import "@fontsource/bricolage-grotesque/800.css";
import tokens from "../../design/tokens.json";
import { App } from "./App";
import { applyTheme, readTheme } from "./lib/theme";
import { tokensCss, type TokenFile } from "./lib/tokens";
import "./styles/app.css";
import "./styles/nod-shell.css";
import "./styles/sidebar.css";
import "./styles/places.css";
import "./styles/chat.css";
import "./styles/blocks.css";
import "./styles/find.css";
import "./styles/artifacts.css";
import "./styles/schedules.css";
import "./styles/send-later.css";
import "./styles/group.css";
import "./styles/skills.css";
import "./styles/connections.css";
import "./styles/chats.css";
import "./styles/browser.css";
import "./styles/pictures.css";
import "./styles/calls.css";
import "./styles/online.css";
import "./styles/calendars.css";
import "./styles/settings.css";
import "./styles/attach.css";

const style = document.createElement("style");
style.dataset.tokens = "design/tokens.json";
style.textContent = tokensCss(tokens as unknown as TokenFile);
document.head.prepend(style);
applyTheme(readTheme());

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
