// The phone draws the desktop orb (OrbLook.kt): its state colours, persona colours, sizes and bob
// must stay the values presence/Style.qml and presence/Orb.qml use.
// `node --test tests/presence/orblook.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const read = (path) => readFileSync(new URL(`../../${path}`, import.meta.url), "utf8");

const look = read("app/modules/diablo-assist/android/src/face/java/com/marcusrosado/diablo/face/OrbLook.kt");
const style = read("presence/Style.qml");
const orb = read("presence/Orb.qml");

const phone = (name) => {
    const found = look.match(new RegExp(`const val ${name} = 0xFF([0-9a-f]{6})\\.toInt\\(\\)`, "i"));
    assert.ok(found, `OrbLook.kt has no ${name}`);
    return `#${found[1].toLowerCase()}`;
};
const number = (name) => {
    const found = look.match(new RegExp(`const val ${name} = ([0-9.]+)f`));
    assert.ok(found, `OrbLook.kt has no ${name}`);
    return Number(found[1]);
};
const ramp = [...style.match(/property var ramp: \[([^\]]*)\]/)[1].matchAll(/"(#[0-9a-f]{6})"/gi)].map(([, hex]) => hex.toLowerCase());
const desk = (name) => {
    const plain = style.match(new RegExp(`property color ${name}: "(#[0-9a-f]{6})"`, "i"));
    if (plain) return plain[1].toLowerCase();
    const fromRamp = style.match(new RegExp(`property color ${name}: ramp\\[(\\d+)\\]`));
    assert.ok(fromRamp, `Style.qml has no ${name} colour`);
    return ramp[Number(fromRamp[1])];
};

test("each state has the desktop's colour", () => {
    for (const [kt, qml] of [["ASLEEP", "asleep"], ["LISTENING", "listening"], ["THINKING", "thinking"], ["SPEAKING", "speaking"], ["ALARM", "alarm"]])
        assert.equal(phone(kt), desk(qml), `${kt} differs from Style.qml's ${qml}`);
});

test("the horns take the desktop's persona colours", () => {
    assert.equal(phone("DIABLO"), desk("diablo"));
    assert.equal(phone("MILIM"), desk("milim"));
});

test("the disc, the face, the ring and the gap are the desktop's sizes", () => {
    assert.match(orb, /property bool lit: orb\.awake \|\| orb\.hovered/);
    assert.match(orb, new RegExp(`width: orb\\.lit \\? ${number("DISC_AWAKE")} : ${number("DISC_ASLEEP")}`));
    assert.match(orb, new RegExp(`width: parent\\.width \\* ${number("FACE_SCALE")}\\b`));
    assert.match(orb, new RegExp(`border\\.width: ${number("RING")}\\b`));
    assert.match(orb, new RegExp(`\\* ${number("GAP")}\\b`));
    assert.match(orb, new RegExp(`centerRadius: ${number("GLOW")}\\b`));
});

test("both bob the same height once a period", () => {
    assert.match(orb, new RegExp(`orb\\.bobAt \\* ${number("BOB")} /`));
    assert.match(orb, new RegExp(`property real bobPeriod: ${number("BOB_PERIOD_S")}\\b`));
    assert.match(orb, /bobAt: Math\.sin\(/);
});

test("a drawn head and the glow around it are the desktop's", () => {
    const head = read("presence/Head.qml");
    assert.match(orb, new RegExp(`real reach: orb\\.drawn !== null \\? orb\\.head\\.moments\\.head\\.reach : ${number("DISC_AWAKE")}\\b`));
    assert.match(head, new RegExp(`asleep\\) \\? "${phone("HEAD_REST")}"`));
    assert.match(head, new RegExp(`Qt\\.lighter\\(head\\.state, ${number("RIM_LIGHT")}\\)`));
    assert.match(head, new RegExp(`hsvSaturation \\* ${number("HAZE_SATURATION")}\\), head\\.state\\.hsvValue \\* ${number("HAZE_VALUE")}\\b`));
    assert.match(head, new RegExp(`strength: ${number("HAZE_STRENGTH")}\\b`));
    assert.match(head, new RegExp(`to: ${number("HAZE_LOW")};`));
});
