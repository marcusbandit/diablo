"""The one TLS context of this process, for httpx calls that open a connection of their own.

httpx.get() and the like read every certificate authority on the box anew for each call, plain http on
localhost included. The ears ask the dictation daemon how it is four times a second, so over two hours that was
28,800 times half a megabyte taken and given back in small pieces, from every thread they have. Each call still
gets a fresh connection, so none is ever sent down one the other side has closed."""

import functools

import httpx


@functools.lru_cache(maxsize=1)
def context():
    return httpx.create_ssl_context()
