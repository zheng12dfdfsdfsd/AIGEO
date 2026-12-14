"""出站网络地址校验（SSRF 防护）。抓取器与 robots 抓取共用。"""

from __future__ import annotations

import asyncio
import ipaddress
import socket

from app.crawler.errors import BlockedAddressError, CrawlError


async def ensure_public_host(host: str, allow_private: bool) -> None:
    """解析域名并拒绝内网、回环、链路本地、保留与组播地址。"""
    if allow_private:
        return
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise CrawlError("DNS_ERROR", f"域名解析失败：{host}", retryable=True) from exc

    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if not ip.is_global:
            raise BlockedAddressError(f"{host} 解析到非公网地址 {address}，已拒绝抓取")
