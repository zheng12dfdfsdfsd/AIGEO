"""出站网络地址校验（SSRF 防护）。抓取器与 robots 抓取共用。"""

from __future__ import annotations

import asyncio
import ipaddress
import socket

from app.crawler.errors import BlockedAddressError, CrawlError


def resolve_addresses(host: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """解析主机名并返回全部 IP；解析失败抛 ``socket.gaierror``。"""
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    addresses: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for info in infos:
        address = info[4][0]
        try:
            addresses.append(ipaddress.ip_address(address))
        except ValueError:
            continue
    return addresses


def non_public_addresses(host: str) -> list[str]:
    """返回主机解析结果中的非公网地址（内网/回环/链路本地/元数据等）。"""
    return [str(ip) for ip in resolve_addresses(host) if not ip.is_global]


async def ensure_public_host(host: str, allow_private: bool) -> None:
    """解析域名并拒绝内网、回环、链路本地、保留与组播地址。"""
    if allow_private:
        return
    try:
        blocked = await asyncio.to_thread(non_public_addresses, host)
    except socket.gaierror as exc:
        raise CrawlError("DNS_ERROR", f"域名解析失败：{host}", retryable=True) from exc
    if blocked:
        raise BlockedAddressError(
            f"{host} 解析到非公网地址 {blocked[0]}，已拒绝抓取"
        )
