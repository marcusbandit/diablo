"""Opus sound in and out of its Ogg wrapping, for clips that cross the network in pieces.

A phone sends what it records as bare Opus packets and plays bare packets back (docs/voice.md, Speech for
the phone), while speech to text wants a file and Fish Audio and ffmpeg write one. `Reader` takes an Ogg
stream apart as it arrives, `ogg` puts packets into a file, `encode` makes packets of raw sound with one
ffmpeg, which starts in about 10 ms on the Pi, and `to_wav` makes a wav of a file.
"""

import struct
import subprocess
import threading
import zlib

RATE = 48000
FRAME = 960
PRESKIP = 312
BITRATE = 32000
PAGE_PACKETS = 50
CHUNK_S = 0.1
_REVERSED = bytes(int(f"{byte:08b}"[::-1], 2) for byte in range(256))


def _crc(page):
    """Ogg's checksum, which is zlib's with every bit the other way round and nothing inverted."""
    found = zlib.crc32(page.translate(_REVERSED), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int(f"{found:032b}"[::-1], 2)


def _page(packets, granule, sequence, flags, serial=1):
    lacing = b"".join(b"\xff" * (len(packet) // 255) + bytes([len(packet) % 255]) for packet in packets)
    head = struct.pack("<4sBBqIII", b"OggS", 0, flags, granule, serial, sequence, 0) + bytes([len(lacing)]) + lacing
    page = head + b"".join(packets)
    return page[:22] + struct.pack("<I", _crc(page)) + page[26:]


def ogg(packets, preskip=PRESKIP, rate=16000):
    """An Ogg Opus file of 20 ms packets, one channel."""
    out = [_page([struct.pack("<8sBBHIhB", b"OpusHead", 1, 1, preskip, rate, 0, 0)], 0, 0, 2),
           _page([struct.pack("<8sI6sI", b"OpusTags", 6, b"diablo", 0)], 0, 1, 0)]
    batch, room, sequence, said = [], 255, 2, 0
    for packet in packets:
        needs = len(packet) // 255 + 1
        if batch and (len(batch) >= PAGE_PACKETS or needs > room):
            out.append(_page(batch, said * FRAME, sequence, 0))
            batch, room, sequence = [], 255, sequence + 1
        batch.append(packet)
        room -= needs
        said += 1
    out.append(_page(batch, said * FRAME, sequence, 4))
    return b"".join(out)


class Reader:
    """Feed it an Ogg Opus stream as it comes; it hands back the packets of sound that are whole.
    preskip is the start to leave out, in samples at RATE, once its head has come."""

    def __init__(self):
        self.preskip = None
        self._left = b""
        self._part = b""

    def feed(self, data):
        self._left += data
        packets = []
        while len(self._left) >= 27:
            if self._left[:4] != b"OggS":
                raise ValueError("not an Ogg stream")
            count = self._left[26]
            sizes = self._left[27:27 + count]
            whole = 27 + count + sum(sizes)
            if len(sizes) < count or len(self._left) < whole:
                break
            at = 27 + count
            for size in sizes:
                self._part += self._left[at:at + size]
                at += size
                if size < 255:
                    packets.append(self._part)
                    self._part = b""
            self._left = self._left[whole:]
        return [packet for packet in packets if not self._header(packet)]

    def _header(self, packet):
        if packet.startswith(b"OpusHead"):
            self.preskip = struct.unpack_from("<H", packet, 10)[0]
            return True
        return packet.startswith(b"OpusTags") or not packet


def split(data):
    """The packets of a run of them, each behind its length in two bytes, and how much of data they take."""
    packets, at = [], 0
    while at + 2 <= len(data):
        size = int.from_bytes(data[at:at + 2], "big")
        if at + 2 + size > len(data):
            break
        packets.append(bytes(data[at + 2:at + 2 + size]))
        at += 2 + size
    return packets, at


def joined(packets):
    return b"".join(len(packet).to_bytes(2, "big") + packet for packet in packets)


def encode(pcm, rate, ffmpeg):
    """Lists of packets out of raw 16 bit mono sound that comes in pieces, each as soon as it is made."""
    process = subprocess.Popen(
        [ffmpeg, "-v", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-probesize", "32", "-i", "pipe:0",
         "-c:a", "libopus", "-b:a", str(BITRATE), "-page_duration", "20000", "-flush_packets", "1", "-f", "ogg", "pipe:1"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    trouble = []

    def write():
        size = int(rate * CHUNK_S) * 2
        try:
            for piece in pcm:
                try:
                    for at in range(0, len(piece), size):
                        process.stdin.write(piece[at:at + size])
                except (OSError, ValueError):
                    break
        except Exception as error:
            trouble.append(error)
        finally:
            try:
                process.stdin.close()
            except OSError:
                pass

    writer = threading.Thread(target=write, name="opus", daemon=True)
    writer.start()
    reader = Reader()
    try:
        while data := process.stdout.read(65536):
            packets = reader.feed(data)
            if packets:
                yield reader.preskip or 0, packets
        writer.join()
        if trouble:
            raise trouble[0]
        if process.wait(5):
            raise OSError("ffmpeg could not make the sound smaller")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        process.stdout.close()


def to_wav(data, ffmpeg, rate=16000):
    done = subprocess.run([ffmpeg, "-v", "error", "-i", "pipe:0", "-ar", str(rate), "-ac", "1", "-f", "s16le", "pipe:1"],
                          input=data, capture_output=True, timeout=20, check=True)
    head = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(done.stdout), b"WAVE", b"fmt ", 16, 1, 1, rate, rate * 2, 2, 16,
                       b"data", len(done.stdout))
    return head + done.stdout
