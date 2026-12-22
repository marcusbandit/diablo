"""The hub's own phone (hub/parts/calls/sip): SIP, its sound and the lock on it, against a phone company in this process (tests/fakesip.py)."""

import asyncio
import contextlib
import hashlib
import json
import logging
import math
import re
import ssl
import struct
import time

import numpy as np
import pytest

import fakesip
from fakesip import CALLER, NUMBER, PASSWORD, USER, Provider
from hub.parts.calls.sip import call as calls
from hub.parts.calls.sip import calling, sdp, sound, srtp, wire
from hub.parts.calls.sip.calling import Account, Problem, Times
from hub.parts.dialogue.line import FRAME, RATE, SILENCE

QUICK = Times(t1=0.03, t2=0.12, t4=0.1, connect=2, ring=2, silent=20, again=1, bye=1, ping=0.1, pong=0.2, glare=(0.02, 0.05))
WAYS = ("tls", "tcp", "udp")


@pytest.fixture(scope="module")
def cert(tmp_path_factory):
    return fakesip.certificate(tmp_path_factory.mktemp("sip"))


@pytest.fixture(autouse=True)
def believed(cert, monkeypatch):
    monkeypatch.setattr(wire, "trust", lambda: ssl.create_default_context(cafile=cert[0]))


def provider(cert, way="tls", locked=True, **more):
    made = Provider(way, locked, cert)
    for name, value in more.items():
        assert hasattr(made, name), name
        setattr(made, name, value)
    return made


def account(company, **more):
    known = {"host": "127.0.0.1", "user": USER, "password": PASSWORD, "caller": CALLER, "port": company.port, "transport": company.transport, "srtp": company.srtp}
    return Account(**{**known, **more})


def run(work, seconds=8):
    async def whole():
        async with asyncio.timeout(seconds):
            await work
            for _ in range(200):
                if not wire._going:
                    return
                await asyncio.sleep(0.01)
            raise AssertionError(f"still going: {wire._going}")

    asyncio.run(whole())


async def until(true, seconds=3):
    async with asyncio.timeout(seconds):
        while not true():
            await asyncio.sleep(0.005)


def tone(seconds, hertz=440, size=9000):
    return struct.pack(f"<{int(seconds * RATE)}h", *(int(size * math.sin(2 * math.pi * hertz * at / RATE)) for at in range(int(seconds * RATE))))


def heard_tone(pcm):
    """(seconds of it that are not silent, its strongest frequency, how much of its power is there)."""
    samples = np.frombuffer(bytes(pcm), "<i2").astype(float)
    loud = np.flatnonzero(np.abs(samples) > 500)
    if not len(loud):
        return 0, 0, 0
    part = samples[loud[0]:loud[-1] + 1]
    power = np.abs(np.fft.rfft(part * np.hanning(len(part)))) ** 2
    top = int(power.argmax())
    return len(part) / RATE, top * RATE / len(part), power[max(0, top - 4):top + 5].sum() / power.sum()


async def listen(line, into):
    async for frame in line.heard():
        assert len(frame) == FRAME
        into.extend(frame)


class Told:
    def __init__(self):
        self.states, self.kept = [], []


async def dial(company, most_s=30, told=None, times=QUICK, number=NUMBER, **more):
    told = told or Told()
    return await calling.dial(account(company, **more), number, most_s, told.states.append, told.kept.append, times)


def test_every_sample_and_code_is_what_g711_says():
    """The sums are of what the codecs of ITU G.711 as audioop had them give for all 65536 samples and all 256 codes."""
    samples, codes = struct.pack("<65536H", *range(65536)), bytes(range(256))
    sums = [hashlib.sha256(each).hexdigest()[:16] for each in (sound.encode(sound.A_LAW, samples), sound.encode(sound.U_LAW, samples),
                                                               sound.decode(sound.A_LAW, codes), sound.decode(sound.U_LAW, codes))]
    assert sums == ["f77c76aa923ee256", "617fa4850d68d390", "e04788d110e58ff8", "3dab54339e520bb2"]
    for law in (sound.A_LAW, sound.U_LAW):
        assert sound.encode(law, SILENCE) == sound.QUIET[law] * sound.STEP


def test_rtp_with_everything_optional_in_it_is_read():
    made = sound.Packet(8, 65535, 2**32 - 1, 7, b"abc", True)
    assert sound.read(made.write()) == made
    full = struct.pack("!BBHII", 0xB1, 8, 5, 6, 7) + bytes(4) + struct.pack("!HH", 0xBEDE, 1) + bytes(4) + b"abc" + b"\0\0\3"
    assert sound.read(full).data == b"abc"
    for broken in (b"", b"\x80\x08", b"\x40" * 40, full[:18], struct.pack("!BBHII", 0xA0, 8, 5, 6, 7) + b"\xff"):
        assert sound.read(broken) is None


def frames(count, first=0):
    return [struct.pack("<160h", *([at % 30000 + 1] * 160)) for at in range(first, first + count)]


def played(arrivals, ticks):
    """What comes out of the buffer when the packets [(when in ticks, packet, pcm)] go in."""
    evening, out, arrivals = sound.Evening(), [], sorted(arrivals, key=lambda each: each[0])
    for tick in range(ticks):
        while arrivals and arrivals[0][0] <= tick:
            evening.put(*arrivals.pop(0)[1:])
        out.append(struct.unpack_from("<h", evening.take())[0])
    return evening, out


def packets(pcms, number=65530, stamp=2**32 - 480):
    return [(sound.Packet(8, (number + at) % 65536, (stamp + 160 * at) % 2**32, 1, b""), pcm) for at, pcm in enumerate(pcms)]


def test_sound_comes_out_even_40_ms_later_over_both_wraps():
    _, out = played([(at, *each) for at, each in enumerate(packets(frames(50)))], 55)
    assert out == [0, 0, *range(1, 51), 0, 0, 0]


def test_what_is_lost_is_silence_what_is_mixed_up_is_sorted_and_what_is_late_is_dropped():
    sent = [(at, *each) for at, each in enumerate(packets(frames(40)))]
    sent[10] = (11.5, *sent[10][1:])
    del sent[20]
    sent[29] = (36, *sent[29][1:])
    evening, out = played(sent, 45)
    assert evening.late == 1
    assert [each for each in out if each] == [each for each in range(1, 41) if each not in (21, 31)]
    assert out[2:22] == list(range(1, 21)) and out[22] == 0


def test_the_buffer_waits_longer_when_the_net_is_uneven_and_less_when_it_is_calm():
    uneven = [(at + (2.5 if at % 7 == 3 else 0), *each) for at, each in enumerate(packets(frames(200)))]
    evening, out = played(uneven, 204)
    assert evening.wait == evening.MOST and evening.late == 1
    calm = [(at + (2.5 if at == 3 else 0), *each) for at, each in enumerate(packets(frames(900)))]
    evening, out = played(calm, 900)
    assert evening.wait == evening.LEAST and out[-1] == 898


def test_a_pause_of_the_net_does_not_leave_everything_late():
    """Their clock runs on over a pause of ours, and everything behind it would wait half a second too long."""
    sent = [(at if at < 50 else at - 25, *each) for at, each in enumerate(packets(frames(400)))]
    _, out = played(sent, 375)
    assert 375 + 25 - out[-1] <= 4
    late = [(at if at < 50 else at + 25, *each) for at, each in enumerate(packets(frames(300)))]
    _, out = played(late, 325)
    assert 300 - out[-1] <= 4


@pytest.mark.parametrize("theirs", [1.002, 0.998])
def test_a_clock_of_theirs_that_runs_off_is_followed(theirs):
    """0.2 percent is forty times what a real one is off, so a minute stands for most of an hour."""
    evening, out = played([(at / theirs, *each) for at, each in enumerate(packets(frames(3000)))], int(3000 / theirs))
    assert 3000 - out[-1] <= 5
    assert out.count(0) < 30


def test_a_new_voice_starts_at_once():
    first, second = packets(frames(10)), packets(frames(10, 100), 5, 999)
    second = [(sound.Packet(8, each.number, each.stamp, 2, b""), pcm) for each, pcm in second]
    _, out = played([(at, *each) for at, each in enumerate(first + second)], 24)
    assert out[12:22] == list(range(101, 111))


def test_a_key_is_held_and_let_go_three_times():
    steps = list(sound.presses("#"))
    sent = [(*struct.unpack("!BBH", step[0]), step[1]) for step in steps if step]
    assert sent == [(11, 10, 160 * at, at == 1) for at in range(1, 6)] + [(11, 0x8A, 960, False)] * 3
    assert steps[-1] is None


def test_ten_seconds_of_uneven_time_drift_nothing():
    pace, now, sent, gone = sound.Pace(100.0, 0.02), 100.0, 0, 0
    for step in range(100000):
        now = max(now, pace.next()) + (0.0031 if step % 3 else 0.0007)
        if now >= 110:
            break
        frames_due, skipped = pace.due(now)
        assert frames_due - skipped <= 3
        sent, gone = sent + frames_due, gone + skipped
    assert abs(sent * 0.02 - 10) <= 0.04 and gone == 0
    pace = sound.Pace(0, 0.02)
    pace.due(0)
    assert pace.due(0.5) == (25, 22) and pace.due(0.5) == (0, 0) and pace.next() == pytest.approx(0.52)


KEY, SALT = bytes.fromhex("E1F97A0D3E018BE0D64FA32C06DE4139"), bytes.fromhex("0EC675AD498AFEEBB6960B3AABE6")
FULL, SHORT = srtp.SUITES


def test_the_keystream_of_rfc_3711_b2():
    stream = srtp.Stream(bytes.fromhex("2B7E151628AED2A6ABF7158809CF4F3C"))
    out = stream(int("F0F1F2F3F4F5F6F7F8F9FAFBFCFD0000", 16), bytes(1044512)).hex().upper()
    assert out[:96] == "E03EAD0935C95E80E166B16DD92B4EB4D23513162B02D0F72A43A2FE4A5F97AB41E95B3BB0A2E8DD477901E4FCA894C0"
    assert out[-96:] == "EC8CDF7398607CB0F2D21675EA9EA1E4362B7C3C6773516318A077D7FC5073AE6A2CC3787889374FBEB4C81B17BA6C44"


def test_the_keys_of_rfc_3711_b3():
    assert srtp.derive(KEY, SALT, 0, 16).hex().upper() == "C61E7A93744F39EE10734AFE3FF7A087"
    assert srtp.derive(KEY, SALT, 2, 14).hex().upper() == "30CBBC08863D8C85D49DB34A9AE1"
    assert srtp.derive(KEY, SALT, 1, 94).hex().upper() == ("CEBE321F6FF7716B6FD4AB49AF256A156D38BAA48F0A0ACF3C34E2359E6CDBCEE049646C43D9327AD175578EF7227098"
                                                          "6371C10C9A369AC2F94A8C5FBCDDDC256D6E919A48B610EF17C2041E474035766B68642C59BBFC2F34DB60DBDFB2")


def test_a_whole_packet_is_what_libsrtp_makes_of_it():
    """The packet libsrtp checks itself with."""
    clear, locked = "800f1234decafbadcafebabe" + "ab" * 16, "800f1234decafbadcafebabe4e55dc4ce79978d88ca4d215949d2402b78d6acc99ea179b8dbb"
    assert srtp.Lock(KEY + SALT, FULL)(bytes.fromhex(clear)).hex() == locked
    assert srtp.Unlock(KEY + SALT, FULL)(bytes.fromhex(locked)).hex() == clear


@pytest.mark.parametrize("suite,mki", [(FULL, 0), (SHORT, 0), (FULL, 4)])
def test_the_lock_holds_over_two_rounds_with_loss_and_disorder(suite, mki):
    lock, unlock = srtp.Lock(KEY + SALT, suite), srtp.Unlock(KEY + SALT, suite, mki)
    made = [sound.Packet(8, (65000 + at) % 65536, at, 9, b"sound").write() for at in range(80000)]
    sent = [(raw, lock(raw)) for at, raw in enumerate(made)]
    assert lock.rounds == 2 and len(sent[0][1]) == len(sent[0][0]) + srtp.SUITES[suite]
    if mki:
        sent = [(raw, locked[:-10] + b"\0\0\0\1" + locked[-10:]) for raw, locked in sent]
    chosen = [at for at in range(80000) if at % 50 != 7 and (at < 2000 or at > 78000 or at % 1000 == 0)]
    chosen[530], chosen[540] = chosen[540], chosen[530]
    assert all(unlock(sent[at][1]) == sent[at][0] for at in chosen)
    assert unlock(sent[chosen[-1]][1]) is None and unlock(sent[chosen[-5]][1]) is None
    assert unlock(sent[79957][1]) == sent[79957][0] and unlock(sent[79957][1]) is None
    assert unlock(sent[79000][1]) is None


def test_a_changed_packet_and_a_wrong_key_are_nothing():
    locked = srtp.Lock(KEY + SALT, FULL)(sound.Packet(8, 1, 2, 3, b"sound").write())
    unlock = srtp.Unlock(KEY + SALT, FULL)
    for at in range(1, len(locked)):
        assert unlock(locked[:at] + bytes([locked[at] ^ 1]) + locked[at + 1:]) is None
    assert unlock.sources == {}
    assert unlock(b"") is None and unlock(locked[:15]) is None
    assert srtp.Unlock(SALT + KEY, FULL)(locked) is None
    assert unlock(locked) is not None


def test_a_stream_is_cut_into_messages_wherever_it_breaks():
    one = ("SIP/2.0 200 OK\r\nv: SIP/2.0/TLS a;branch=z9hG4bK1, SIP/2.0/TLS b\r\nf: \"A, B\" <sip:a@b;x=1>;tag=q\r\nSubject: long\r\n  and\r\n\tfolded\r\n"
           "CSeq: 7 INVITE\r\nl: 4\r\n\r\nbody").encode()
    raw = b"\r\n" + one + b"\r\n\r\n" + one.replace(b"l: 4", b"Content-Length:0")[:-4]
    for size in (1, 2, 7, 50, len(raw)):
        reader, found = wire.Reader(), []
        for at in range(0, len(raw), size):
            found += reader.feed(raw[at:at + size])
        assert [each.body for each in found] == [b"body", b""] and reader.alone == 3
        first = found[0]
        assert (first.status, first.number, first.about, first.branch, first.tag("from")) == (200, 7, "INVITE", "z9hG4bK1", "q")
        assert first.get("subject") == "long and folded" and len(first.pieces("via")) == 2 and len(first.pieces("from")) == 1
    for broken in (b"GET / HTTP/1.1\r\n\r\n", b"x" * 70000, b"SIP/2.0 200 OK\r\nl: -1\r\n\r\n", b"SIP/2.0 200 OK\r\nl: 99999999\r\n\r\n"):
        with pytest.raises(ValueError):
            wire.Reader().feed(broken)
    assert wire.packet(b"\r\n\r\n") is None and wire.packet(one + b"more").body == b"body"


@pytest.mark.parametrize("algorithm,right", [("MD5", "8ca523f5e9506fed4657c9700eebdbec"), ("SHA-256", "753927fa0e85d155564e2e272a28d1802ca10daf4496794697cf8db5856cb6c1")])
def test_the_digest_of_rfc_7616(algorithm, right):
    signer = wire.Signer(Account("example.org", "Mufasa", "Circle of Life", ""))
    asked = wire.Message("SIP/2.0 401 Unauthorized", [("WWW-Authenticate", 'Digest realm="x", nonce="n", algorithm=AKA'), ("WWW-Authenticate", (
        f'Digest realm="http-auth@example.org", qop="auth, auth-int", algorithm={algorithm}, nonce="7ypf/xlj9XXwfDPEoM4URrv/xwf94BcCAzFZH4GiTo0v", '
        'opaque="FQhe/qaU925kfnzjCev0ciny7QMkPqMAFRtzCUYo5tdS"'))])
    tried = set()
    signer.take(asked, tried)
    (name, said), = signer.headers("GET", "/dir/index.html", "f2/wE4q74E6zIJEtWaHKaf5wv/H5QzzpXusqGemxURZJ")
    assert name == "Authorization" and f'response="{right}"' in said and "nc=00000001" in said and "opaque=" in said
    assert "nc=00000002" in signer.headers("GET", "/")[0][1]
    with pytest.raises(Problem) as problem:
        signer.take(asked, tried)
    assert problem.value.code == "password"


def test_a_strict_way_turns_the_address_around():
    line = wire.Wire(Account("example.com", USER, PASSWORD, CALLER))
    dialog = calls.Dialog("<sip:a@b>;tag=1", "<sip:c@d>;tag=2", "sip:c@far", route=("<sip:one>", "<sip:two;lr>"))
    asked = dialog.make(line, "BYE")
    assert asked.uri == "sip:one" and asked.every("route") == ["<sip:two;lr>", "<sip:c@far>"]
    dialog.route = ("<sip:two;lr>",)
    assert dialog.make(line, "BYE").uri == "sip:c@far"


@pytest.mark.parametrize("status,reason,lines,code", [
    (486, "Busy Here", [], "busy"), (600, "Busy Everywhere", [], "busy"), (480, "Temporarily Unavailable", [], "no_answer"), (603, "Decline", [], "refused"),
    (404, "Not Found", [], "unknown_number"), (402, "Payment Required", [], "money"), (403, "Insufficient balance", [], "money"), (404, "Account blocked D19", [], "money"),
    (486, "Channel billing limit exceeded D56", [], "refused"), (403, "Caller Origination Number is Invalid D35", [], "refused"), (503, "Service Unavailable", [], "failed"),
    (503, "Service Unavailable", [("Reason", 'Q.850;cause=1;text="Unallocated"')], "unknown_number"), (480, "x", [("Reason", "Q.850 ;cause=17")], "busy"),
    (488, "Not Acceptable", [], "failed"),
])
def test_what_a_no_means(status, reason, lines, code):
    assert calls.why(wire.Message(f"SIP/2.0 {status} {reason}", lines)) == code


def test_an_account_shows_nothing_and_takes_no_tricks():
    shown = repr(Account("example.com", USER, PASSWORD, CALLER))
    assert "example.com" in shown and not any(each in shown for each in (USER, PASSWORD, CALLER))
    for wrong in ({"host": "a b"}, {"user": "a\r\nb"}, {"caller": "1>\r\n"}, {"transport": "ws"}, {"port": 0}, {"domain": "x;y"}, {"user": ""}):
        with pytest.raises(ValueError):
            Account(**{"host": "example.com", "user": USER, "password": PASSWORD, "caller": CALLER, **wrong})


LOCKED_SDP = "v=0\r\nc=IN IP4 192.0.2.7\r\nm=audio 4000 RTP/SAVP 8\r\na=crypto:1 AES_CM_128_HMAC_SHA1_80 inline:{key}{more}\r\n"
A_KEY = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwd"


@pytest.mark.parametrize("more,fits", [("", True), ("|2^20|1:4", True), ("|1048576", True), (" WSH=128", True), (" -MINE=1", True),
                                       (" UNENCRYPTED_SRTP", False), (" KDR=1", False), ("|2^20|1:200", False)])
def test_which_keys_of_theirs_are_taken(more, fits):
    body = LOCKED_SDP.format(key=A_KEY, more=more).encode()
    if fits:
        assert sdp.read(body, True, {1: FULL}).crypto.secret == bytes(range(30))
        with pytest.raises(sdp.Unfit):
            sdp.read(body, True, {1: SHORT, 2: FULL})
    else:
        with pytest.raises(sdp.Unfit):
            sdp.read(body, True, {1: FULL})
    with pytest.raises(sdp.Unfit):
        sdp.read(body, False)
    assert A_KEY not in repr(sdp.Crypto(1, FULL, bytes(range(30))))


def test_an_offer_with_video_keeps_its_lines_in_the_answer():
    ours = sdp.Ours(4000, False)
    ours.offer("192.0.2.1")
    video, audio = b"m=video 5000 RTP/AVP 96\n", b"m=audio 5002 RTP/AVP 18 96 0\na=rtpmap:96 telephone-event/8000\na=sendonly\n"
    theirs = sdp.read(b"v=0\nc=IN IP4 192.0.2.7\n" + video + audio, False)
    assert (theirs.law, theirs.keys, theirs.at, theirs.hears, theirs.sends) == (sound.U_LAW, 96, 1, False, True)
    said = ours.answer("192.0.2.1", theirs).decode()
    assert [line for line in said.splitlines() if line[:2] == "m="] == ["m=video 0 RTP/AVP 96", "m=audio 4000 RTP/AVP 0 96"]
    assert "a=recvonly" in said and re.search(r"o=- \d+ 2 ", said)
    assert ours.again("192.0.2.1").decode() == said and re.search(r"o=- \d+ 3 .*192.0.2.9", ours.again("192.0.2.9").decode())


@pytest.mark.parametrize("way,locked,law,algorithm", [
    ("tls", True, sound.A_LAW, "MD5"), ("tcp", False, sound.U_LAW, "SHA-256"), ("udp", True, sound.U_LAW, "SHA-256"), ("udp", False, sound.A_LAW, "MD5")])
def test_a_tone_goes_both_ways(cert, way, locked, law, algorithm):
    async def go():
        ways = "<sip:127.0.0.1;lr>", "<sip:other.example.com;lr>"
        async with provider(cert, way, locked, law=law, algorithm=algorithm, plays=tone(1, 1000), public=("198.51.100.7", 40000), record_route=ways) as company:
            told, heard = Told(), bytearray()
            line = await dial(company, told=told)
            called, = company.calls
            hearing = asyncio.create_task(listen(line, heard))
            line.play(tone(1, 440))
            assert 0.9 < line.left() <= 1
            assert told.states == ["trying", "ringing", "answered"] and line.ended == ""
            await until(lambda: line.left() == 0)
            await asyncio.sleep(0.15)
            await line.hang_up()
            await hearing
            for pcm, hertz in ((called.strip, 440), (heard, 1000)):
                seconds, found, clean = heard_tone(pcm)
                assert abs(seconds - 1) < 0.1 and abs(found - hertz) < 3 and clean > 0.9
            assert line.ended == "he" and called.ended_by == "caller" and company.wrong == []
            assert told.kept[-1] is None and json.dumps(told.kept[0])
            first, second = company.named("INVITE")
            assert "198.51.100.7:40000" in second.get("contact") and b"c=IN IP4 198.51.100.7" in second.body and "+sip.instance" in second.get("contact")
            assert first.get("session-expires") == "90;refresher=uac" and first.get("min-se") == "90"
            assert company.wrong == []

    run(go())


def test_the_short_seal_when_they_ask_for_it(cert):
    async def go():
        async with provider(cert, lock="32", plays=tone(0.3, 1000)) as company:
            line, heard = await dial(company), bytearray()
            line.play(tone(0.3))
            hearing = asyncio.create_task(listen(line, heard))
            await asyncio.sleep(0.5)
            await line.hang_up()
            await hearing
            assert heard_tone(heard)[1] == pytest.approx(1000, abs=5) and heard_tone(company.calls[0].strip)[1] == pytest.approx(440, abs=5)
            assert company.wrong == []

    run(go())


def test_sound_without_a_lock_is_refused(cert):
    async def go():
        async with provider(cert, lock="") as company:
            told = Told()
            with pytest.raises(Problem) as problem:
                await dial(company, told=told)
            assert problem.value.code == "refused"
            await until(lambda: company.calls[0].over)
            assert company.calls[0].arrived == [] and "answered" not in told.states
            await until(lambda: told.kept[-1] is None)

    run(go())


@pytest.mark.parametrize("no,lines,code", [
    ((486, "Busy Here"), "", "busy"), ((402, "Payment Required"), "", "money"), ((404, "Not Found"), "", "unknown_number"),
    ((503, "Service Unavailable"), "", "failed"), ((603, "Decline"), "", "refused"), ((500, "Oops"), 'Reason: Q.850;cause=17;text="busy"\r\n', "busy")])
@pytest.mark.parametrize("way", ["tls", "udp"])
def test_a_no_is_told_in_one_word(cert, no, lines, code, way):
    async def go():
        async with provider(cert, way, no=no, no_lines=lines) as company:
            with pytest.raises(Problem) as problem:
                await dial(company)
            assert (problem.value.code, problem.value.status) == (code, no[0])
            await until(lambda: len(company.named("ACK")) == 2)
            assert [each.branch for each in company.named("ACK")] == [each.branch for each in company.named("INVITE")] and company.wrong == []

    run(go())


@pytest.mark.parametrize("challenge", [401, 407])
def test_a_wrong_password(cert, challenge):
    async def go():
        async with provider(cert, password="another", challenge=challenge) as company:
            for work in (dial(company), calling.check(account(company), QUICK)):
                with pytest.raises(Problem) as problem:
                    await work
                assert problem.value.code == "password"
            assert len(company.named("INVITE")) == 2 and len(company.named("REGISTER")) == 2 and company.wrong == []

    run(go())


def test_a_question_that_only_got_old_is_answered_again(cert):
    async def go():
        async with provider(cert, stale_once=True) as company:
            line = await dial(company)
            await line.hang_up()
            assert len(company.named("INVITE")) == 3 and company.wrong == []

    run(go())


@pytest.mark.parametrize("way", WAYS)
def test_an_account_is_checked_without_a_call(cert, way):
    async def go():
        async with provider(cert, way, registers=423) as company:
            await calling.check(account(company), QUICK)
            asked = company.named("REGISTER")
            assert [each.get("expires") for each in asked] == ["60", "60", "120", "0"] and all(each.uri == "sip:127.0.0.1" for each in asked)
            assert company.named("INVITE") == [] and company.wrong == []
            numbers = [each.number for each in asked]
            assert numbers == sorted(set(numbers))

    run(go())


def test_where_nobody_can_sign_in_a_question_has_to_do(cert):
    async def go():
        async with provider(cert, registers=405, options=404) as company:
            await calling.check(account(company), QUICK)
            company.registers, company.options = 403, 403
            with pytest.raises(Problem) as problem:
                await calling.check(account(company), QUICK)
            assert problem.value.code == "password"

    run(go())


def test_a_host_that_is_not_there_or_is_somebody_else(cert, tmp_path):
    async def go():
        async with provider(cert) as company:
            gone = account(company, port=9)
            for work in (dial(company, port=9), calling.check(gone, QUICK)):
                with pytest.raises(Problem) as problem:
                    await work
                assert problem.value.code == "away"
        async with provider(fakesip.certificate(tmp_path)) as company:
            with pytest.raises(Problem) as problem:
                await dial(company)
            assert problem.value.code == "failed" and company.got == []
        async with provider(cert, "udp", deaf={"INVITE"}) as company:
            with pytest.raises(Problem) as problem:
                await dial(company, times=Times(t1=0.01, t2=0.05))
            assert problem.value.code == "away"

    run(go())


def test_only_a_whole_number_is_called(cert):
    async def go():
        async with provider(cert) as company:
            for number in ("12345678", "+45 12345678", "+4512345678\r\nX: y", "+0123456789", "sip:a@b", "+45\u0661\u0662345678", "+45\uff11\uff12345678"):
                with pytest.raises(Problem) as problem:
                    await dial(company, number=number)
                assert problem.value.code == "unknown_number"
            assert company.got == []

    run(go())


@pytest.mark.parametrize("way", ["tls", "udp"])
def test_nobody_picks_up(cert, way):
    async def go():
        async with provider(cert, way, answers_s=None) as company:
            told = Told()
            with pytest.raises(Problem) as problem:
                await dial(company, told=told, times=Times(t1=0.03, t2=0.1, ring=0.3))
            assert problem.value.code == "no_answer" and told.states == ["trying", "ringing"] and told.kept == []
            await until(lambda: company.calls[0].cancelled and len(company.named("ACK")) == 2)
            assert company.wrong == []

    run(go())


@pytest.mark.parametrize("crosses", [False, True])
def test_a_call_that_is_called_off(cert, crosses):
    async def go():
        async with provider(cert, answers_s=None, crosses=crosses) as company:
            told = Told()
            dialing = asyncio.create_task(dial(company, told=told))
            await until(lambda: "ringing" in told.states)
            dialing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await dialing
            called, = company.calls
            assert len(company.named("CANCEL")) == 1
            await until(lambda: called.acked)
            assert called.ended_by == ("caller" if crosses else "") and company.wrong == []
            assert told.kept == [] or told.kept[-1] is None

    run(go())


def test_a_call_that_is_called_off_the_moment_it_is_answered(cert):
    async def go():
        async with provider(cert) as company:
            dialing = asyncio.create_task(dial(company))
            real = wire.Invite.got

            def got(self, message):
                real(self, message)
                if message.status == 200:
                    dialing.cancel()

            wire.Invite.got = got
            try:
                with pytest.raises(asyncio.CancelledError):
                    await dialing
            finally:
                wire.Invite.got = real
            assert company.calls[0].ended_by == "caller" and company.calls[0].acked and company.wrong == []

    run(go())


@pytest.mark.parametrize("way", ["tls", "udp"])
def test_they_hang_up(cert, way):
    async def go():
        async with provider(cert, way, plays=tone(1)) as company:
            told, heard = Told(), bytearray()
            line = await dial(company, told=told)
            hearing = asyncio.create_task(listen(line, heard))
            await asyncio.sleep(0.2)
            assert (await company.calls[0].hang_up()).status == 200
            await hearing
            assert line.ended == "they" and told.kept[-1] is None and heard_tone(heard)[0] > 0.05
            line.play(tone(1))
            assert line.left() == 0 and not await line.press("1")
            await line.hang_up()
            await line.hang_up()
            assert line.ended == "they" and company.named("BYE") == [] and company.wrong == []

    run(go())


def test_the_call_ends_at_its_limit(cert):
    async def go():
        async with provider(cert) as company:
            line, began = await dial(company, most_s=0.3), time.monotonic()
            await listen(line, bytearray())
            assert line.ended == "limit" and 0.25 < time.monotonic() - began < 1.5
            await line.hang_up()
            assert company.calls[0].ended_by == "caller"

    run(go())


def test_a_line_that_falls_silent_is_lost(cert):
    async def go():
        async with provider(cert) as company:
            line = await dial(company, times=Times(silent=0.3, t1=0.03))
            await asyncio.sleep(0.5)
            assert line.ended == ""
            company.speaks = False
            await listen(line, bytearray())
            assert line.ended == "lost"
            await line.hang_up()
            assert company.calls[0].ended_by == "caller"

    run(go())


def test_silence_goes_out_all_the_time_and_hush_forgets(cert):
    async def go():
        async with provider(cert) as company:
            line = await dial(company)
            await asyncio.sleep(0.3)
            called = company.calls[0]
            assert len(called.arrived) >= 13 and not any(called.strip[:320].strip(b"\x08\0\xf8\xff"))
            line.play(tone(2))
            await asyncio.sleep(0.1)
            assert 1.8 < line.hush() < 1.96 and line.left() == 0
            await asyncio.sleep(0.1)
            assert heard_tone(called.strip)[0] < 0.2
            numbers = [each.number for _, each in called.arrived]
            stamps = [each.stamp for _, each in called.arrived]
            steps = [(after - before) % 2**32 for before, after in zip(stamps, stamps[1:])]
            assert numbers == [(numbers[0] + at) % 65536 for at in range(len(numbers))] and all(step and step % 160 == 0 for step in steps)
            await line.hang_up()

    run(go())


def test_keys_are_pressed_and_what_was_said_goes_on_behind_them(cert):
    async def go():
        async with provider(cert, keys=96) as company:
            line = await dial(company)
            called = company.calls[0]
            line.play(tone(0.2))
            assert await line.press("4#")
            assert not await line.press("") and not await line.press("4a")
            events = called.events
            assert [event[2] for event in events] == [4] * 8 + [11] * 8
            for each in (events[:8], events[8:]):
                assert len({event[0] for event in each}) == 1 and [event[1] for event in each] == [True] + [False] * 7
                assert [event[4] for event in each] == [160, 320, 480, 640, 800, 960, 960, 960] and [event[3] >> 7 for event in each] == [0] * 5 + [1] * 3
            await until(lambda: line.left() == 0)
            await asyncio.sleep(0.05)
            assert heard_tone(called.strip)[0] == pytest.approx(0.2, abs=0.05)
            await line.hang_up()
            assert company.wrong == []
        async with provider(cert, keys=None) as company:
            line = await dial(company)
            assert not await line.press("1")
            await line.hang_up()

    run(go())


def test_lost_mixed_up_and_late_packets_make_no_noise(cert):
    async def go():
        def delays(at):
            return 0.3 if at == 35 else 0.03 if at % 5 == 2 else 0

        async with provider(cert, "udp", plays=tone(1, 1000), loses=lambda at: at in (10, 25), delays=delays) as company:
            line, heard = await dial(company), bytearray()
            hearing = asyncio.create_task(listen(line, heard))
            await asyncio.sleep(1.2)
            await line.hang_up()
            await hearing
            samples = np.frombuffer(bytes(heard), "<i2")
            seconds, hertz, _ = heard_tone(heard)
            loud = sum(np.abs(samples[at:at + 160]).max() > 500 for at in range(0, len(samples) - 160, 160))
            assert abs(seconds - 1) < 0.07 and abs(hertz - 1000) < 5 and 40 <= loud <= 50 and np.abs(samples).max() < 9500

    run(go())


def test_a_pause_of_the_hub_makes_no_burst_and_loses_nothing(cert):
    async def go():
        async with provider(cert, plays=tone(1, 1000)) as company:
            line, heard = await dial(company), bytearray()
            hearing = asyncio.create_task(listen(line, heard))
            line.play(tone(0.8))
            await asyncio.sleep(0.2)
            stopped = time.monotonic()
            time.sleep(0.3)
            await asyncio.sleep(0)
            await until(lambda: line.left() == 0)
            await asyncio.sleep(0.4)
            called = company.calls[0]
            stamps = [each.stamp for when, each in called.arrived]
            steps = [(after - before) % 2**32 // 160 for before, after in zip(stamps, stamps[1:])]
            assert max(steps) >= 11 and steps.count(1) > len(steps) * 0.9
            when = [at for at, _ in called.arrived if at > stopped + 0.29]
            assert len([at for at in when if at < when[0] + 0.015]) <= 4
            samples = np.frombuffer(bytes(called.strip), "<i2")
            assert sum(np.abs(samples[at:at + 160]).max() > 500 for at in range(0, len(samples) - 160, 160)) in (40, 41)
            assert len(called.arrived) + sum(steps) - len(steps) == pytest.approx(len(heard) / FRAME, abs=5)
            await line.hang_up()
            await hearing

    run(go())


@pytest.mark.parametrize("way,locked", [("tls", True), ("udp", False)])
def test_the_sound_moves_and_is_held(cert, way, locked):
    async def go():
        async with provider(cert, way, locked, plays=tone(9, 1000)) as company:
            line, heard = await dial(company), bytearray()
            hearing = asyncio.create_task(listen(line, heard))
            called, = company.calls
            await asyncio.sleep(0.1)
            before = called.their_version
            said = await called.move()
            assert said.status == 200 and b"a=sendrecv" in said.body and (b"a=crypto:1" in said.body) == locked
            assert int(re.search(rb"o=- \d+ (\d+)", said.body)[1]) == before + 1
            count = len(called.arrived)
            await until(lambda: len(called.arrived) > count + 5)
            said = await called.move("sendonly")
            assert b"a=recvonly" in said.body
            line.play(tone(0.2))
            await asyncio.sleep(0.3)
            assert line.left() == pytest.approx(0.2) and line.ended == ""
            said = await called.move("sendrecv")
            await until(lambda: line.left() == 0)
            assert b"a=sendrecv" in said.body
            said = await called.ask("INVITE")
            assert said.status == 200 and said.body
            await line.hang_up()
            await hearing
            assert company.wrong == [] and heard_tone(heard)[1] == pytest.approx(1000, abs=5)

    run(go())


def test_a_stranger_does_not_take_over_a_call_in_the_clear(cert):
    async def go():
        async with provider(cert, "udp", False, plays=tone(9, 1000)) as company:
            line = await dial(company)
            media = line.media
            named = (media.theirs.host, media.theirs.port)
            await until(lambda: media.where == named and media.named)
            packet = sound.Packet(media.theirs.kind, 1, 1, 7, b"\0" * sound.STEP, False).write()
            media._take(packet, ("127.0.0.1", 9))
            assert media.where == named
            media.where, media.named, media.moved = ("127.0.0.1", 9), False, media.loop.time()
            for _ in range(60):
                media._take(packet, ("127.0.0.1", 9))
                await asyncio.sleep(0.02)
            assert media.where == named
            await line.hang_up()

    run(go())


def test_what_they_ask_in_a_call_is_answered(cert):
    async def go():
        async with provider(cert) as company:
            line = await dial(company)
            called, = company.calls
            assert (await called.ask("OPTIONS")).status == 200
            said = await called.ask("UPDATE", "Session-Expires: 1800\r\nMin-SE: 90\r\n")
            assert said.status == 200 and said.get("session-expires") == "1800;refresher=uas" and line.call.session == 1800
            assert (await called.ask("UPDATE", "Session-Expires: 1800;refresher=uac\r\n")).get("require") == "timer"
            assert (await called.ask("UPDATE", body=b"v=0\r\nm=audio 0 RTP/SAVP 8\r\n")).status == 488
            assert (await called.ask("INFO")).status == 405
            assert (await called.ask("OPTIONS", "Require: 100rel\r\n")).get("unsupported") == "100rel"
            assert (await called.ask("OPTIONS", number=101)).status == 500
            assert line.ended == ""
            mine = called.id
            called.id = "other"
            count = len(company.answers)
            for method in ("BYE", "UPDATE"):
                called.link.send(f"{method} sip:x SIP/2.0\r\nVia: SIP/2.0/TLS a;branch=z9hG4bK{method}\r\nFrom: <sip:a>;tag=1\r\nTo: <sip:b>;tag=2\r\n"
                                 f"Call-ID: other\r\nCSeq: 1 {method}\r\n")
            await until(lambda: len(company.answers) == count + 2)
            called.id = mine
            assert company.statuses()[-2:] == [481, 481] and line.ended == ""
            await line.hang_up()

    run(go())


def test_whoever_calls_the_hub_hears_that_it_is_busy(cert):
    async def go():
        async with provider(cert, "udp") as company:
            line = await dial(company)
            company.calls[0].link.send("INVITE sip:x SIP/2.0\r\nVia: SIP/2.0/UDP a;rport;branch=z9hG4bKin\r\nFrom: <sip:a>;tag=1\r\nTo: <sip:b>\r\n"
                                       "Call-ID: in\r\nCSeq: 1 INVITE\r\n")
            await until(lambda: 486 in company.statuses())
            assert line.ended == ""
            await line.hang_up()

    run(go())


@pytest.mark.parametrize("updates", [True, False])
def test_the_call_is_kept_alive_and_ends_by_itself_when_the_hub_dies(cert, updates):
    async def go():
        async with provider(cert, updates=updates) as company:
            told = Told()
            line = await dial(company, told=told, times=Times(session=1, t1=0.03))
            await asyncio.sleep(1.3)
            called, = company.calls
            assert not called.over and line.ended == "" and company.wrong == []
            again = company.named("UPDATE" if updates else "INVITE")
            assert len(again) >= (2 if updates else 4) and again[-1].get("min-se") == "1"
            assert told.kept[-1]["cseq"] > told.kept[0]["cseq"]
            died = time.monotonic()
            for task in list(line.call.beside):
                task.cancel()
            line.media.stop()
            await until(lambda: called.over)
            assert called.ended_by == "time" and time.monotonic() - died < 2
            line.call.finish("lost")
            line.limit.cancel()

    run(go())


def test_a_side_that_wants_to_hear_from_us_less_often(cert):
    async def go():
        async with provider(cert, least=120) as company:
            line = await dial(company)
            asked = [(each.get("session-expires"), each.get("min-se")) for each in company.named("INVITE")]
            assert asked == [("90;refresher=uac", "90")] * 2 + [("120;refresher=uac", "120")] and line.call.session == 120
            await line.hang_up()
            assert company.wrong == []

    run(go())


def test_both_ask_at_once_and_it_goes_on(cert):
    async def go():
        async with provider(cert, updates=False, glares=1) as company:
            line = await dial(company, times=Times(session=1, t1=0.03, glare=(0.02, 0.05)))
            await asyncio.sleep(0.8)
            assert len(company.named("INVITE")) == 4 and line.ended == "" and not company.calls[0].over
            line.call.inviting = True
            assert (await company.calls[0].ask("INVITE")).status == 491
            line.call.inviting = False
            await line.hang_up()
            assert company.wrong == []

    run(go())


def test_a_second_phone_that_says_yes_is_put_down(cert):
    async def go():
        async with provider(cert, forks="second") as company:
            line = await dial(company)
            await until(lambda: company.forked.count("BYE") >= 1)
            assert company.forked[0] == "ACK" and line.ended == "" and not company.calls[0].over
            await line.hang_up()

    run(go())


def test_who_wants_a_public_address_before_anything_else_gets_it(cert):
    async def go():
        async with provider(cert, challenge=0, public=("198.51.100.7", 40000), only_public=True) as company:
            line = await dial(company)
            assert len(company.named("INVITE")) == 2
            await line.hang_up()
            assert company.wrong == []

    run(go())


def test_a_yes_full_of_nonsense_is_still_only_a_problem(cert):
    async def go():
        for body in (b"", b"v=0\r\n", b"v=0\r\nc=IN IP6 ::1\r\nm=audio 9 RTP/SAVP 8\r\n", b"\xff\xfe", b"v=0\r\nc=IN IP4 127.0.0.1\r\nm=audio 0 RTP/SAVP 8\r\n"):
            async with provider(cert, reply_body=body, record_route=()) as company:
                with pytest.raises(Problem) as problem:
                    await dial(company)
                assert problem.value.code == "refused"
                await until(lambda: company.calls[0].ended_by == "caller")
        assert wire.uri("<sip:a b\r\n@c>") == "sip:ab@c"

    run(go())


def test_a_call_they_forgot_is_lost(cert):
    async def go():
        async with provider(cert) as company:
            line = await dial(company, times=Times(session=1, t1=0.03))
            company.calls[0].over = True
            await listen(line, bytearray())
            assert line.ended == "lost"

    run(go())


def test_a_side_that_wants_to_keep_it_alive_and_does_not(cert):
    async def go():
        async with provider(cert, session="1;refresher=uas") as company:
            line, began = await dial(company, times=Times(t1=0.03)), time.monotonic()
            await listen(line, bytearray())
            assert line.ended == "lost" and 0.6 < time.monotonic() - began < 2

    run(go())


def test_a_connection_that_breaks_is_opened_again(cert):
    async def go():
        async with provider(cert, plays=tone(2, 1000)) as company:
            line, heard = await dial(company, times=Times(t1=0.03, again=1)), bytearray()
            hearing = asyncio.create_task(listen(line, heard))
            company.public = ("203.0.113.9", 41000)
            company.hang()
            await until(lambda: len(company.named("UPDATE")) >= 2)
            called, = company.calls
            await until(lambda: "203.0.113.9" in called.their_sdp)
            await asyncio.sleep(0.4)
            assert line.ended == "" and "203.0.113.9:41000" in company.named("UPDATE")[-1].get("contact")
            await line.hang_up()
            await hearing
            assert called.ended_by == "caller" and company.wrong == [] and heard_tone(heard)[0] > 0.25

    run(go())


def test_a_connection_that_stays_away_is_lost_and_the_call_can_be_let_go_later(cert):
    async def go():
        async with provider(cert) as company:
            told = Told()
            line = await dial(company, told=told, times=Times(t1=0.03, again=0.3))
            company.shut()
            company.hang()
            await listen(line, bytearray())
            assert line.ended == "lost" and told.kept[-1] is not None
            await line.hang_up()
            kept = json.loads(json.dumps(told.kept[-1]))
            assert not await calling.let_go(account(company), kept, QUICK)
            company.server = await asyncio.start_server(company._serve, "127.0.0.1", company.port, ssl=company.context)
            assert await calling.let_go(account(company), kept, QUICK)
            assert company.calls[0].ended_by == "caller" and company.wrong == []
            assert await calling.let_go(account(company), kept, QUICK)
            assert not await calling.let_go(account(company, password="wrong"), kept, QUICK)
            assert not await calling.let_go(account(company), {"call_id": 1}, QUICK)

    run(go(), 12)


def test_a_dead_connection_is_noticed_by_its_silence(cert):
    async def go():
        async with provider(cert) as company:
            line = await dial(company, times=QUICK)
            await until(lambda: company.got.count(None) >= 2)
            links = len(company.links)
            company.pongs = False
            await until(lambda: len(company.links) > links)
            company.pongs = True
            await asyncio.sleep(0.1)
            assert line.ended == ""
            await line.hang_up()

    run(go())


def test_a_side_that_never_answers_an_empty_line_is_not_held_to_it(cert):
    async def go():
        async with provider(cert, pongs=False) as company:
            line = await dial(company)
            await asyncio.sleep(0.6)
            assert len(company.links) == 1 and line.ended == ""
            await line.hang_up()

    run(go())


def test_udp_says_everything_again_until_it_is_heard(cert):
    async def go():
        async with provider(cert, "udp", drops_ack=2, deaf={"INVITE"}) as company:
            dialing = asyncio.create_task(dial(company))
            await asyncio.sleep(0.1)
            company.deaf = set()
            line = await dialing
            called, = company.calls
            await until(lambda: called.acked)
            company.deaf = {"BYE"}
            leaving = asyncio.create_task(line.hang_up())
            await asyncio.sleep(0.1)
            company.deaf = set()
            await leaving
            assert called.ended_by == "caller" and company.wrong == []

    run(go())


def test_a_goodbye_nobody_answers_takes_no_longer_than_it_may(cert):
    async def go():
        async with provider(cert, deaf={"BYE"}) as company:
            told = Told()
            line, began = await dial(company, told=told, times=Times(t1=0.01, bye=0.2)), time.monotonic()
            await line.hang_up()
            assert 0.15 < time.monotonic() - began < 0.6 and line.ended == "he"
            await until(lambda: not wire._going)
            assert told.kept[-1] is not None

    run(go())


def test_who_is_told_can_break_nothing_and_nothing_private_is_logged(cert, caplog):
    def breaks(_):
        raise RuntimeError(NUMBER)

    async def go():
        async with provider(cert) as company:
            line = await calling.dial(account(company), NUMBER, 30, breaks, breaks, QUICK)
            await asyncio.sleep(0.1)
            company.hang()
            await asyncio.sleep(0.2)
            await line.hang_up()
            company.no = (486, f"{NUMBER} is busy")
            with contextlib.suppress(Problem):
                await dial(company)

    with caplog.at_level(logging.DEBUG, logger="hub.parts.calls"):
        run(go())
    said = caplog.text
    assert "call: answered" in said and "they said no with 486" in said
    for private in (NUMBER, NUMBER[1:], CALLER, USER, PASSWORD, "inline", "INVITE sip", "nonce"):
        assert private not in said


def test_a_frame_costs_next_to_nothing(cert):
    async def go():
        async with provider(cert, plays=tone(1)) as company:
            line = await dial(company)
            await asyncio.sleep(0.1)
            media = line.media
            raw = srtp.Lock(company.calls[0].secrets["80"], FULL)
            media.unlock = srtp.Unlock(company.calls[0].secrets["80"], FULL)
            ready = [raw(sound.Packet(8, at, at * 160, 5, bytes(160)).write()) for at in range(1000)]
            line.play(tone(20))
            began = time.process_time()
            for each in ready:
                media._take(each, media.where)
                media._send()
                media.evening.take()
            each = (time.process_time() - began) / 1000
            print(f"\na frame both ways with a lock on it: {each * 1e6:.0f} us, {each / 0.02:.2%} of one core")
            assert each < 0.002
            await line.hang_up()

    run(go())
