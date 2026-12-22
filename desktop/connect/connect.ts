import type { ConnectCalls } from "../src/calls.ts";

const connect = (window as unknown as { diabloConnect: ConnectCalls }).diabloConnect;
const el = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const [title, found, form, address, go, status, more] = [el("title"), el("found"), el<HTMLFormElement>("form"), el<HTMLInputElement>("address"), el<HTMLButtonElement>("go"), el("status"), el("more")];

const light = matchMedia("(prefers-color-scheme: light)");
const paint = () => (document.documentElement.dataset.theme = light.matches ? "light" : "dark");
light.addEventListener("change", paint);
paint();

function say(text: string, tone: "" | "bad" | "busy" = ""): void {
  status.textContent = text;
  status.className = `status ${tone}`;
  status.hidden = !text;
}

function button(label: string, primary: boolean, run: () => void): HTMLButtonElement {
  const b = document.createElement("button");
  b.type = "button";
  b.className = `button ${primary ? "primary" : ""}`;
  b.textContent = label;
  b.onclick = run;
  return b;
}

async function begin(): Promise<void> {
  const { hub, words: w } = await connect.now();
  const word = (key: string) => w[key] ?? "";

  const open = async (input: string) => {
    if (go.disabled) return;
    go.disabled = true;
    say(word("connecting"), "busy");
    const { error } = await connect.open(input).catch(() => ({ error: "silent" as const }));
    go.disabled = false;
    if (error) say(word(error), "bad");
  };

  const choose = async () => {
    title.textContent = word("find");
    address.placeholder = word("address");
    address.setAttribute("aria-label", word("address"));
    go.textContent = word("connect");
    form.hidden = false;
    more.hidden = true;
    address.focus();
    form.onsubmit = (e) => {
      e.preventDefault();
      void open(address.value);
    };
    say(word("looking"), "busy");
    const hubs = await connect.find().catch(() => []);
    if (status.textContent === word("looking")) say("");
    found.replaceChildren(
      ...hubs.map((h) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "connect-hub";
        const name = document.createElement("b");
        name.textContent = h.name;
        const at = document.createElement("span");
        at.textContent = h.url;
        b.append(name, at);
        b.onclick = () => void open(h.url);
        return b;
      }),
    );
  };

  if (!hub) return choose();
  title.textContent = word("away");
  form.hidden = true;
  say(hub, "busy");
  more.hidden = false;
  more.replaceChildren(button(word("retry"), true, () => void open(hub).then(() => status.classList.contains("bad") || say(hub, "busy"))), button(word("other"), false, () => void choose()));
}

void begin();
