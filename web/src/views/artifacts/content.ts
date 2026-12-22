/** What an artifact's content comes to: a table's cells, a chart's shape, a file's name. No drawing here. */

const EXTENSIONS: Record<string, string> = {
  bash: "sh", c: "c", "c++": "cpp", cpp: "cpp", "c#": "cs", csharp: "cs", css: "css", go: "go", haskell: "hs", html: "html", java: "java",
  javascript: "js", js: "js", json: "json", jsx: "jsx", kotlin: "kt", lua: "lua", markdown: "md", matlab: "m", perl: "pl", php: "php",
  python: "py", py: "py", r: "r", ruby: "rb", rust: "rs", scala: "scala", sh: "sh", shell: "sh", sql: "sql", swift: "swift", toml: "toml",
  ts: "ts", tsx: "tsx", typescript: "ts", xml: "xml", yaml: "yaml", yml: "yml", zsh: "sh",
};
const KINDS: Record<string, [extension: string, type: string]> = {
  html: ["html", "text/html"],
  markdown: ["md", "text/markdown"],
  svg: ["svg", "image/svg+xml"],
  chart: ["json", "application/json"],
  table: ["csv", "text/csv"],
};

export function fileOf(found: { title: string; kind: string; lang: string }): { name: string; type: string } {
  const [extension, type] = KINDS[found.kind] ?? [EXTENSIONS[found.lang.toLowerCase()] ?? "txt", "text/plain"];
  const stem = found.title.replace(/[\\/:*?"<>|\p{C}]+/gu, " ").replace(/\s+/g, " ").trim().replace(/^\.+/, "").slice(0, 80).trim() || "artifact";
  return { name: stem.toLowerCase().endsWith(`.${extension}`) ? stem : `${stem}.${extension}`, type };
}

/** The rows of a CSV, quoted cells and all. Tabs or semicolons are taken when the header has no comma. */
export function csvRows(text: string): string[][] {
  const header = text.split("\n", 1)[0];
  const between = header.includes(",") ? "," : header.includes("\t") ? "\t" : header.includes(";") ? ";" : ",";
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  const endCell = () => {
    row.push(cell);
    cell = "";
  };
  const endRow = () => {
    endCell();
    if (row.length > 1 || row[0].trim()) rows.push(row);
    row = [];
  };
  for (let i = text.charCodeAt(0) === 0xfeff ? 1 : 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') cell += c;
      else if (text[i + 1] === '"') cell += text[++i];
      else quoted = false;
    } else if (c === '"' && !cell) quoted = true;
    else if (c === between) endCell();
    else if (c === "\n") endRow();
    else if (c !== "\r") cell += c;
  }
  if (cell || row.length) endRow();
  return rows;
}

/** A cell as a number to sort by, or null: "1,240", "12.5 %" and "-3 kr" are numbers, "3 May" is not. */
export function cellNumber(cell: string): number | null {
  const found = /^[^\d\p{L}-]{0,2}(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(?:%|[\p{Sc}°]?\p{L}{0,3})$/u.exec(cell.trim());
  return found ? Number(found[1].replace(/,/g, "")) : null;
}

/** The columns that hold numbers: every filled cell is one. */
export function numberColumns(rows: string[][], width: number): boolean[] {
  return Array.from({ length: width }, (_, i) => {
    const cells = rows.slice(0, 200).map((r) => r[i] ?? "").filter((c) => c.trim());
    return cells.length > 0 && cells.every((c) => cellNumber(c) !== null);
  });
}

export function sortRows(rows: string[][], column: number, down: boolean): string[][] {
  const keyed = rows.map((row) => ({ row, text: (row[column] ?? "").trim(), number: cellNumber(row[column] ?? "") }));
  const turn = down ? -1 : 1;
  keyed.sort((a, b) => {
    if (!a.text || !b.text) return a.text ? -1 : b.text ? 1 : 0;
    if (a.number !== null && b.number !== null) return (a.number - b.number) * turn;
    return a.text.localeCompare(b.text, "en", { numeric: true }) * turn;
  });
  return keyed.map((k) => k.row);
}

export type ChartSpec = { type: "line" | "area" | "bar" | "pie"; labels: string[]; series: { name: string; values: (number | null)[] }[]; unit: string };

/** A chart's JSON as something to draw, or null. The hub checked it; this only keeps a bad one from breaking the app. */
export function readChart(content: string): ChartSpec | null {
  let found: Record<string, unknown>;
  try {
    found = JSON.parse(content);
  } catch {
    return null;
  }
  if (!found || !["line", "area", "bar", "pie"].includes(String(found.type)) || !Array.isArray(found.labels) || !found.labels.length) return null;
  const labels = found.labels.map((l) => String(l ?? ""));
  const series = (Array.isArray(found.series) ? found.series : [])
    .filter((s) => s && Array.isArray(s.values))
    .map((s) => ({ name: String(s.name ?? ""), values: labels.map((_, i) => (typeof s.values[i] === "number" && Number.isFinite(s.values[i]) ? s.values[i] : null)) }));
  if (!series.length) return null;
  return { type: found.type as ChartSpec["type"], labels, series, unit: String(found.unit ?? "") };
}

/** Round steps that hold every value, with zero in for bars and areas, which are read by their length. */
export function axis(values: number[], fromZero: boolean, steps = 5): { low: number; high: number; ticks: number[] } {
  let low = values.length ? Math.min(...bounds(values)) : 0;
  let high = values.length ? Math.max(...bounds(values)) : 1;
  if (fromZero || (low > 0 && low < high * 0.5)) low = Math.min(low, 0);
  if (fromZero || (high < 0 && high > low * 0.5)) high = Math.max(high, 0);
  if (low === high) {
    const room = Math.abs(low) * 0.1 || 1;
    low -= fromZero && low >= 0 ? 0 : room;
    high += room;
  }
  const rough = (high - low) / steps;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = power * ([1, 2, 2.5, 5, 10].find((s) => s * power >= rough * 0.999) ?? 10);
  const first = Math.floor(low / step + 1e-9);
  const last = Math.ceil(high / step - 1e-9);
  const ticks = Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * step).toPrecision(12)));
  return { low: ticks[0], high: ticks[ticks.length - 1], ticks };
}

function bounds(values: number[]): [number, number] {
  let low = Infinity;
  let high = -Infinity;
  for (const v of values) {
    if (v < low) low = v;
    if (v > high) high = v;
  }
  return [low, high];
}

const plain = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });
const small = new Intl.NumberFormat("en", { maximumSignificantDigits: 3 });
const short = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 2 });

export function amount(value: number, unit = ""): string {
  const text = value && Math.abs(value) < 0.1 ? small.format(value) : plain.format(value);
  return unit ? `${text}${/^[%°]/.test(unit) ? "" : " "}${unit}` : text;
}

export function tick(value: number): string {
  return Math.abs(value) >= 10_000 ? short.format(value) : value && Math.abs(value) < 0.1 ? small.format(value) : plain.format(value);
}

/** The runs of a line with no gap in them, as the places of their points. */
export function runs(values: (number | null)[]): number[][] {
  const out: number[][] = [];
  let run: number[] = [];
  values.forEach((v, i) => {
    if (v !== null) run.push(i);
    else if (run.length) {
      out.push(run);
      run = [];
    }
  });
  if (run.length) out.push(run);
  return out;
}

export type Slice = { label: string; value: number; share: number };
export const COLOURS = 8;

/** A pie's slices. Past eight the smallest share one, so every slice keeps a colour of its own. */
export function slices(labels: string[], values: (number | null)[], other: string): Slice[] {
  const all = labels.map((label, i) => ({ label, value: Math.max(0, values[i] ?? 0) })).filter((s) => s.value > 0);
  const total = all.reduce((sum, s) => sum + s.value, 0);
  let kept = all;
  if (all.length > COLOURS) {
    const big = new Set([...all].sort((a, b) => b.value - a.value).slice(0, COLOURS - 1));
    const rest = all.filter((s) => !big.has(s)).reduce((sum, s) => sum + s.value, 0);
    kept = [...all.filter((s) => big.has(s)), { label: other, value: rest }];
  }
  return kept.map((s) => ({ ...s, share: s.value / total }));
}
