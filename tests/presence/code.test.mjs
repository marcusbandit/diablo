// The highlighter in presence/code.js, run in node: `node --test tests/presence/code.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/code.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const code = new Function(`${source}; return { pieces, html };`)();
const roles = (text, lang) => code.pieces(text, lang).filter(p => p.role).map(p => [p.text, p.role]);

test("the pieces are the code, whatever it is", () => {
    const samples = ["git status\n\n  ls -la | wc -l > 'a b' 2>&1 &\n", "echo \"open $X ${Y:-z", "x=$(date +%s) y=`id`; $ \\", "a&&b||c;;(d){e}<<EOF\nhi\nEOF",
        "def f(a): # hi\n    return \"\"\"x\n'y'\"\"\" + 1.5e3", "/* open\nlet s = `a ${b}`", "+a\n-b\n@@ c", "é ü 漢字 #not", "'", "$", "<(x) >&2 &>log"];
    for (const text of samples)
        for (const lang of ["bash", "python", "js", "sql", "diff", "", "unheard-of"])
            assert.equal(code.pieces(text, lang).map(p => p.text).join(""), text, lang);
});

test("shell colours commands, quotes, variables and comments", () => {
    assert.deepEqual(roles("A=1 sudo git push 'x' \"a $B\" # hi\nif ls; then rm a#b; fi", "bash"), [
        ["sudo", "command"], ["git", "command"], ["'x'", "string"], ["\"a ", "string"], ["$B", "variable"], ["\"", "string"], ["# hi", "comment"],
        ["if", "keyword"], ["ls", "command"], ["then", "keyword"], ["rm", "command"], ["fi", "keyword"]]);
});

test("other languages colour keywords, strings, numbers, calls and their own comments", () => {
    assert.deepEqual(roles("return f('a', 2) # x", "python"), [["return", "keyword"], ["f", "name"], ["'a'", "string"], ["2", "number"], ["# x", "comment"]]);
    assert.deepEqual(roles("// x\nconst a", "js"), [["// x", "comment"], ["const", "keyword"]]);
});

test("the rich text holds the code as text, never as markup", () => {
    const html = code.html("echo \"<img src=x>\" &lt;", "bash", { string: "#111111" }, 10);
    assert.ok(!html.includes("<img"));
    assert.ok(html.includes("&lt;img src=x&gt;") && html.includes("&amp;lt;"));
    assert.equal((code.html("a\n\nb", "text", {}, 10).match(/<p /g) ?? []).length, 3);
});
