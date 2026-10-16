"""Proxy node data model and 3x-ui / Xray-core conversion helpers.

This module is deliberately dependency-free (stdlib only) so it can be unit
tested and imported from anywhere.  It implements the ``ProxyNode`` model used
across the ``proxy`` package and knows how to convert a node to/from:

* a flat "3x-ui panel/outbound modal" friendly dictionary, and
* the nested Xray-core outbound structure
  (``protocol`` / ``settings`` / ``streamSettings`` / ``mux``).

Conversions are loss-less in both directions for every field the panel exposes.
"""

from __future__ import annotations

import time
import uuid as _uuid
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional
from urllib.parse import quote

# ── Protocol / network / security vocabularies ───────────────────────────────
# Internally we use the *Xray* protocol names.  Link schemes are mapped onto
# these by the parser.
PROTOCOL_VLESS = "vless"
PROTOCOL_VMESS = "vmess"
PROTOCOL_TROJAN = "trojan"
PROTOCOL_SHADOWSOCKS = "shadowsocks"
PROTOCOL_SOCKS = "socks"
PROTOCOL_HTTP = "http"
PROTOCOL_HYSTERIA2 = "hysteria2"

PROTOCOLS = {
    PROTOCOL_VLESS,
    PROTOCOL_VMESS,
    PROTOCOL_TROJAN,
    PROTOCOL_SHADOWSOCKS,
    PROTOCOL_SOCKS,
    PROTOCOL_HTTP,
    PROTOCOL_HYSTERIA2,
}

#: Protocols the bundled Xray-core binary is able to execute.
XRAY_PROTOCOLS = {
    PROTOCOL_VLESS,
    PROTOCOL_VMESS,
    PROTOCOL_TROJAN,
    PROTOCOL_SHADOWSOCKS,
    PROTOCOL_SOCKS,
    PROTOCOL_HTTP,
}

#: Protocols that ``requests`` can speak to directly (no Xray required).
DIRECT_REQUEST_PROTOCOLS = {PROTOCOL_SOCKS, PROTOCOL_HTTP}

#: link scheme -> internal protocol
SCHEME_TO_PROTOCOL = {
    "vless": PROTOCOL_VLESS,
    "vmess": PROTOCOL_VMESS,
    "trojan": PROTOCOL_TROJAN,
    "ss": PROTOCOL_SHADOWSOCKS,
    "shadowsocks": PROTOCOL_SHADOWSOCKS,
    "socks": PROTOCOL_SOCKS,
    "socks5": PROTOCOL_SOCKS,
    "socks5h": PROTOCOL_SOCKS,
    "http": PROTOCOL_HTTP,
    "https": PROTOCOL_HTTP,
    "hy2": PROTOCOL_HYSTERIA2,
    "hysteria2": PROTOCOL_HYSTERIA2,
}

#: network aliases -> canonical Xray network name
NETWORK_ALIASES = {
    "h2": "http",
    "http2": "http",
    "splithttp": "xhttp",
    "tcp": "tcp",
    "ws": "ws",
    "websocket": "ws",
    "grpc": "grpc",
    "httpupgrade": "httpupgrade",
    "xhttp": "xhttp",
    "kcp": "kcp",
    "http": "http",
    "quic": "quic",
    "mkcp": "kcp",
}

SECURITY_ALIASES = {
    "": "none",
    "none": "none",
    "tls": "tls",
    "xtls": "tls",
    "reality": "reality",
}

#: Shadowsocks-2022 cipher prefixes.
SS2022_PREFIX = "2022-"

# ── Health / circuit-breaker status values ───────────────────────────────────
STATUS_HEALTHY = "healthy"
STATUS_DEGRADED = "degraded"
STATUS_DOWN = "down"
STATUS_UNTESTED = "untested"


# ── small coercion helpers ───────────────────────────────────────────────────
def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in ("1", "true", "yes", "on", "y")


def _as_int(value: Any, default: Optional[int] = None) -> Optional[int]:
    if value is None or value == "":
        return default
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _as_list(value: Any) -> List[str]:
    """Normalise a value that may be a list, comma string or single item."""
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [p.strip() for p in str(value).replace(";", ",").split(",") if p.strip()]


def _pick(d: Dict[str, Any], *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return default


def _hostport(address: str, port: Any) -> str:
    """Format ``host:port`` bracketing IPv6 literals."""
    if address and ":" in address and not address.startswith("["):
        return f"[{address}]:{port}"
    return f"{address}:{port}"


@dataclass
class ProxyNode:
    """A single upstream proxy / outbound node.

    The fields cover the union of every protocol supported by the package.  A
    given node only uses the subset relevant to its ``protocol``.
    """

    # ── identity ──
    id: str = ""
    name: str = ""
    protocol: str = PROTOCOL_VLESS
    enabled: bool = True
    priority: int = 0

    # ── endpoint ──
    address: str = ""
    port: Optional[int] = None

    # ── credentials ──
    uuid: str = ""
    password: str = ""
    username: str = ""
    method: str = ""          # shadowsocks cipher
    flow: str = ""            # vless / trojan flow
    alter_id: int = 0         # vmess aid
    vmess_security: str = "auto"  # vmess scy
    encryption: str = "none"  # vless encryption

    # ── transport ──
    network: str = "tcp"
    security: str = "none"
    sni: str = ""
    fingerprint: str = ""
    public_key: str = ""
    short_id: str = ""
    spider_x: str = ""
    alpn: List[str] = field(default_factory=list)
    path: str = ""
    host: str = ""
    service_name: str = ""
    mode: str = ""
    header_type: str = ""
    allow_insecure: bool = False
    transport_tls: bool = False  # https:// http-proxy itself is TLS

    # ── mux ──
    mux_enabled: bool = False
    mux_concurrency: int = 8

    # ── hysteria2 specific ──
    obfs: str = ""
    obfs_password: str = ""

    # ── execution capability ──
    executable: bool = True
    executable_reason: str = ""

    # ── runtime / circuit breaker (managed by ProxyPool) ──
    status: str = STATUS_UNTESTED
    consecutive_failures: int = 0
    success_count: int = 0
    fail_count: int = 0
    latency_ms: Optional[float] = None
    exit_ip: str = ""
    last_check: Optional[float] = None
    last_error: str = ""
    cooldown_until: float = 0.0

    # ── provenance ──
    source: str = ""          # "manual" | "link" | "subscription"
    raw: Dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------------ #
    def __post_init__(self) -> None:
        if not self.id:
            self.id = _uuid.uuid4().hex[:12]
        self.protocol = (self.protocol or PROTOCOL_VLESS).strip().lower()
        # alias protocol names coming from links
        if self.protocol in ("ss", "shadowsocks"):
            self.protocol = PROTOCOL_SHADOWSOCKS
        if self.protocol in ("socks5", "socks5h"):
            self.protocol = PROTOCOL_SOCKS
        if self.protocol in ("https",):
            self.protocol = PROTOCOL_HTTP
        self.network = NETWORK_ALIASES.get((self.network or "tcp").strip().lower(),
                                           (self.network or "tcp").strip().lower())
        self.security = SECURITY_ALIASES.get((self.security or "none").strip().lower(),
                                             (self.security or "none").strip().lower())
        if self.port is not None:
            self.port = _as_int(self.port, self.port)
        if isinstance(self.alpn, str):
            self.alpn = _as_list(self.alpn)
        self.mux_concurrency = _as_int(self.mux_concurrency, 8) or 8
        self.alter_id = _as_int(self.alter_id, 0) or 0
        self._refresh_executable()

    def _refresh_executable(self) -> None:
        """Derive execution capability from the protocol."""
        if self.protocol in XRAY_PROTOCOLS:
            self.executable = True
            self.executable_reason = ""
        else:
            self.executable = False
            if self.protocol == PROTOCOL_HYSTERIA2:
                self.executable_reason = (
                    "Xray-core 不支持 hysteria2 协议，无法通过内置引擎执行；"
                    "该节点仅保存配置，请使用支持 hy2 的客户端（sing-box / hysteria）。"
                )
            else:
                self.executable_reason = f"协议 {self.protocol} 不受 Xray-core 支持"

    # ------------------------------------------------------------------ #
    # convenience properties
    # ------------------------------------------------------------------ #
    @property
    def alpn_list(self) -> List[str]:
        if isinstance(self.alpn, str):
            return _as_list(self.alpn)
        return list(self.alpn or [])

    @property
    def is_healthy(self) -> bool:
        return self.status in (STATUS_HEALTHY, STATUS_DEGRADED, STATUS_UNTESTED)

    def in_cooldown(self, now: Optional[float] = None) -> bool:
        now = now if now is not None else time.time()
        return self.cooldown_until > now

    @property
    def display_name(self) -> str:
        return self.name or f"{self.protocol}-{self.address}:{self.port}"

    # ------------------------------------------------------------------ #
    # direct (requests) support
    # ------------------------------------------------------------------ #
    @property
    def supports_requests_direct(self) -> bool:
        return self.protocol in DIRECT_REQUEST_PROTOCOLS

    def direct_proxy_url(self) -> Optional[str]:
        """URL usable as a ``requests`` proxy (no Xray needed).

        Only meaningful for socks / http nodes.
        """
        if not self.address or self.port is None:
            return None
        auth = ""
        if self.username or self.password:
            u = quote(self.username or "", safe="")
            p = quote(self.password or "", safe="")
            auth = f"{u}:{p}@" if p else (f"{u}@" if u else "")
        hp = _hostport(self.address, self.port)
        if self.protocol == PROTOCOL_SOCKS:
            return f"socks5h://{auth}{hp}"
        if self.protocol == PROTOCOL_HTTP:
            scheme = "https" if self.transport_tls else "http"
            return f"{scheme}://{auth}{hp}"
        return None

    # ------------------------------------------------------------------ #
    # Xray outbound conversion
    # ------------------------------------------------------------------ #
    def stream_settings(self) -> Dict[str, Any]:
        """Build the ``streamSettings`` block for this node."""
        net = self.network or "tcp"
        sec = self.security or "none"
        ss: Dict[str, Any] = {"network": net, "security": sec}

        if sec == "tls":
            tls: Dict[str, Any] = {}
            if self.sni:
                tls["serverName"] = self.sni
            if self.alpn_list:
                tls["alpn"] = self.alpn_list
            if self.fingerprint:
                tls["fingerprint"] = self.fingerprint
            if self.allow_insecure:
                tls["allowInsecure"] = True
            ss["tlsSettings"] = tls
        elif sec == "reality":
            reality: Dict[str, Any] = {}
            if self.sni:
                reality["serverName"] = self.sni
            if self.fingerprint:
                reality["fingerprint"] = self.fingerprint
            if self.public_key:
                reality["publicKey"] = self.public_key
            if self.short_id:
                reality["shortId"] = self.short_id
            if self.spider_x:
                reality["spiderX"] = self.spider_x
            ss["realitySettings"] = reality

        if net == "ws":
            ws: Dict[str, Any] = {"path": self.path or "/"}
            if self.host:
                ws["headers"] = {"Host": self.host}
            ss["wsSettings"] = ws
        elif net == "grpc":
            grpc: Dict[str, Any] = {}
            if self.service_name:
                grpc["serviceName"] = self.service_name
            if self.mode in ("gun", "multi"):
                grpc["multiMode"] = self.mode == "multi"
            ss["grpcSettings"] = grpc
        elif net == "httpupgrade":
            hu: Dict[str, Any] = {"path": self.path or "/"}
            if self.host:
                hu["host"] = self.host
            ss["httpupgradeSettings"] = hu
        elif net == "xhttp":
            xh: Dict[str, Any] = {"path": self.path or "/"}
            if self.host:
                xh["host"] = self.host
            if self.mode:
                xh["mode"] = self.mode
            ss["xhttpSettings"] = xh
        elif net == "kcp":
            kcp: Dict[str, Any] = {}
            if self.header_type:
                kcp["header"] = {"type": self.header_type}
            ss["kcpSettings"] = kcp
        elif net == "http":
            http: Dict[str, Any] = {"path": self.path or "/"}
            if self.host:
                http["host"] = _as_list(self.host) or [self.host]
            ss["httpSettings"] = http
        return ss

    def to_xray_outbound(self, tag: Optional[str] = None) -> Dict[str, Any]:
        """Return the nested Xray-core outbound dict for this node."""
        if not self.executable:
            raise ValueError(self.executable_reason or "node is not executable")
        tag = tag or f"out-{self.id}"
        proto = self.protocol
        out: Dict[str, Any] = {"tag": tag, "protocol": proto}

        if proto == PROTOCOL_VLESS:
            user: Dict[str, Any] = {
                "id": self.uuid,
                "encryption": self.encryption or "none",
            }
            if self.flow:
                user["flow"] = self.flow
            out["settings"] = {
                "vnext": [{
                    "address": self.address,
                    "port": int(self.port or 0),
                    "users": [user],
                }]
            }
        elif proto == PROTOCOL_VMESS:
            user = {
                "id": self.uuid,
                "alterId": int(self.alter_id or 0),
                "security": self.vmess_security or "auto",
            }
            out["settings"] = {
                "vnext": [{
                    "address": self.address,
                    "port": int(self.port or 0),
                    "users": [user],
                }]
            }
        elif proto == PROTOCOL_TROJAN:
            server: Dict[str, Any] = {
                "address": self.address,
                "port": int(self.port or 0),
                "password": self.password,
            }
            if self.flow:
                server["flow"] = self.flow
            out["settings"] = {"servers": [server]}
        elif proto == PROTOCOL_SHADOWSOCKS:
            out["settings"] = {
                "servers": [{
                    "address": self.address,
                    "port": int(self.port or 0),
                    "method": self.method,
                    "password": self.password,
                }]
            }
        elif proto in (PROTOCOL_SOCKS, PROTOCOL_HTTP):
            server = {"address": self.address, "port": int(self.port or 0)}
            if self.username or self.password:
                server["users"] = [{"user": self.username, "pass": self.password}]
            out["settings"] = {"servers": [server]}

        if proto in (PROTOCOL_SOCKS, PROTOCOL_HTTP):
            # proxy transports do not use ws/grpc/etc.
            sec = "tls" if self.transport_tls else "none"
            stream: Dict[str, Any] = {"network": "tcp", "security": sec}
            if self.transport_tls:
                tls: Dict[str, Any] = {}
                if self.sni:
                    tls["serverName"] = self.sni
                if self.allow_insecure:
                    tls["allowInsecure"] = True
                stream["tlsSettings"] = tls
            out["streamSettings"] = stream
        else:
            out["streamSettings"] = self.stream_settings()

        if self.mux_enabled:
            mux: Dict[str, Any] = {"enabled": True}
            if self.mux_concurrency:
                mux["concurrency"] = int(self.mux_concurrency)
            out["mux"] = mux
        return out

    @classmethod
    def from_xray_outbound(cls, out: Dict[str, Any], node_id: str = "",
                           name: str = "") -> "ProxyNode":
        """Parse a nested Xray outbound dict into a node."""
        d = dict(out or {})
        protocol = (d.get("protocol") or PROTOCOL_VLESS).lower()
        settings = d.get("settings") or {}
        stream = d.get("streamSettings") or {}
        mux = d.get("mux") or {}

        node = cls(protocol=protocol, id=node_id, name=name)

        vnext = settings.get("vnext") or []
        servers = settings.get("servers") or []
        if vnext:
            v = vnext[0]
            node.address = str(v.get("address", ""))
            node.port = _as_int(v.get("port"))
            users = v.get("users") or [{}]
            user = users[0] if users else {}
            node.uuid = str(user.get("id", ""))
            node.flow = str(user.get("flow", "") or "")
            if user.get("security"):
                node.vmess_security = str(user["security"])
            if user.get("alterId") is not None:
                node.alter_id = _as_int(user.get("alterId"), 0) or 0
            if user.get("encryption"):
                node.encryption = str(user["encryption"])
        elif servers:
            s = servers[0]
            node.address = str(s.get("address", ""))
            node.port = _as_int(s.get("port"))
            node.password = str(s.get("password", "") or "")
            node.method = str(s.get("method", "") or "")
            node.flow = str(s.get("flow", "") or "")
            users = s.get("users") or []
            if users:
                node.username = str(users[0].get("user", "") or "")
                node.password = str(users[0].get("pass", "") or node.password)

        node._apply_stream_settings(stream)
        node.mux_enabled = _as_bool(mux.get("enabled"), False)
        node.mux_concurrency = _as_int(mux.get("concurrency"), 8) or 8
        node.source = "manual"
        node.raw = d
        return node

    def _apply_stream_settings(self, stream: Dict[str, Any]) -> None:
        if not stream:
            return
        self.network = NETWORK_ALIASES.get(
            str(stream.get("network", "tcp")).lower(), str(stream.get("network", "tcp")).lower()
        )
        sec = stream.get("security")
        if not sec:
            if stream.get("realitySettings"):
                sec = "reality"
            elif stream.get("tlsSettings"):
                sec = "tls"
        self.security = SECURITY_ALIASES.get(str(sec or "none").lower(), "none")

        tls = stream.get("tlsSettings") or {}
        if tls:
            self.sni = str(tls.get("serverName", "") or self.sni)
            self.alpn = _as_list(tls.get("alpn")) or self.alpn
            self.fingerprint = str(tls.get("fingerprint", "") or self.fingerprint)
            self.allow_insecure = _as_bool(tls.get("allowInsecure"), self.allow_insecure)

        reality = stream.get("realitySettings") or {}
        if reality:
            self.sni = str(reality.get("serverName", "") or self.sni)
            self.fingerprint = str(reality.get("fingerprint", "") or self.fingerprint)
            self.public_key = str(reality.get("publicKey", "") or self.public_key)
            self.short_id = str(reality.get("shortId", "") or self.short_id)
            self.spider_x = str(reality.get("spiderX", "") or self.spider_x)

        ws = stream.get("wsSettings") or {}
        if ws:
            self.path = str(ws.get("path", "") or self.path)
            headers = ws.get("headers") or {}
            self.host = str(headers.get("Host", "") or self.host)

        grpc = stream.get("grpcSettings") or {}
        if grpc:
            self.service_name = str(grpc.get("serviceName", "") or self.service_name)
            if "multiMode" in grpc:
                self.mode = "multi" if _as_bool(grpc.get("multiMode")) else "gun"

        hu = stream.get("httpupgradeSettings") or {}
        if hu:
            self.path = str(hu.get("path", "") or self.path)
            self.host = str(hu.get("host", "") or self.host)

        xh = stream.get("xhttpSettings") or stream.get("splithttpSettings") or {}
        if xh:
            self.path = str(xh.get("path", "") or self.path)
            self.host = str(xh.get("host", "") or self.host)
            self.mode = str(xh.get("mode", "") or self.mode)

        kcp = stream.get("kcpSettings") or {}
        if kcp:
            header = kcp.get("header") or {}
            self.header_type = str(header.get("type", "") or self.header_type)

        http = stream.get("httpSettings") or {}
        if http:
            self.path = str(http.get("path", "") or self.path)
            host = http.get("host")
            if isinstance(host, list):
                self.host = ",".join(str(h) for h in host)
            elif host:
                self.host = str(host)

    # ------------------------------------------------------------------ #
    # flat 3x-ui style manual dict conversion
    # ------------------------------------------------------------------ #
    @classmethod
    def from_manual(cls, data: Dict[str, Any], node_id: str = "") -> "ProxyNode":
        """Create a node from a manual dictionary.

        Accepts *both* the flat friendly form and the nested Xray form; nested
        input is detected automatically.
        """
        d = dict(data or {})
        nested = (
            "streamSettings" in d
            or ("settings" in d and isinstance(d.get("settings"), dict)
                and ("vnext" in d["settings"] or "servers" in d["settings"]))
        )
        if nested:
            node = cls.from_xray_outbound(d, node_id=node_id)
            node.source = "manual"
        else:
            node = cls(id=node_id)
            # protocol: prefer the explicit `protocol` key; fall back to `type`
            # only when it names a protocol (vmess JSON reuses `type` for the
            # header type, so it must not be mistaken for the protocol).
            proto = _pick(d, "protocol", "protocol_type")
            if proto is None and "type" in d and str(d["type"]).lower() in PROTOCOLS:
                proto = d["type"]
            if proto:
                node.protocol = str(proto).lower()
                node._refresh_executable()

        # endpoint / credentials (flat overrides win)
        if _pick(d, "address", "server", "add", "host_addr") is not None:
            node.address = str(_pick(d, "address", "server", "add", "host_addr"))
        if _pick(d, "port", "server_port") is not None:
            node.port = _as_int(_pick(d, "port", "server_port"), node.port)
        if _pick(d, "uuid", "id") is not None:
            node.uuid = str(_pick(d, "uuid", "id"))
        if _pick(d, "password", "passwd", "pass") is not None:
            node.password = str(_pick(d, "password", "passwd", "pass"))
        if _pick(d, "username", "user") is not None:
            node.username = str(_pick(d, "username", "user"))
        if _pick(d, "method", "cipher", "scy_method") is not None:
            node.method = str(_pick(d, "method", "cipher", "scy_method"))
        if _pick(d, "flow") is not None:
            node.flow = str(_pick(d, "flow"))
        if _pick(d, "alterId", "aid", "alter_id") is not None:
            node.alter_id = _as_int(_pick(d, "alterId", "aid", "alter_id"), 0) or 0
        if _pick(d, "scy", "vmess_security", "vmessSecurity") is not None:
            node.vmess_security = str(_pick(d, "scy", "vmess_security", "vmessSecurity"))
        if _pick(d, "encryption") is not None:
            node.encryption = str(_pick(d, "encryption"))

        # transport (flat)
        net = _pick(d, "network", "net")
        if net is None and "type" in d and str(d["type"]).lower() in NETWORK_ALIASES:
            net = d["type"]
        if net is not None:
            node.network = NETWORK_ALIASES.get(str(net).lower(), str(net).lower())
        if _pick(d, "security", "tls") is not None:
            node.security = SECURITY_ALIASES.get(str(_pick(d, "security", "tls")).lower(), "none")
        if _pick(d, "sni", "serverName", "servername", "peer") is not None:
            node.sni = str(_pick(d, "sni", "serverName", "servername", "peer"))
        if _pick(d, "fingerprint", "fp") is not None:
            node.fingerprint = str(_pick(d, "fingerprint", "fp"))
        if _pick(d, "publicKey", "public_key", "pbk") is not None:
            node.public_key = str(_pick(d, "publicKey", "public_key", "pbk"))
        if _pick(d, "shortId", "short_id", "sid") is not None:
            node.short_id = str(_pick(d, "shortId", "short_id", "sid"))
        if _pick(d, "spiderX", "spider_x", "spx") is not None:
            node.spider_x = str(_pick(d, "spiderX", "spider_x", "spx"))
        if _pick(d, "alpn") is not None:
            node.alpn = _as_list(_pick(d, "alpn"))
        if _pick(d, "path") is not None:
            node.path = str(_pick(d, "path"))
        if _pick(d, "host", "host_header") is not None:
            node.host = str(_pick(d, "host", "host_header"))
        if _pick(d, "serviceName", "service_name", "servicename") is not None:
            node.service_name = str(_pick(d, "serviceName", "service_name", "servicename"))
        if _pick(d, "mode") is not None:
            node.mode = str(_pick(d, "mode"))
        if _pick(d, "headerType", "header_type") is not None:
            node.header_type = str(_pick(d, "headerType", "header_type"))
        if _pick(d, "allowInsecure", "allow_insecure", "skipCertVerify", "insecure") is not None:
            node.allow_insecure = _as_bool(
                _pick(d, "allowInsecure", "allow_insecure", "skipCertVerify", "insecure")
            )

        # mux
        if _pick(d, "muxEnabled", "mux_enabled", "mux.enabled") is not None:
            node.mux_enabled = _as_bool(_pick(d, "muxEnabled", "mux_enabled"))
        if _pick(d, "muxConcurrency", "mux_concurrency") is not None:
            node.mux_concurrency = _as_int(_pick(d, "muxConcurrency", "mux_concurrency"), 8) or 8

        # hysteria2
        if _pick(d, "obfs") is not None:
            node.obfs = str(_pick(d, "obfs"))
        if _pick(d, "obfs_password", "obfsPassword") is not None:
            node.obfs_password = str(_pick(d, "obfs_password", "obfsPassword"))

        # metadata
        name_val = _pick(d, "name", "remark", "ps")
        if name_val is None and not nested:
            name_val = d.get("tag")
        if name_val is not None:
            node.name = str(name_val)
        if d.get("enabled") is not None:
            node.enabled = _as_bool(d.get("enabled"), True)
        if d.get("priority") is not None:
            node.priority = _as_int(d.get("priority"), 0) or 0
        if d.get("id") and not node_id:
            node.id = str(d["id"])
        if d.get("transport_tls") is not None:
            node.transport_tls = _as_bool(d.get("transport_tls"))

        node.source = "manual"
        node.raw = d
        node._refresh_executable()
        return node

    def to_manual(self) -> Dict[str, Any]:
        """Return the flat friendly 3x-ui style dictionary for this node."""
        return {
            "id": self.id,
            "name": self.name,
            "protocol": self.protocol,
            "enabled": self.enabled,
            "priority": self.priority,
            "address": self.address,
            "port": self.port,
            "uuid": self.uuid,
            "password": self.password,
            "username": self.username,
            "method": self.method,
            "flow": self.flow,
            "alterId": self.alter_id,
            "scy": self.vmess_security,
            "encryption": self.encryption,
            "network": self.network,
            "security": self.security,
            "sni": self.sni,
            "fingerprint": self.fingerprint,
            "publicKey": self.public_key,
            "shortId": self.short_id,
            "spiderX": self.spider_x,
            "alpn": self.alpn_list,
            "path": self.path,
            "host": self.host,
            "serviceName": self.service_name,
            "mode": self.mode,
            "headerType": self.header_type,
            "allowInsecure": self.allow_insecure,
            "muxEnabled": self.mux_enabled,
            "muxConcurrency": self.mux_concurrency,
            "obfs": self.obfs,
            "obfsPassword": self.obfs_password,
            "transport_tls": self.transport_tls,
            "executable": self.executable,
            "executableReason": self.executable_reason,
            "source": self.source,
        }

    # ------------------------------------------------------------------ #
    # serialisation
    # ------------------------------------------------------------------ #
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProxyNode":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        clean = {k: v for k, v in (data or {}).items() if k in known}
        node = cls(**clean)
        node._refresh_executable()
        return node

    def clone(self, new_id: bool = False) -> "ProxyNode":
        d = self.to_dict()
        if new_id:
            d["id"] = ""
            d["source"] = self.source
        node = ProxyNode.from_dict(d)
        if new_id:
            node.id = _uuid.uuid4().hex[:12]
        return node

    # ------------------------------------------------------------------ #
    def __str__(self) -> str:  # pragma: no cover - debug helper
        return f"<ProxyNode {self.protocol} {self.address}:{self.port} [{self.status}]>"
