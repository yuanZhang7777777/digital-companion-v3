"""出站地址判断：回环识别，以及 test-provider 用的基础地址校验。

注意：这只是针对“测试 Provider”这一个入口的防护，不是通用的 SSRF 防护；
域名解析与真正发起连接之间仍存在 DNS 重绑定的时间窗口。
"""

import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urlparse

LOOPBACK_NAMES = frozenset({"localhost"})

Resolver = Callable[[str], list[str]]


def extract_host(url_or_host: str) -> str:
    """从 URL 或裸主机名里取出小写主机名（不含端口）；取不到返回空串。"""
    text = url_or_host.strip()
    if "://" not in text:
        text = f"//{text}"
    try:
        return (urlparse(text).hostname or "").lower()
    except ValueError:
        return ""


def _parse_ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None


def is_loopback_host(host: str) -> bool:
    """主机名是否为回环地址（localhost、127.0.0.0/8、::1）。0.0.0.0 不算回环。"""
    host = host.lower().strip("[]")
    if host in LOOPBACK_NAMES:
        return True
    ip = _parse_ip(host)
    if ip is None:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped.is_loopback
    return ip.is_loopback


def is_loopback_url(url: str) -> bool:
    return is_loopback_host(extract_host(url))


def system_resolver(host: str) -> list[str]:
    """用系统解析器取全部 IP；解析失败返回空列表（后续连接自然会失败）。"""
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return []
    return sorted({str(info[4][0]) for info in infos})


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (
        ip.is_private
        or ip.is_link_local
        or ip.is_unspecified
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_site_local
        # 云厂商元数据地址与运营商级 NAT 段
        or ip in ipaddress.ip_network("100.64.0.0/10")
    ) and not ip.is_loopback


BAD_URL_MESSAGE = (
    "模型服务地址不合法或不安全：只允许 http(s) 开头的公网服务地址，"
    "或本机回环地址（如 http://127.0.0.1:11434/v1 的 Ollama）；不能指向内网或链路本地地址。"
)


def validate_outbound_base_url(url: str, resolver: Resolver = system_resolver) -> None:
    """校验 Provider 基础地址：协议只能是 http/https，主机必须是回环或公网地址。

    不合规时抛 ValueError（中文提示）。域名会解析后逐个检查，任一结果为内网即拒绝。
    """
    try:
        parsed = urlparse(url.strip())
        host = (parsed.hostname or "").lower()
    except ValueError:
        raise ValueError(BAD_URL_MESSAGE) from None
    if parsed.scheme not in ("http", "https") or not host:
        raise ValueError(BAD_URL_MESSAGE)
    if is_loopback_host(host):
        return
    ip = _parse_ip(host)
    if ip is not None:
        if _is_blocked_ip(ip):
            raise ValueError(BAD_URL_MESSAGE)
        return
    for addr in resolver(host):
        resolved = _parse_ip(addr)
        if resolved is not None and (_is_blocked_ip(resolved) or resolved.is_loopback):
            raise ValueError(BAD_URL_MESSAGE)
