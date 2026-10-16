"""``proxy`` package — proxy node modelling, Xray execution, pool failover and
a unified SSRF-safe fetcher with Cloudflare/FlareSolverr handling.

Public API
----------
* :class:`proxy.models.ProxyNode` — node model + 3x-ui / Xray conversions
* :func:`proxy.parser.parse_link` / :func:`proxy.parser.parse_links` — share
  link & subscription import
* :class:`proxy.xray.XrayManager` — Xray-core config generation & lifecycle
* :class:`proxy.pool.ProxyPool` — node registry, strategies, circuit breaker
* :class:`proxy.cf_cache.CfClearanceCache` — Cloudflare clearance cookie cache
* :class:`proxy.fetcher.Fetcher` / :class:`proxy.fetcher.FetchResult` — the
  unified fetcher
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from .cf_cache import CfClearanceCache, build_cookie_header, cookies_to_dict
from .fetcher import FetchResult, Fetcher
from .models import (
    DIRECT_REQUEST_PROTOCOLS,
    PROTOCOL_HTTP,
    PROTOCOL_HYSTERIA2,
    PROTOCOL_SHADOWSOCKS,
    PROTOCOL_SOCKS,
    PROTOCOL_TROJAN,
    PROTOCOL_VLESS,
    PROTOCOL_VMESS,
    SCHEME_TO_PROTOCOL,
    STATUS_DEGRADED,
    STATUS_DOWN,
    STATUS_HEALTHY,
    STATUS_UNTESTED,
    XRAY_PROTOCOLS,
    ProxyNode,
)
from .parser import (
    node_from_manual,
    node_to_manual,
    parse_link,
    parse_links,
    parse_subscription,
)
from .pool import MODES, STRATEGIES, ProxyPool
from .xray import XrayManager, locate_xray_binary

__version__ = "1.0.0"

__all__ = [
    # models
    "ProxyNode",
    "PROTOCOL_VLESS",
    "PROTOCOL_VMESS",
    "PROTOCOL_TROJAN",
    "PROTOCOL_SHADOWSOCKS",
    "PROTOCOL_SOCKS",
    "PROTOCOL_HTTP",
    "PROTOCOL_HYSTERIA2",
    "SCHEME_TO_PROTOCOL",
    "XRAY_PROTOCOLS",
    "DIRECT_REQUEST_PROTOCOLS",
    "STATUS_HEALTHY",
    "STATUS_DEGRADED",
    "STATUS_DOWN",
    "STATUS_UNTESTED",
    # parser
    "parse_link",
    "parse_links",
    "parse_subscription",
    "node_from_manual",
    "node_to_manual",
    # engine
    "XrayManager",
    "locate_xray_binary",
    # pool
    "ProxyPool",
    "STRATEGIES",
    "MODES",
    # cache
    "CfClearanceCache",
    "build_cookie_header",
    "cookies_to_dict",
    # fetcher
    "Fetcher",
    "FetchResult",
    # factory
    "create_stack",
]


def create_stack(
    config: Optional[Dict[str, Any]] = None,
    logger=None,
    data_dir: str = "data",
) -> Dict[str, Any]:
    """Wire together a pool + xray manager + cf cache + fetcher.

    Returns a dict with keys ``pool``, ``xray``, ``cache`` and ``fetcher``.
    ``config`` may carry ``nodes``, ``strategy``, ``mode``,
    ``allow_direct_fallback``, ``cooldown_seconds``, ``failure_threshold``,
    ``base_port``, ``bind_host``, ``flaresolverr_url`` and
    ``flaresolverr_use_proxy``.
    """
    config = config or {}
    xray = XrayManager(
        base_port=int(config.get("base_port", 20000)),
        bind_host=config.get("bind_host"),
        data_dir=os.path.join(data_dir, "xray"),
        xray_bin=config.get("xray_bin"),
        logger=logger,
    )
    pool = ProxyPool(
        strategy=config.get("strategy", "failover"),
        mode=config.get("mode", "failover"),
        allow_direct_fallback=config.get("allow_direct_fallback", True),
        cooldown_seconds=int(config.get("cooldown_seconds", 300)),
        failure_threshold=int(config.get("failure_threshold", 3)),
        xray=xray,
        logger=logger,
        data_path=config.get("pool_path", os.path.join(data_dir, "proxies.json")),
    )
    for nd in config.get("nodes", []) or []:
        try:
            pool.add_node(nd if isinstance(nd, ProxyNode) else ProxyNode.from_manual(nd))
        except Exception:
            continue

    cache = CfClearanceCache(
        path=config.get("cf_cache_path", os.path.join(data_dir, "cf_cache.json")),
        logger=logger,
    )
    fetcher = Fetcher(
        pool=pool,
        cf_cache=cache,
        flaresolverr_url=config.get("flaresolverr_url"),
        flaresolverr_use_proxy=config.get("flaresolverr_use_proxy", False),
        allow_direct_fallback=config.get("allow_direct_fallback", True),
        logger=logger,
    )
    return {"pool": pool, "xray": xray, "cache": cache, "fetcher": fetcher}
