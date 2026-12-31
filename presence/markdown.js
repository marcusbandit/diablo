.pragma library

const JOINER = "\u2060";
const LINK = "<[a-z][a-z0-9+.-]{1,31}:[^\\s<>`\\\\|!\\[]*>";
const LOCAL = "!\\[[^\\[\\]<`\\\\|\\n]*\\]\\((?:file:\\/\\/)?\\/(?!\\/)[^\\s()<>`\\\\|&]*\\)";
const OPENING = "\\\\<|!(?=\\[)|<(?=[a-z\\/!?])";

function words(text, kept) {
    return text.replace(new RegExp(`(${kept})|${OPENING}`, "gi"), (m, whole) => whole ? m : m + JOINER);
}

function line(text, kept) {
    const parts = text.split(/(`+)/);
    let out = "";
    let divided = false;
    for (let i = 0; i < parts.length; i++) {
        if (i % 2 === 0) {
            out += words(parts[i], kept);
            continue;
        }
        const end = parts.indexOf(parts[i], i + 2);
        if (end < 0 || parts[i - 1].endsWith("\\"))
            return null;
        const code = parts.slice(i, end + 1).join("");
        divided = divided || code.includes("|");
        out += code;
        i = end;
    }
    return divided ? words(text, kept) : out;
}

function aroundCode(text, kept) {
    if (/`{33}/.test(text))
        return null;
    const out = [];
    let fence = "";
    let indent = "";
    let table = false;
    for (const one of text.split("\n")) {
        if (fence !== "") {
            const run = one.trim();
            const closes = run.startsWith(fence) && run === fence[0].repeat(run.length);
            if (run !== "" && !one.startsWith(indent) || closes && !/^ {0,3}[`~]+ *$/.test(one))
                return null;
            out.push(one);
            fence = closes ? "" : fence;
            continue;
        }
        const opening = /^( {0,3})(?:(`{3,})[^`]*|(~{3,}).*)$/.exec(one);
        const shown = opening ? one : one.includes("~~~") ? null : line(one, kept);
        if (shown === null || opening && table)
            return null;
        out.push(shown);
        table = !opening && one !== "" && (table || one.includes("|"));
        fence = opening ? opening[2] ?? opening[3] : "";
        indent = opening ? opening[1] : "";
    }
    return out.join("\n");
}

function reply(text) {
    const clean = text.replace(/\r\n?/g, "\n").replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, "");
    const whole = (clean.startsWith("---") ? "\n" : "") + clean;
    const kept = whole.includes("]:") ? LINK : `${LINK}|${LOCAL}`;
    return aroundCode(whole, kept) ?? words(whole, kept);
}
