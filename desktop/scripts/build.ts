import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import tokens from "../../design/tokens.json";
import { tokensCss, type TokenFile } from "../../web/src/lib/tokens.ts";

const HERE = join(import.meta.dir, "..");
const OUT = join(HERE, "out");
const REPO = process.env.DIABLO_REPO ?? process.env.GITHUB_REPOSITORY ?? "";

rmSync(OUT, { recursive: true, force: true });
mkdirSync(join(OUT, "connect"), { recursive: true });

async function bundle(from: string, to: string, options: Partial<Bun.BuildConfig>): Promise<void> {
  const built = await Bun.build({ entrypoints: [join(HERE, from)], external: ["electron"], ...options });
  if (!built.success) throw new AggregateError(built.logs, from);
  await Bun.write(join(OUT, to), built.outputs[0]!);
}

await bundle("src/main.ts", "main.cjs", { target: "node", format: "cjs", define: { DIABLO_REPO: JSON.stringify(REPO) } });
await bundle("src/preload.ts", "preload.cjs", { target: "node", format: "cjs" });
await bundle("connect/connect.ts", "connect/connect.js", { target: "browser", format: "iife" });

const font = (family: string, file: string, weight: number) =>
  `@font-face { font-family: "${family}"; src: url("${file.split("/").pop()}") format("woff2"); font-weight: ${weight}; }`;
const FONTS = [
  ["Roboto", "roboto/files/roboto-latin-400-normal.woff2", 400],
  ["Roboto", "roboto/files/roboto-latin-500-normal.woff2", 500],
  ["Bricolage Grotesque", "bricolage-grotesque/files/bricolage-grotesque-latin-500-normal.woff2", 500],
] as const;
for (const [, file] of FONTS) cpSync(join(HERE, "node_modules/@fontsource", file), join(OUT, "connect", file.split("/").pop()!));

const look = ["../web/src/styles/app.css", "../web/src/styles/nod-shell.css", "connect/connect.css"].map((f) => readFileSync(join(HERE, f), "utf8"));
writeFileSync(join(OUT, "connect/look.css"), [tokensCss(tokens as unknown as TokenFile), ...FONTS.map(([f, file, w]) => font(f, file, w)), ...look].join("\n"));
cpSync(join(HERE, "connect/index.html"), join(OUT, "connect/index.html"));
cpSync(join(HERE, "../web/public/icon.svg"), join(OUT, "connect/icon.svg"));
cpSync(join(HERE, "assets"), join(OUT, "assets"), { recursive: true });
