"""The sound of a call under lock (RFC 3711), with the keys the two sides gave each other in their SDP (RFC 4568).

AES comes from the libcrypto that is on the machine already, since the hub has no package for it. A key goes one way only: a Lock for what we
send, an Unlock for what they send."""

import ctypes
import ctypes.util
import functools
import hmac

from .sound import body_at

SUITES = {"AES_CM_128_HMAC_SHA1_80": 10, "AES_CM_128_HMAC_SHA1_32": 4}
"""Each kind of lock and how many bytes its seal on a packet is."""
KEY, SALT = 16, 14
SECRET = KEY + SALT
SEAL = 20
NAMES = ("libcrypto.so.3", "libcrypto.so", "libcrypto.so.1.1")
WINDOW = 128
SOURCES = 8


@functools.lru_cache
def library():
    """libcrypto, with the few calls used here described. The first time it is looked for on the disk, so not on the hub's loop."""
    for name in (ctypes.util.find_library("crypto"), *NAMES):
        try:
            found = ctypes.CDLL(name) if name else None
        except OSError:
            continue
        if found is not None:
            break
    else:
        raise OSError("no libcrypto")
    where, number = ctypes.c_void_p, ctypes.c_int
    found.EVP_CIPHER_CTX_new.restype, found.EVP_CIPHER_CTX_new.argtypes = where, []
    found.EVP_CIPHER_CTX_free.restype, found.EVP_CIPHER_CTX_free.argtypes = None, [where]
    found.EVP_aes_128_ctr.restype, found.EVP_aes_128_ctr.argtypes = where, []
    found.EVP_EncryptInit_ex.restype, found.EVP_EncryptInit_ex.argtypes = number, [where, where, where, ctypes.c_char_p, ctypes.c_char_p]
    found.EVP_EncryptUpdate.restype, found.EVP_EncryptUpdate.argtypes = number, [where, where, ctypes.POINTER(number), ctypes.c_char_p, number]
    return found


class Stream:
    """AES in counter mode with one key. The same call locks and unlocks."""

    ROOM = 4096

    def __init__(self, key):
        self.crypto = library()
        self.context = self.crypto.EVP_CIPHER_CTX_new()
        self.out = ctypes.create_string_buffer(self.ROOM)
        self.size = ctypes.c_int()
        if not self.context or self.crypto.EVP_EncryptInit_ex(self.context, self.crypto.EVP_aes_128_ctr(), None, key, bytes(16)) != 1:
            raise OSError("libcrypto has no AES")

    def __call__(self, start, data):
        out = self.out if len(data) <= self.ROOM else ctypes.create_string_buffer(len(data))
        if (self.crypto.EVP_EncryptInit_ex(self.context, None, None, None, start.to_bytes(16, "big")) != 1
                or self.crypto.EVP_EncryptUpdate(self.context, out, ctypes.byref(self.size), data, len(data)) != 1):
            raise OSError("AES failed")
        return ctypes.string_at(out, self.size.value)

    def __del__(self):
        if getattr(self, "context", None):
            self.crypto.EVP_CIPHER_CTX_free(self.context)


def derive(key, salt, label, length):
    """A key for one use out of the key they agreed on (RFC 3711, 4.3)."""
    return Stream(key)((int.from_bytes(salt, "big") ^ label << 48) << 16, bytes(length))


class _Keys:
    def __init__(self, secret, suite):
        key, salt = secret[:KEY], secret[KEY:SECRET]
        self.seal = SUITES[suite]
        self.stream = Stream(derive(key, salt, 0, KEY))
        self.sealing = derive(key, salt, 1, SEAL)
        self.salt = int.from_bytes(derive(key, salt, 2, SALT), "big") << 16

    def start(self, source, index):
        return self.salt ^ source << 64 ^ index << 16

    def sealed(self, data, index):
        return hmac.digest(self.sealing, data + (index >> 16).to_bytes(4, "big"), "sha1")[:self.seal]


class Lock(_Keys):
    """Locks what we send. The packets come in the order of their numbers."""

    def __init__(self, secret, suite):
        super().__init__(secret, suite)
        self.rounds = 0
        self.last = 0

    def __call__(self, raw):
        at, number, source = body_at(raw), int.from_bytes(raw[2:4], "big"), int.from_bytes(raw[8:12], "big")
        self.rounds += number < self.last
        self.last = number
        index = self.rounds << 16 | number
        locked = raw[:at] + self.stream(self.start(source, index), raw[at:])
        return locked + self.sealed(locked, index)


class Unlock(_Keys):
    """Unlocks what they send. A packet that is not theirs, was changed on its way or came before is None."""

    def __init__(self, secret, suite, mki=0):
        super().__init__(secret, suite)
        self.mki = mki
        self.sources = {}

    def __call__(self, raw):
        end = len(raw) - self.seal - self.mki
        at = body_at(raw[:max(0, end)])
        if not at:
            return None
        number, source = int.from_bytes(raw[2:4], "big"), int.from_bytes(raw[8:12], "big")
        highest, seen = self.sources.get(source, (None, 0))
        index = guess(highest, number)
        if index < 0 or highest is not None and (index <= highest - WINDOW or index <= highest and seen >> highest - index & 1):
            return None
        locked = raw[:end]
        if not hmac.compare_digest(self.sealed(locked, index), raw[len(raw) - self.seal:]):
            return None
        if highest is None:
            if len(self.sources) >= SOURCES:
                self.sources.pop(next(iter(self.sources)))
            self.sources[source] = index, 1
        elif index > highest:
            self.sources[source] = index, (seen << min(index - highest, WINDOW) | 1) & (1 << WINDOW) - 1
        else:
            self.sources[source] = highest, seen | 1 << highest - index
        return locked[:at] + self.stream(self.start(source, index), locked[at:])


def guess(highest, number):
    """The full number of a packet from its last 16 bits, by the highest one so far (RFC 3711, 3.3.1)."""
    if highest is None:
        return number
    rounds, last = highest >> 16, highest & 0xFFFF
    if last < 0x8000:
        return (rounds - (number - last > 0x8000)) * 0x10000 + number
    return (rounds + (last - 0x8000 > number)) * 0x10000 + number
