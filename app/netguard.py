# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keep remote restore off loopback, private and link-local addresses.

A site's restore callback URL comes from whoever holds that site's API key,
and the console shows the site's answer to the admin. Without this guard a
stolen key could point a restore at the backup server's own network (cloud
metadata, admin panels on loopback) and read the answer back. The host is
checked when the site registers and again on every connection the push
makes, against the address actually connected to, so DNS rebinding can't
slip past the first lookup.

``TSPB_RESTORE_ALLOW_PRIVATE=1`` lets a TS Pro on the same LAN (private,
loopback or CGNAT addresses) be restored. Link-local addresses, which hold
cloud metadata services, are refused even then.
"""
import ipaddress
import os
import socket

from requests import Session
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

REFUSED = ("it is not a public address. To restore a TS Pro on your own "
           "network, set TSPB_RESTORE_ALLOW_PRIVATE=1 on the backup server")


class NonPublicHost(Exception):
    """The callback host resolves to an address restore may not reach.
    Deliberately not an OSError, so urllib3 neither retries nor rewraps it."""

    def __init__(self, host):
        super().__init__(f"{host}: {REFUSED}")
        self.host = host


def private_allowed():
    return os.environ.get("TSPB_RESTORE_ALLOW_PRIVATE", "").lower() in ("1", "true", "yes", "on")


def is_refused(address):
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        return True
    return not ip.is_global and not private_allowed()


def check_host(host, port=443):
    """Raise NonPublicHost if ``host`` resolves to a refused address. A name
    that doesn't resolve passes here; the connection reports it."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        return
    if any(is_refused(info[4][0]) for info in infos):
        raise NonPublicHost(host)


class _GuardedConnection:
    """Checked on every new connection, and on the connected socket itself."""

    def _new_conn(self):
        check_host(self._dns_host, self.port)
        sock = super()._new_conn()
        if is_refused(sock.getpeername()[0]):
            sock.close()
            raise NonPublicHost(self.host)
        return sock


class _GuardedHTTPConnection(_GuardedConnection, HTTPConnection):
    pass


class _GuardedHTTPSConnection(_GuardedConnection, HTTPSConnection):
    pass


class _GuardedHTTPPool(HTTPConnectionPool):
    ConnectionCls = _GuardedHTTPConnection


class _GuardedHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _GuardedHTTPSConnection


class _GuardedAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            "http": _GuardedHTTPPool, "https": _GuardedHTTPSPool}


def guarded_session():
    """A requests Session that refuses non-public peers on every connection."""
    sess = Session()
    sess.mount("http://", _GuardedAdapter())
    sess.mount("https://", _GuardedAdapter())
    return sess
