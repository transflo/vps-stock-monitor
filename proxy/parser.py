"""Share-link and subscription parser.

Turns the myriad of proxy share-link formats into :class:`proxy.models.ProxyNode`
objects.  Supported schemes:

* ``vless://``   – standard URL format (all transports / securities)
* ``vmess://``   – base64 JSON **and** vmess URL format
* ``trojan://``  – password@host:port with query params
* ``ss://``      – SIP002 (base64 or plain userinfo), legacy full base64,
  Shadowsocks-2022 ciphers
* ``socks://`` / ``socks5://`` / ``socks5h://``
* ``http://`` / ``https://`` proxy nodes
* ``hy2://`` / ``hysteria2://`` (stored, marked non-executable)

Also handles multi-line batches and whole base64-encoded subscriptions.
"""

from __future__ import annotations

import base64
import json
import re
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

from .models import (
    PROTOCOL_HYSTERIA2,
    PROTOCOL_HTTP,
    PROTOCOL_SHADOWSOCKS,
    PROTOCOL_SOCKS,
    PROTOCOL_TROJAN,
    PROTOCOL_VLESS,
    PROTOCOL_VMESS,
    ProxyNode,
    _as_bool,
    _as_int,
    _as_list,
)

_B64_RE = re.compile(r"^[A-Za-z0-9+/=_\-\s]+$")


# ── base64 helpers ───────────────────────────────────────────────────────────
def _fix_b64(s: str) -> str:
    s = re.sub(r"\s+", "", s).replace("-", "+").replace("_", "/")
    return s + "=" * (-len(s) % 4)


def b64_decode_text(s: str) -> str:
    """Decode a (possibly url-safe / unpadded) base64 string to text."""
    return base64.b64decode(_fix_b64(s)).decode("utf-8", errors="ignore")


def _try_b64(s: str) -> Optional[str]:
    """Best-effort base64 decode; returns ``None`` when ``s`` is not base64."""
    if not s or not _B64_RE.match(s):
        return None
    try:
        return b64_decode_text(s)
    except Exception:
        return None


def _looks_base64(s: str) -> bool:
    return bool(s) and bool(_B64_RE.match(s))


def _q1(q: Dict[str, List[str]], *keys: str, default: str = "") -> str:
    for k in keys:
        if k in q and q[k]:
            v = q[k][0]
            if v not in (None, ""):
                return v
    return default


def _split_hostport(value: str):
    """Split ``host:port`` (IPv6-aware) returning ``(host, port_int)``."""
    value = (value or "").strip()
    if value.startswith("["):
        host, _, rest = value[1:].partition("]")
        port = rest.lstrip(":")
    else:
        host, _, port = value.rpartition(":")
        if not _:
            host, port = value, ""
    return host.strip(), _as_int(port)


def _safe_port(u) -> Optional[int]:
    try:
        return u.port
    except ValueError:
        return None


def _split_fragment_query(body: str):
    """Split ``body#frag`` / ``body?query#frag`` -> (body, query, fragment)."""
    fragment = ""
    if "#" in body:
        body, fragment = body.split("#", 1)
    query = ""
    if "?" in body:
        body, query = body.split("?", 1)
    return body, query, fragment


# ── per-scheme parsers ───────────────────────────────────────────────────────
def _parse_vless(link: str) -> ProxyNode:
    u = urlparse(link)
    q = parse_qs(u.query, keep_blank_values=True)
    node = ProxyNode(protocol=PROTOCOL_VLESS)
    node.uuid = unquote(u.username or "")
    node.address = u.hostname or ""
    node.port = _safe_port(u)
    node.flow = _q1(q, "flow")
    node.network = _q1(q, "type", "network", default="tcp") or "tcp"
    node.security = _q1(q, "security", default="none") or "none"
    node.sni = _q1(q, "sni", "peer", "servername")
    node.fingerprint = _q1(q, "fp", "fingerprint")
    node.public_key = _q1(q, "pbk", "publicKey", "public_key")
    node.short_id = _q1(q, "sid", "shortId", "short_id")
    node.spider_x = _q1(q, "spx", "spiderX", "spider_x")
    node.alpn = _q1(q, "alpn")
    node.path = _q1(q, "path")
    node.host = _q1(q, "host")
    node.service_name = _q1(q, "serviceName", "servicename", "service_name")
    node.mode = _q1(q, "mode")
    node.header_type = _q1(q, "headerType", "header_type")
    node.allow_insecure = _as_bool(_q1(q, "allowInsecure", "insecure", "skipCertVerify"), False)
    node.encryption = _q1(q, "encryption", default="none") or "none"
    node.name = unquote(u.fragment or "")
    return node


def _vmess_from_json(data: Dict[str, Any]) -> ProxyNode:
    node = ProxyNode(protocol=PROTOCOL_VMESS)
    node.address = str(data.get("add") or data.get("address") or data.get("host_addr") or "")
    node.port = _as_int(data.get("port"))
    node.uuid = str(data.get("id") or data.get("uuid") or "")
    node.alter_id = _as_int(data.get("aid", data.get("alterId")), 0) or 0
    node.vmess_security = str(data.get("scy") or data.get("security") or "auto") or "auto"
    node.network = str(data.get("net") or data.get("network") or "tcp") or "tcp"
    node.header_type = str(data.get("type") or "")
    node.host = str(data.get("host") or "")
    node.path = str(data.get("path") or "")
    tls = str(data.get("tls") or "").strip().lower()
    if tls in ("tls", "reality", "1", "true", "xtls"):
        node.security = "reality" if tls == "reality" else "tls"
    else:
        node.security = "none"
    node.sni = str(data.get("sni") or "")
    node.alpn = _as_list(data.get("alpn"))
    node.fingerprint = str(data.get("fp") or "")
    node.name = str(data.get("ps") or data.get("remark") or "")
    return node


def _vmess_from_url(link: str) -> ProxyNode:
    u = urlparse(link)
    q = parse_qs(u.query, keep_blank_values=True)
    node = ProxyNode(protocol=PROTOCOL_VMESS)
    node.uuid = unquote(u.username or "")
    node.address = u.hostname or ""
    node.port = _safe_port(u)
    node.network = _q1(q, "type", "network", default="tcp") or "tcp"
    node.security = _q1(q, "security", "tls", default="none") or "none"
    node.sni = _q1(q, "sni", "peer")
    node.path = _q1(q, "path")
    node.host = _q1(q, "host")
    node.service_name = _q1(q, "serviceName", "servicename")
    node.alpn = _q1(q, "alpn")
    node.fingerprint = _q1(q, "fp", "fingerprint")
    node.allow_insecure = _as_bool(_q1(q, "allowInsecure", "insecure"), False)
    node.name = unquote(u.fragment or "")
    return node


def _parse_vmess(link: str) -> ProxyNode:
    payload = link.split("://", 1)[1] if "://" in link else link
    payload = payload.strip()
    data: Any = None
    # base64 JSON form: payload is base64 with no '@'
    if "@" not in payload and _looks_base64(payload):
        try:
            data = json.loads(b64_decode_text(payload))
        except Exception:
            data = None
    if isinstance(data, dict) and (data.get("add") or data.get("vnext") or data.get("port")):
        return _vmess_from_json(data)
    # otherwise treat as vmess URL format
    if "@" in payload:
        return _vmess_from_url(link)
    # last resort: maybe double-encoded
    decoded = _try_b64(payload)
    if decoded:
        try:
            data = json.loads(decoded)
            if isinstance(data, dict):
                return _vmess_from_json(data)
        except Exception:
            pass
    raise ValueError("无法解析 vmess 链接")


def _parse_trojan(link: str) -> ProxyNode:
    u = urlparse(link)
    q = parse_qs(u.query, keep_blank_values=True)
    node = ProxyNode(protocol=PROTOCOL_TROJAN)
    if u.password is not None:
        node.password = f"{unquote(u.username or '')}:{unquote(u.password)}"
    else:
        node.password = unquote(u.username or "")
    node.address = u.hostname or ""
    node.port = _safe_port(u)
    node.security = _q1(q, "security", default="tls") or "tls"
    node.sni = _q1(q, "sni", "peer", "servername")
    node.fingerprint = _q1(q, "fp", "fingerprint")
    node.public_key = _q1(q, "pbk", "publicKey", "public_key")
    node.short_id = _q1(q, "sid", "shortId", "short_id")
    node.spider_x = _q1(q, "spx", "spiderX", "spider_x")
    node.alpn = _q1(q, "alpn")
    node.network = _q1(q, "type", "network", default="tcp") or "tcp"
    node.path = _q1(q, "path")
    node.host = _q1(q, "host")
    node.service_name = _q1(q, "serviceName", "servicename")
    node.mode = _q1(q, "mode")
    node.header_type = _q1(q, "headerType", "header_type")
    node.flow = _q1(q, "flow")
    node.allow_insecure = _as_bool(_q1(q, "allowInsecure", "insecure", "skipCertVerify"), False)
    node.name = unquote(u.fragment or "")
    return node


def _parse_ss(link: str) -> ProxyNode:
    body = link.split("://", 1)[1] if "://" in link else link
    body, query, fragment = _split_fragment_query(body)
    node = ProxyNode(protocol=PROTOCOL_SHADOWSOCKS)
    node.name = unquote(fragment)

    if "@" in body:
        userinfo, hostpart = body.rsplit("@", 1)
        if ":" in userinfo:
            method, password = userinfo.split(":", 1)
            method, password = unquote(method), unquote(password)
        else:
            decoded = _try_b64(userinfo)
            if decoded and ":" in decoded:
                method, password = decoded.split(":", 1)
            else:
                method, password = "", decoded or unquote(userinfo)
        host, port = _split_hostport(hostpart)
        node.method, node.password = method, password
        node.address, node.port = host, port
    else:
        decoded = _try_b64(body)
        if not decoded:
            raise ValueError("无法解析 ss 链接")
        # legacy: method:password@host:port
        if "@" in decoded:
            userinfo, hostpart = decoded.rsplit("@", 1)
            method, _, password = userinfo.partition(":")
            host, port = _split_hostport(hostpart)
            node.method, node.password = method, password
            node.address, node.port = host, port
        else:
            raise ValueError("无法解析 ss 链接")

    if query:
        q = parse_qs(query, keep_blank_values=True)
        plugin = _q1(q, "plugin")
        if plugin:
            node.raw = dict(node.raw)
            node.raw["plugin"] = plugin
    if node.method and node.method.startswith("2022-"):
        node.raw = dict(node.raw)
        node.raw["ss2022"] = True
    return node


def _decode_authority(authority: str):
    """Decode ``user:pass@host:port`` from a (possibly base64) authority."""
    if "@" in authority:
        userinfo, hostpart = authority.rsplit("@", 1)
    else:
        decoded = _try_b64(authority)
        if decoded and "@" in decoded:
            userinfo, hostpart = decoded.rsplit("@", 1)
        else:
            userinfo, hostpart = "", authority
    username, password = "", ""
    if userinfo:
        if ":" in userinfo:
            username, password = userinfo.split(":", 1)
        else:
            decoded = _try_b64(userinfo)
            if decoded and ":" in decoded:
                username, password = decoded.split(":", 1)
            else:
                username = userinfo
    host, port = _split_hostport(hostpart)
    return unquote(username), unquote(password), host, port


def _parse_socks(link: str) -> ProxyNode:
    body = link.split("://", 1)[1] if "://" in link else link
    body, _query, fragment = _split_fragment_query(body)
    node = ProxyNode(protocol=PROTOCOL_SOCKS)
    username, password, host, port = _decode_authority(body)
    node.username, node.password = username, password
    node.address, node.port = host, port
    node.name = unquote(fragment)
    return node


def _parse_http(link: str) -> ProxyNode:
    u = urlparse(link)
    node = ProxyNode(protocol=PROTOCOL_HTTP)
    node.username = unquote(u.username or "")
    node.password = unquote(u.password or "")
    node.address = u.hostname or ""
    node.port = _safe_port(u)
    node.transport_tls = (u.scheme or "").lower() == "https"
    node.security = "tls" if node.transport_tls else "none"
    if node.port is None:
        node.port = 443 if node.transport_tls else 80
    node.name = unquote(u.fragment or "")
    return node


def _parse_hy2(link: str) -> ProxyNode:
    u = urlparse(link)
    q = parse_qs(u.query, keep_blank_values=True)
    node = ProxyNode(protocol=PROTOCOL_HYSTERIA2)
    if u.password is not None:
        auth = f"{unquote(u.username or '')}:{unquote(u.password)}"
    else:
        auth = unquote(u.username or "")
    if not auth:
        auth = _q1(q, "auth", "password")
    node.password = auth
    node.address = u.hostname or ""
    node.port = _safe_port(u)
    node.sni = _q1(q, "sni", "peer")
    node.allow_insecure = _as_bool(_q1(q, "insecure", "allowInsecure"), False)
    node.obfs = _q1(q, "obfs")
    node.obfs_password = _q1(q, "obfs-password", "obfsPassword")
    node.alpn = _q1(q, "alpn")
    node.fingerprint = _q1(q, "fp", "fingerprint")
    node.network = "quic"
    node.security = "tls"
    node.name = unquote(u.fragment or "")
    node._refresh_executable()
    return node


_SCHEME_HANDLERS = {
    "vless": _parse_vless,
    "vmess": _parse_vmess,
    "trojan": _parse_trojan,
    "ss": _parse_ss,
    "shadowsocks": _parse_ss,
    "socks": _parse_socks,
    "socks5": _parse_socks,
    "socks5h": _parse_socks,
    "http": _parse_http,
    "https": _parse_http,
    "hy2": _parse_hy2,
    "hysteria2": _parse_hy2,
}


def parse_link(link: str, source: str = "link") -> ProxyNode:
    """Parse a single share link into a :class:`ProxyNode`."""
    link = (link or "").strip()
    if "://" not in link:
        raise ValueError(f"无效的链接: {link[:40]}")
    scheme = link.split("://", 1)[0].strip().lower()
    handler = _SCHEME_HANDLERS.get(scheme)
    if handler is None:
        raise ValueError(f"不支持的协议: {scheme}")
    node = handler(link)
    node.source = source
    node._refresh_executable()
    return node


def parse_links(text: str, source: str = "subscription", dedupe: bool = False) -> List[ProxyNode]:
    """Parse a multi-line batch of links or a base64 subscription blob."""
    if not text:
        return []
    text = text.strip()
    # whole-body base64 subscription
    if "://" not in text:
        decoded = _try_b64(text)
        if decoded and "://" in decoded:
            text = decoded
    nodes: List[ProxyNode] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        if "://" not in line:
            decoded = _try_b64(line)
            if decoded and "://" in decoded:
                nodes.extend(parse_links(decoded, source=source))
            continue
        try:
            nodes.append(parse_link(line, source=source))
        except Exception:
            continue
    if dedupe:
        seen = set()
        unique = []
        for n in nodes:
            key = (n.protocol, n.address, n.port, n.uuid, n.password)
            if key in seen:
                continue
            seen.add(key)
            unique.append(n)
        nodes = unique
    return nodes


#: convenience alias
parse_subscription = parse_links


def node_from_manual(data: Dict[str, Any], node_id: str = "") -> ProxyNode:
    """Wrapper around :meth:`ProxyNode.from_manual`."""
    return ProxyNode.from_manual(data, node_id=node_id)


def node_to_manual(node: ProxyNode) -> Dict[str, Any]:
    """Wrapper around :meth:`ProxyNode.to_manual`."""
    return node.to_manual()
