"""Outbound HTTP to tenant-supplied URLs (catalog import, CRM webhooks).

Both features let a tenant make the server fetch or post to an arbitrary URL, the
classic SSRF setup. Every call resolves the host off the event loop, refuses
private / loopback / link-local targets, checks the address the socket actually
connected to (defeats DNS rebinding), caps the body while streaming and bounds the
whole exchange with one deadline.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlparse

import httpx

_LOCAL_SUFFIXES = (".local", ".internal", ".localhost")


class UnsafeURLError(ValueError):
    """The URL points somewhere the server must not reach (message is user-safe)."""


def blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def check_url_shape(url: str) -> str:
    """Cheap syntactic checks, usable when a form is saved."""
    text = (url or "").strip()
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"}:
        raise UnsafeURLError("Посилання має починатися з http:// або https://")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise UnsafeURLError("У посиланні немає хоста")
    if host == "localhost" or host.endswith(_LOCAL_SUFFIXES):
        raise UnsafeURLError("Внутрішні адреси заборонені")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        return text
    if blocked_ip(literal):
        raise UnsafeURLError("Адреси приватної мережі заборонені")
    return text


async def assert_public_host(url: str) -> str:
    text = check_url_shape(url)
    host = urlparse(text).hostname or ""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise UnsafeURLError("Не вдалося знайти хост") from exc
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            continue
        if blocked_ip(ip):
            raise UnsafeURLError("Хост вказує на приватну мережу")
    return text


def _connected_ip(response: httpx.Response) -> str | None:
    stream = response.extensions.get("network_stream")
    if stream is None:
        return None
    addr = stream.get_extra_info("server_addr")
    return addr[0] if addr else None


async def safe_request(
    method: str,
    url: str,
    *,
    max_bytes: int,
    timeout: float,
    **kwargs: object,
) -> tuple[httpx.Response, bytes]:
    """Send one request to a public host. Raises ``UnsafeURLError`` or ``httpx`` errors."""
    target = await assert_public_host(url)
    async with asyncio.timeout(timeout):
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            async with client.stream(method, target, **kwargs) as response:
                peer = _connected_ip(response)
                if peer is not None and blocked_ip(ipaddress.ip_address(peer)):
                    raise UnsafeURLError("Хост вказує на приватну мережу")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > max_bytes:
                        raise UnsafeURLError("Відповідь завелика")
                return response, bytes(body)
