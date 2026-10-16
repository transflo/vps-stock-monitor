"""Proxy pool: node registry, selection strategies and circuit breaker.

Routing modes
-------------
``direct_first``
    Try a direct connection first and only fail over to the proxy pool on
    error / block.
``proxy_first`` / ``failover``
    Use the proxy pool first, failing over across nodes; fall back to a direct
    connection when ``allow_direct_fallback`` is true.
``proxy_only``
    Only ever use the proxy pool, never a direct connection.
``direct_only``
    Disable the proxy pool entirely.

Selection strategies: ``failover`` (default), ``round_robin``, ``priority``,
``random`` and ``least_latency``.
"""

from __future__ import annotations

import json
import os
import random
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

import requests

from .models import (
    STATUS_DEGRADED,
    STATUS_DOWN,
    STATUS_HEALTHY,
    STATUS_UNTESTED,
    ProxyNode,
)
from .xray import XrayManager

TEST_URL = "https://www.cloudflare.com/cdn-cgi/trace"
FALLBACK_TEST_URL = "https://api.ipify.org?format=json"
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

STRATEGIES = ("failover", "round_robin", "priority", "random", "least_latency")
MODES = ("direct_first", "proxy_first", "failover", "proxy_only", "direct_only")


class ProxyPool:
    """A registry of proxy nodes plus health tracking and selection logic."""

    def __init__(
        self,
        nodes: Optional[Iterable[ProxyNode]] = None,
        strategy: str = "failover",
        mode: str = "failover",
        allow_direct_fallback: bool = True,
        cooldown_seconds: int = 300,
        failure_threshold: int = 3,
        xray: Optional[XrayManager] = None,
        logger=None,
        data_path: Optional[str] = None,
    ) -> None:
        self._lock = threading.RLock()
        self.nodes: Dict[str, ProxyNode] = {}
        self.strategy = strategy if strategy in STRATEGIES else "failover"
        self.mode = mode if mode in MODES else "failover"
        self.allow_direct_fallback = bool(allow_direct_fallback)
        self.cooldown_seconds = int(cooldown_seconds)
        self.failure_threshold = max(1, int(failure_threshold))
        self.xray = xray
        self._logger = logger
        self.data_path = data_path
        self._rr_index = 0
        if nodes:
            for node in nodes:
                self.add_node(node)

    # ------------------------------------------------------------------ #
    def _log(self, *args) -> None:
        if self._logger:
            try:
                self._logger(*args)
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    # registry
    # ------------------------------------------------------------------ #
    def add_node(self, node: ProxyNode, replace: bool = True) -> ProxyNode:
        with self._lock:
            if not replace and node.id in self.nodes:
                raise ValueError(f"节点已存在: {node.id}")
            self.nodes[node.id] = node
        return node

    def upsert_node(self, node: ProxyNode) -> ProxyNode:
        return self.add_node(node, replace=True)

    def remove_node(self, node_id: str) -> bool:
        with self._lock:
            return self.nodes.pop(node_id, None) is not None

    def get_node(self, node_id: str) -> Optional[ProxyNode]:
        return self.nodes.get(node_id)

    def all_nodes(self) -> List[ProxyNode]:
        return list(self.nodes.values())

    def enabled_nodes(self) -> List[ProxyNode]:
        return [n for n in self.nodes.values() if n.enabled]

    def count(self) -> Dict[str, int]:
        total = len(self.nodes)
        healthy = sum(1 for n in self.nodes.values() if n.status == STATUS_HEALTHY)
        return {"total": total, "healthy": healthy, "enabled": len(self.enabled_nodes())}

    # ------------------------------------------------------------------ #
    # selection
    # ------------------------------------------------------------------ #
    def _order(self, nodes: List[ProxyNode]) -> List[ProxyNode]:
        if not nodes:
            return []
        strategy = self.strategy
        if strategy in ("failover", "priority"):
            return sorted(nodes, key=lambda n: (n.priority, n.id))
        if strategy == "least_latency":
            return sorted(
                nodes,
                key=lambda n: (n.latency_ms if n.latency_ms is not None else float("inf"),
                               n.priority, n.id),
            )
        if strategy == "random":
            lst = list(nodes)
            random.shuffle(lst)
            return lst
        if strategy == "round_robin":
            lst = sorted(nodes, key=lambda n: n.id)
            if lst:
                self._rr_index %= len(lst)
                lst = lst[self._rr_index:] + lst[:self._rr_index]
                self._rr_index = (self._rr_index + 1) % len(lst)
            return lst
        return nodes

    def candidates(
        self,
        include_unhealthy: bool = False,
        exclude: Optional[Iterable[str]] = None,
    ) -> List[ProxyNode]:
        """Return enabled nodes ordered by the active strategy.

        Healthy (non-cooldown) nodes come first; unhealthy ones are appended
        only when ``include_unhealthy`` is set.
        """
        exclude = set(exclude or [])
        now = time.time()
        pool = [
            n for n in self.nodes.values()
            if n.enabled and n.id not in exclude
            and (n.executable or n.supports_requests_direct)
        ]
        healthy = [n for n in pool if n.is_healthy and not n.in_cooldown(now)]
        unhealthy = [n for n in pool if n not in healthy]
        result = self._order(healthy)
        if include_unhealthy:
            result = result + self._order(unhealthy)
        return result

    def next_node(self, exclude: Optional[Iterable[str]] = None) -> Optional[ProxyNode]:
        cands = self.candidates(exclude=exclude)
        return cands[0] if cands else None

    def plan(self, exclude: Optional[Iterable[str]] = None) -> List[Tuple[str, Optional[ProxyNode]]]:
        """Return the ordered ``[(kind, node)]`` plan for the active mode."""
        if self.mode == "direct_only":
            return [("direct", None)]
        proxies = [("proxy", n) for n in self.candidates(exclude=exclude)]
        plan: List[Tuple[str, Optional[ProxyNode]]] = []
        if self.mode == "direct_first":
            plan.append(("direct", None))
            plan.extend(proxies)
        elif self.mode in ("proxy_first", "failover"):
            plan.extend(proxies)
            if self.allow_direct_fallback:
                plan.append(("direct", None))
        elif self.mode == "proxy_only":
            plan.extend(proxies)
        else:  # pragma: no cover - guarded by MODES
            plan.extend(proxies)
            if self.allow_direct_fallback:
                plan.append(("direct", None))
        return plan

    def active_node(self) -> Optional[ProxyNode]:
        """First usable proxy node (used for FlareSolverr's proxy argument)."""
        cands = self.candidates()
        return cands[0] if cands else None

    # ------------------------------------------------------------------ #
    # proxy URL resolution
    # ------------------------------------------------------------------ #
    def proxy_url_for(self, node: Optional[ProxyNode]) -> Optional[str]:
        if node is None:
            return None
        # non-executable nodes (e.g. hysteria2) can never be driven by xray
        if node.executable and self.xray is not None and self.xray.is_running():
            url = self.xray.inbound_url(node.id)
            if url:
                return url
        # direct requests fallback for socks / http nodes
        if node.supports_requests_direct:
            return node.direct_proxy_url()
        return None

    def flaresolverr_proxy_url_for(self, node: Optional[ProxyNode]) -> Optional[str]:
        """Return a proxy URL reachable by FlareSolverr (handles Docker service hostname)."""
        if node is None:
            return None
        if node.executable and self.xray is not None and self.xray.is_running():
            url = self.xray.flaresolverr_inbound_url(node.id)
            if url:
                return url
        if node.supports_requests_direct:
            return node.direct_proxy_url()
        return None

    def proxy_dict_for(self, node: Optional[ProxyNode]) -> Optional[Dict[str, str]]:
        url = self.proxy_url_for(node)
        if not url:
            return None
        return {"http": url, "https": url}

    # ------------------------------------------------------------------ #
    # circuit breaker
    # ------------------------------------------------------------------ #
    def record_success(self, node_id: str, latency_ms: Optional[float] = None,
                       exit_ip: Optional[str] = None) -> None:
        node = self.get_node(node_id)
        if node is None:
            return
        with self._lock:
            node.success_count += 1
            node.consecutive_failures = 0
            node.last_check = time.time()
            node.last_error = ""
            node.cooldown_until = 0.0
            node.status = STATUS_HEALTHY
            if latency_ms is not None:
                node.latency_ms = latency_ms
            if exit_ip:
                node.exit_ip = exit_ip

    def record_failure(self, node_id: str, error: Optional[str] = None) -> None:
        node = self.get_node(node_id)
        if node is None:
            return
        with self._lock:
            node.fail_count += 1
            node.consecutive_failures += 1
            node.last_check = time.time()
            node.last_error = str(error or "")[:300]
            if node.consecutive_failures >= self.failure_threshold:
                node.status = STATUS_DOWN
                node.cooldown_until = time.time() + self.cooldown_seconds
                self._log(
                    f"[代理池] 节点 {node.display_name} 熔断 {self.cooldown_seconds}s "
                    f"({node.consecutive_failures} 次连续失败)"
                )
            else:
                node.status = STATUS_DEGRADED

    def reset_cooldowns(self) -> None:
        with self._lock:
            now = time.time()
            for node in self.nodes.values():
                if node.cooldown_until and node.cooldown_until <= now:
                    node.cooldown_until = 0.0
                    if node.status == STATUS_DOWN:
                        node.status = STATUS_UNTESTED

    # ------------------------------------------------------------------ #
    # connectivity testing
    # ------------------------------------------------------------------ #
    @staticmethod
    def _fetch_exit_ip(proxies: Dict[str, str], timeout: float) -> str:
        headers = {"User-Agent": DEFAULT_UA}
        last_exc: Optional[Exception] = None
        try:
            resp = requests.get(TEST_URL, proxies=proxies, timeout=timeout, headers=headers)
            if resp.status_code == 200:
                for line in resp.text.splitlines():
                    if line.startswith("ip="):
                        return line.split("=", 1)[1].strip()
        except Exception as exc:
            last_exc = exc
        # fallback
        resp = requests.get(FALLBACK_TEST_URL, proxies=proxies, timeout=timeout, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        ip = data.get("ip", "")
        if not ip and last_exc is not None:
            raise last_exc
        return ip

    def test_node(self, node_id: str, timeout: float = 15) -> Dict[str, Any]:
        """Test a single node through ``cloudflare.com/cdn-cgi/trace``."""
        node = self.get_node(node_id)
        if node is None:
            return {"ok": False, "node_id": node_id, "error": "节点不存在"}

        proxy_url = self.proxy_url_for(node)
        if not proxy_url:
            err = node.executable_reason or (
                "需要 xray 引擎运行才能测试该节点" if node.executable
                else "该节点不支持通过 requests 直连"
            )
            self.record_failure(node_id, err)
            return {"ok": False, "node_id": node_id, "error": err, "status": node.status}

        proxies = {"http": proxy_url, "https": proxy_url}
        started = time.time()
        try:
            exit_ip = self._fetch_exit_ip(proxies, timeout)
            latency = round((time.time() - started) * 1000, 1)
            self.record_success(node_id, latency, exit_ip)
            return {
                "ok": True,
                "node_id": node_id,
                "latency_ms": latency,
                "exit_ip": exit_ip,
                "status": node.status,
            }
        except Exception as exc:
            self.record_failure(node_id, str(exc))
            return {
                "ok": False,
                "node_id": node_id,
                "error": str(exc)[:200],
                "status": node.status,
            }

    def test_all_nodes(self, timeout: float = 15) -> List[Dict[str, Any]]:
        return [self.test_node(n.id, timeout=timeout) for n in self.all_nodes()]

    # ------------------------------------------------------------------ #
    # xray lifecycle helpers
    # ------------------------------------------------------------------ #
    def start_xray(self) -> bool:
        if self.xray is None:
            return False
        return self.xray.start(self.all_nodes())

    def stop_xray(self) -> None:
        if self.xray is not None:
            self.xray.stop()

    def restart_xray(self) -> bool:
        if self.xray is None:
            return False
        return self.xray.restart(self.all_nodes())

    # ------------------------------------------------------------------ #
    # status / persistence
    # ------------------------------------------------------------------ #
    def get_status(self) -> Dict[str, Any]:
        counts = self.count()
        return {
            "strategy": self.strategy,
            "mode": self.mode,
            "allow_direct_fallback": self.allow_direct_fallback,
            "cooldown_seconds": self.cooldown_seconds,
            "failure_threshold": self.failure_threshold,
            "counts": counts,
            "nodes": [n.to_dict() for n in self.all_nodes()],
            "xray": self.xray.get_status() if self.xray else None,
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "strategy": self.strategy,
            "mode": self.mode,
            "allow_direct_fallback": self.allow_direct_fallback,
            "cooldown_seconds": self.cooldown_seconds,
            "failure_threshold": self.failure_threshold,
            "nodes": [n.to_dict() for n in self.all_nodes()],
        }

    def load_dict(self, data: Dict[str, Any]) -> "ProxyPool":
        if not isinstance(data, dict):
            return self
        self.strategy = data.get("strategy", self.strategy) if data.get("strategy") in STRATEGIES else self.strategy
        self.mode = data.get("mode", self.mode) if data.get("mode") in MODES else self.mode
        if data.get("allow_direct_fallback") is not None:
            self.allow_direct_fallback = bool(data["allow_direct_fallback"])
        if data.get("cooldown_seconds") is not None:
            self.cooldown_seconds = int(data["cooldown_seconds"])
        if data.get("failure_threshold") is not None:
            self.failure_threshold = max(1, int(data["failure_threshold"]))
        for nd in data.get("nodes", []) or []:
            try:
                self.add_node(ProxyNode.from_dict(nd))
            except Exception:
                continue
        return self

    def save(self, path: Optional[str] = None) -> Optional[str]:
        path = path or self.data_path
        if not path:
            return None
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
        return path

    @classmethod
    def load(cls, path: str, **kwargs) -> "ProxyPool":
        pool = cls(data_path=path, **kwargs)
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    pool.load_dict(json.load(f))
            except Exception:
                pass
        return pool
