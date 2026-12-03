.pragma library

// Code as coloured pieces, for CodeBlock.qml. Shell is coloured the way a highlighting prompt does
// it: commands, quotes, variables, comments. The pieces joined are always the code itself.

const SHELLS = ["sh", "bash", "zsh", "shell"];
const RESERVED = ["if", "then", "else", "elif", "fi", "for", "while", "until", "do", "done", "case", "esac", "in", "function", "select", "{", "}", "!", "[["];
const BEFORE = ["sudo", "env", "nohup", "exec", "command", "time", "builtin", "doas"];
const KEYWORDS = new Set(("and as async await break case catch class const continue def default del do elif else enum except export extends false False "
    + "finally fn for from func function global if impl import in interface is lambda let local loop match mod mut new nil None none not null or package pass "
    + "pub raise return self static struct super switch then this throw trait true True try type undefined use var void while with yield "
    + "select insert update delete where join group order by limit into values create table SELECT INSERT UPDATE DELETE FROM WHERE JOIN GROUP ORDER BY LIMIT "
    + "INTO VALUES CREATE TABLE AND OR NOT NULL AS ON SET").split(" "));
const DASHES = ["sql", "lua", "haskell"];
const SLASHES = ["js", "javascript", "ts", "typescript", "jsx", "tsx", "json", "jsonc", "c", "cpp", "c++", "java", "kotlin", "swift", "go", "rust", "rs", "qml", "css", "scss", "php"];

function isShell(language) {
    return SHELLS.includes(String(language || "").toLowerCase());
}

function pieces(code, language) {
    const lang = String(language || "").toLowerCase();
    return isShell(lang) ? shell(code) : lang === "diff" || lang === "patch" ? diff(code)
        : lang === "" || lang === "text" || lang === "txt" ? [{ text: code, role: "" }] : general(code, lang);
}

function scan(code, rule, take) {
    const out = [];
    rule.lastIndex = 0;
    let m;
    while (rule.lastIndex < code.length && (m = rule.exec(code)))
        take(m, (text, role) => { if (text) out.push({ text: text, role: role }); });
    return out;
}

function shell(code) {
    const rule = /(\n)|([^\S\n]+)|(#[^\n]*)|('[^']*'?)|("(?:\\[\s\S]|[^"\\])*"?)|(\$\{[^}]*\}?|\$\(|\$[A-Za-z_]\w*|\$[^\s\w"'])|(&>>?|\d*(?:>>|>&|<<<|<<-?|[<>])&?\d?)|(&&|\|\||;;|[;&|()`])|((?:\\[\s\S]|[^\s'"$<>;&|()`\\])+)|([\s\S])/gy;
    let start = true, glued = false;
    return scan(code, rule, (m, put) => {
        const text = m[0];
        if (m[1] || m[2]) {
            if (m[1])
                start = true;
            glued = false;
            put(text, "");
            return;
        }
        if (m[3] && !glued) {
            put(text, "comment");
        } else if (m[4]) {
            put(text, "string");
            start = false;
        } else if (m[5]) {
            for (const part of text.split(/(\$\{[^}]*\}|\$[A-Za-z_]\w*)/))
                put(part, /^\$[{A-Za-z_]/.test(part) ? "variable" : "string");
            start = false;
        } else if (m[6]) {
            put(text, "variable");
            start = text === "$(";
        } else if (m[7]) {
            put(text, "");
        } else if (m[8]) {
            put(text, "");
            start = text !== ")";
        } else if (start && !glued && /^[A-Za-z_]\w*\+?=/.test(text)) {
            put(text, "");
            glued = true;
            return;
        } else if (start && !glued && RESERVED.includes(text)) {
            put(text, "keyword");
            start = !["for", "case", "in", "select", "function"].includes(text);
        } else if (start && !glued) {
            put(text, "command");
            start = BEFORE.includes(text);
        } else {
            put(text, "");
        }
        glued = !m[8] && text !== "$(";
    });
}

function diff(code) {
    return code.split(/(\n)/).filter(x => x !== "").map(line => ({ text: line,
        role: /^(\+\+\+|---|@@)/.test(line) ? "name" : line[0] === "+" ? "string" : line[0] === "-" ? "removed" : "" }));
}

function general(code, lang) {
    const comment = DASHES.includes(lang) ? "--[^\\n]*" : SLASHES.includes(lang) ? "\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?(?:\\*\\/|$)" : "#[^\\n]*";
    const rule = new RegExp(`(${comment})|("""[\\s\\S]*?(?:"""|$)|"(?:\\\\.|[^"\\\\\\n])*"?|'(?:\\\\.|[^'\\\\\\n])*'?|\`(?:\\\\[\\s\\S]|[^\`\\\\])*\`?)`
        + "|(\\b\\d[\\w.]*)|([A-Za-z_]\\w*)(?=(\\s*\\()?)|([\\s\\S])", "gy");
    return scan(code, rule, (m, put) => put(m[0], m[1] ? "comment" : m[2] ? "string" : m[3] ? "number"
        : m[4] ? (KEYWORDS.has(m[4]) ? "keyword" : m[5] ? "name" : "") : ""));
}

// A word joiner after each hyphen keeps a flag on one line.
function escape(text) {
    return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/-(?=\S)/g, "-&#8288;");
}

// The code as rich text, a paragraph a line, a wrapped line's rest set in by `indent`.
function html(code, language, colors, indent) {
    const lines = [""];
    for (const piece of pieces(code, language)) {
        piece.text.split("\n").forEach((part, i) => {
            if (i > 0)
                lines.push("");
            if (part !== "")
                lines[lines.length - 1] += colors[piece.role] ? `<span style="color:${colors[piece.role]}">${escape(part)}</span>` : escape(part);
        });
    }
    const style = `margin:0; margin-left:${indent}px; text-indent:-${indent}px; white-space:pre-wrap`;
    return lines.map(line => `<p style="${style}">${line || "&nbsp;"}</p>`).join("");
}
