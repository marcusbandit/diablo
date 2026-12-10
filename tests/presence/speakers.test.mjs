// Diablo's and Milim's colours are one scheme: the app's tokens, the desktop orb's Style.qml and
// the watch's Theme.kt hold the same two values. `node --test tests/presence/speakers.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const read = (path) => readFileSync(new URL(`../../${path}`, import.meta.url), "utf8");

const tokens = read("app/src/tokens.ts").match(/export const speaker = \{([^}]*)\}/)[1];
const app = Object.fromEntries([...tokens.matchAll(/(\w+): "(#[0-9a-f]{6})"/gi)].map(([, k, v]) => [k, v.toLowerCase()]));

test("the app names a colour for each of them", () => {
    assert.deepEqual(Object.keys(app).sort(), ["diablo", "milim"]);
});

test("the desktop's cards use the app's colours", () => {
    const style = read("presence/Style.qml");
    for (const [who, hex] of Object.entries(app)) {
        const found = style.match(new RegExp(`property color ${who}: "(#[0-9a-f]{6})"`, "i"));
        assert.ok(found, `Style.qml has no ${who} colour`);
        assert.equal(found[1].toLowerCase(), hex, `${who} differs between Style.qml and tokens.ts`);
    }
});

test("the watch uses the app's colours", () => {
    const theme = read("watch/wear/src/main/java/com/marcusrosado/diablo/watch/Theme.kt");
    for (const [who, hex] of Object.entries(app)) {
        const found = theme.match(new RegExp(`val ${who} = Color\\(0xFF([0-9a-f]{6})\\)`, "i"));
        assert.ok(found, `Theme.kt has no ${who} colour`);
        assert.equal(`#${found[1].toLowerCase()}`, hex, `${who} differs between Theme.kt and tokens.ts`);
    }
});
