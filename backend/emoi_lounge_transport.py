"""Public, certificate-verified HTTPS transport for external visitor lounges."""
import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException


MAX_RESPONSE = 512 * 1024
SPECIAL = tuple(map(ipaddress.ip_network, (
    "168.63.129.16/32", "64:ff9b::/96", "64:ff9b:1::/48",
    "2001::/32", "2002::/16",
)))


def endpoint_url(value):
    try:
        parts = urlsplit(value)
        url = httpx.URL(value)
        if (parts.scheme != "https" or not parts.hostname or not parts.path or parts.path == "/"
                or parts.port not in (None, 443) or parts.username is not None or parts.password is not None
                or any(char in value for char in ("?", "#", "\\", "%"))
                or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)):
            raise ValueError
        host = url.raw_host.decode("ascii").lower().rstrip(".")
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".home.arpa")):
            raise ValueError
        return url
    except (ValueError, httpx.InvalidURL):
        raise HTTPException(422, "请提供有效的公网上 HTTPS MCP 地址（端口 443）") from None


def public_address(address):
    ip = ipaddress.ip_address(address)
    return (ip.is_global and not ip.is_multicast and not ip.is_reserved
            and not getattr(ip, "is_site_local", False)
            and not getattr(ip, "ipv4_mapped", None)
            and not any(ip in network for network in SPECIAL))


async def resolve_public(url):
    host = url.raw_host.decode("ascii")
    try:
        ipaddress.ip_address(host)
        candidates = [(socket.AF_INET6 if ":" in host else socket.AF_INET, host)]
    except ValueError:
        try:
            records = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(
                host, 443, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP), 4)
        except (TimeoutError, OSError):
            raise HTTPException(502, "会客室域名解析失败或超时") from None
        candidates = [(family, address[0]) for family, _, _, _, address in records]
    if not candidates or any(not public_address(address) for _, address in candidates):
        raise HTTPException(422, "会客室地址必须仅解析到可用的公网 IP")
    # Bind every HTTP request in this MCP session to one vetted numeric address.
    return min(candidates, key=lambda item: item[0] != socket.AF_INET)[1]


class BoundedStream(httpx.AsyncByteStream):
    def __init__(self, stream, transport):
        self.stream = stream
        self.transport = transport

    async def __aiter__(self):
        async for chunk in self.stream:
            self.transport.remaining -= len(chunk)
            if self.transport.remaining < 0:
                raise httpx.ProtocolError("Lounge response exceeds the session limit")
            yield chunk

    async def aclose(self):
        await self.stream.aclose()


class PinnedLoungeTransport(httpx.AsyncHTTPTransport):
    def __init__(self, url, address):
        super().__init__(trust_env=False, retries=0)
        self.url = url
        self.address = address
        self.remaining = MAX_RESPONSE

    async def handle_async_request(self, request):
        if request.url != self.url:
            raise httpx.ProtocolError("Lounge connection target changed")
        pinned = httpx.Request(request.method, request.url.copy_with(host=self.address),
                               headers=request.headers, stream=request.stream,
                               extensions={**request.extensions, "sni_hostname": self.url.host})
        response = await super().handle_async_request(pinned)
        if 300 <= response.status_code < 400:
            await response.aclose()
            raise httpx.ProtocolError("Lounge redirects are disabled")
        # Count the wire bytes, and decline compression so decoded data cannot expand past the limit.
        encoding = response.headers.get("content-encoding", "identity").lower()
        length = response.headers.get("content-length")
        if encoding != "identity" or (length is not None and (not length.isdigit() or
                len(length) > 12 or int(length) > self.remaining)):
            await response.aclose()
            raise httpx.ProtocolError("Lounge response encoding or length is unsupported")
        response.stream = BoundedStream(response.stream, self)
        return response
