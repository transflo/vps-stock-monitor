"""Unified SSRF-safe HTTP fetcher with proxy-pool failover and FlareSolverr.

``Fetcher.fetch`` coordinates, in a single call:

* a direct connection,
* the multi-IP proxy pool (with automatic failover on network errors,
  timeouts, ``429`` and ``5xx``), and
* FlareSolverr for Cloudflare / WAF challenges,

while following redirects manually (max 5 hops) and validating **every** hop
through ``validate_url_fn``.  Cookies are preserved in the session across
redirects, which is required for WHMCS ``/store/...`` -> ``302
/cart.php?a=confproduct`` flows.

Solved Cloudflare clearance cookies are cached in :class:`CfClearanceCache` so
subsequent cycles to the same domain reuse the fast ``requests`` path instead of
launching Chromium again.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import requests

from .cf_cache import CfClearanceCache, cookies_to_dict
from .pool import ProxyPool

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0"
)
DEFAULT_HEADERS = {
    "accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
    "accept-language": "zh-CN,zh;q=0.9,en;q=0.8",
    "cache-control": "max-age=0",
    "upgrade-insecure-requests": "1",
}

#: Markers that indicate a Cloudflare / WAF interstitial or block page.
CF_MARKERS = (
    "just a moment",
    "cf-mitigated",
    "__cf_chl",
    "cf_chl_opt",
    "cf-browser-verification",
    "attention required",
    "cdn-cgi/challenge-platform",
    "challenge-platform",
    "checking your browser",
    "宝塔防火墙正在检查您的访问",
)

RETRYABLE_STATUSES = (429, 500, 502, 503, 504)
REDIRECT_STATUSES = (301, 302, 303, 307, 308)


@dataclass
class FetchResult:
    """A normalised HTTP response wrapper."""

    url: str = ""
    status_code: int = 0
    content: bytes = b""
    headers: Dict[str, str] = field(default_factory=dict)
    ok: bool = False
    via: str = ""            # direct | proxy | flaresolverr | blocked | none
    node_id: str = ""
    error: str = ""
    redirects: int = 0
    challenge: bool = False
    cookies: Dict[str, str] = field(default_factory=dict)
    elapsed_ms: float = 0.0

    @property
    def text(self) -> str:
        if isinstance(self.content, str):
            return self.content
        return self.content.decode("utf-8", errors="ignore")

    @property
    def from_proxy(self) -> bool:
        return self.via == "proxy"


class Fetcher:
    """SSRF-safe fetcher coordinating direct / proxy pool / FlareSolverr."""

    def __init__(
        self,
        pool: Optional[ProxyPool] = None,
        cf_cache: Optional[CfClearanceCache] = None,
        flaresolverr_url: Optional[str] = None,
        flaresolverr_use_proxy: bool = False,
        allow_direct_fallback: bool = True,
        max_redirects: int = 5,
        timeout: float = 15,
        logger=None,
    ) -> None:
        self.pool = pool
        self.cf_cache = cf_cache if cf_cache is not None else CfClearanceCache(logger=logger)
        self.flaresolverr_url = (
            flaresolverr_url
            or os.getenv("FLARESOLVERR_URL")
            or os.getenv("PROXY_HOST")
        )
        self.flaresolverr_use_proxy = bool(flaresolverr_use_proxy)
        self.allow_direct_fallback = bool(allow_direct_fallback)
        self.max_redirects = int(max_redirects)
        self.timeout = timeout
        self._logger = logger
        self._challenge_urls: set = set()

    # ------------------------------------------------------------------ #
    def _log(self, *args) -> None:
        if self._logger:
            try:
                self._logger(*args)
            except Exception:
                pass

    @staticmethod
    def _validate(url: str, validate_url_fn: Optional[Callable[[str], None]]) -> None:
        if validate_url_fn is not None:
            validate_url_fn(url)

    # ------------------------------------------------------------------ #
    # header / cache helpers
    # ------------------------------------------------------------------ #
    def _prepare_headers(self, url: str, headers: Optional[Dict[str, str]]) -> Dict[str, str]:
        hdrs = dict(DEFAULT_HEADERS)
        caller_headers = dict(headers or {})
        caller_has_ua = any(k.lower() == "user-agent" for k in caller_headers)
        caller_has_cookie = any(k.lower() == "cookie" for k in caller_headers)
        hdrs.update(caller_headers)
        if not caller_has_ua:
            hdrs["User-Agent"] = DEFAULT_UA

        if self.cf_cache is not None:
            domain = urlparse(url).hostname or ""
            cookie_header = self.cf_cache.cookie_header_for(domain)
            if cookie_header and not caller_has_cookie:
                hdrs["Cookie"] = cookie_header
            if not caller_has_ua:
                cached_ua = self.cf_cache.user_agent_for(domain)
                if cached_ua:
                    hdrs["User-Agent"] = cached_ua
        return hdrs

    # ------------------------------------------------------------------ #
    # challenge detection
    # ------------------------------------------------------------------ #
    @staticmethod
    def _is_challenge(status: int, headers: Dict[str, str], content) -> bool:
        text = content.decode("utf-8", errors="ignore") if isinstance(content, (bytes, bytearray)) else str(content or "")
        header_blob = " ".join(f"{k}:{v}" for k, v in (headers or {}).items())
        blob = f"{header_blob}\n{text[:8000]}".lower()
        for marker in CF_MARKERS:
            if marker in blob:
                return True
        # a bare 403 is treated as a block per the specification
        return status == 403

    @staticmethod
    def _is_retryable(status: int) -> bool:
        return status in RETRYABLE_STATUSES

    def is_challenge_mode(self, url: str) -> bool:
        return url in self._challenge_urls

    def mark_challenge(self, url: str) -> None:
        self._challenge_urls.add(url)

    # ------------------------------------------------------------------ #
    # core request with manual redirect following
    # ------------------------------------------------------------------ #
    def _request_with_redirects(
        self,
        url: str,
        headers: Dict[str, str],
        timeout: float,
        proxies: Optional[Dict[str, str]],
        validate_url_fn: Optional[Callable[[str], None]],
    ) -> Tuple[int, Dict[str, str], bytes, str, int, requests.Session]:
        session = requests.Session()
        current = url
        redirects = 0
        while True:
            self._validate(current, validate_url_fn)  # raises ValueError -> aborts
            resp = session.get(
                current,
                headers=headers,
                timeout=timeout,
                proxies=proxies,
                allow_redirects=False,
            )
            if resp.status_code in REDIRECT_STATUSES and resp.headers.get("Location"):
                redirects += 1
                if redirects > self.max_redirects:
                    raise requests.TooManyRedirects(
                        f"重定向次数超过 {self.max_redirects}: {url}"
                    )
                current = urljoin(current, resp.headers["Location"])
                continue
            return (
                resp.status_code,
                dict(resp.headers),
                resp.content,
                current,
                redirects,
                session,
            )

    # ------------------------------------------------------------------ #
    # public API
    # ------------------------------------------------------------------ #
    def fetch(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        timeout: float = 15,
        validate_url_fn: Optional[Callable[[str], None]] = None,
    ) -> FetchResult:
        timeout = timeout or self.timeout
        started = time.time()

        # SSRF check on the initial URL
        try:
            self._validate(url, validate_url_fn)
        except ValueError as exc:
            return FetchResult(url=url, error=f"URL 校验失败: {exc}", via="blocked")

        req_headers = self._prepare_headers(url, headers)

        plan = (
            self.pool.plan()
            if self.pool is not None
            else [("direct", None)]
        )

        last: Optional[FetchResult] = None
        challenge_seen = self.is_challenge_mode(url)

        for kind, node in plan:
            if kind == "direct":
                proxies = None
            else:
                proxies = self.pool.proxy_dict_for(node) if self.pool else None
                if not proxies:
                    # node not currently usable (e.g. xray not running) — this is
                    # an infrastructure issue, not a node-health failure, so do
                    # not trip the circuit breaker here.
                    self._log(
                        f"[代理] 跳过节点 "
                        f"{node.display_name if node else '?'}（无可用代理地址）"
                    )
                    continue

            try:
                status, resp_headers, content, final_url, redirects, session = (
                    self._request_with_redirects(url, req_headers, timeout, proxies, validate_url_fn)
                )
            except ValueError as exc:
                # SSRF / validation failure on a redirect hop -> abort
                return FetchResult(url=url, error=str(exc), via="blocked",
                                   elapsed_ms=round((time.time() - started) * 1000, 1))
            except requests.RequestException as exc:
                if self.pool and node is not None:
                    self.pool.record_failure(node.id, str(exc))
                last = FetchResult(
                    url=url, error=str(exc), via=kind,
                    node_id=node.id if node else "",
                    elapsed_ms=round((time.time() - started) * 1000, 1),
                )
                continue

            elapsed = round((time.time() - started) * 1000, 1)

            if self._is_challenge(status, resp_headers, content):
                challenge_seen = True
                if self.cf_cache is not None:
                    domain = urlparse(url).hostname or ""
                    self.cf_cache.invalidate(domain, node.id if node else "")
                if self.pool and node is not None:
                    self.pool.record_failure(node.id, f"Cloudflare 拦截 HTTP {status}")
                self.mark_challenge(url)
                last = FetchResult(
                    url=final_url, status_code=status, content=content,
                    headers=resp_headers, via=kind,
                    node_id=node.id if node else "", redirects=redirects,
                    challenge=True, cookies=session.cookies.get_dict(),
                    elapsed_ms=elapsed,
                )
                continue

            if self._is_retryable(status):
                if self.pool and node is not None:
                    self.pool.record_failure(node.id, f"HTTP {status}")
                last = FetchResult(
                    url=final_url, status_code=status, content=content,
                    headers=resp_headers, via=kind,
                    node_id=node.id if node else "", redirects=redirects,
                    cookies=session.cookies.get_dict(), elapsed_ms=elapsed,
                )
                continue

            # success
            if self.pool and node is not None:
                self.pool.record_success(node.id)
            return FetchResult(
                url=final_url, status_code=status, content=content,
                headers=resp_headers, ok=(200 <= status < 400), via=kind,
                node_id=node.id if node else "", redirects=redirects,
                cookies=session.cookies.get_dict(), elapsed_ms=elapsed,
            )

        # ── all candidates exhausted ──
        should_flare = bool(self.flaresolverr_url) and (
            challenge_seen
            or (last is not None and (last.challenge or last.status_code in (403, 503)
                                      or last.error))
        )
        if should_flare:
            flare = self._fetch_flaresolverr(url, req_headers, timeout)
            if flare is not None:
                return flare

        if last is not None:
            last.elapsed_ms = round((time.time() - started) * 1000, 1)
            return last
        return FetchResult(url=url, error="没有可用的请求路径", via="none")

    # ------------------------------------------------------------------ #
    # FlareSolverr
    # ------------------------------------------------------------------ #
    def _fetch_flaresolverr(
        self,
        url: str,
        headers: Dict[str, str],
        timeout: float,
    ) -> Optional[FetchResult]:
        domain = urlparse(url).hostname or ""
        endpoint = f"{self.flaresolverr_url.rstrip('/')}/v1"
        payload: Dict[str, Any] = {
            "cmd": "request.get",
            "url": url,
            "maxTimeout": max(60000, int(timeout * 1000)),
        }
        # forward non-cookie headers to FlareSolverr
        fwd = {k: v for k, v in (headers or {}).items() if k.lower() != "cookie"}
        if fwd:
            payload["headers"] = fwd

        active_node = self.pool.active_node() if self.pool else None
        if self.flaresolverr_use_proxy and active_node is not None and self.pool is not None:
            proxy_url = self.pool.flaresolverr_proxy_url_for(active_node)
            if proxy_url:
                payload["proxy"] = {"url": proxy_url}

        attempts: List[Dict[str, Any]] = [dict(payload)]
        if "proxy" in payload:
            # if FlareSolverr fails *with* the proxy, retry it directly
            attempts.append({k: v for k, v in payload.items() if k != "proxy"})

        last_err: Optional[str] = None
        for idx, attempt in enumerate(attempts):
            used_proxy = "proxy" in attempt
            try:
                self._log(
                    f"[FlareSolverr] 请求 {url} "
                    f"({'经代理' if used_proxy else '直连'})"
                )
                resp = requests.post(
                    endpoint, json=attempt, timeout=max(90, timeout + 60)
                )
                data = resp.json()
                if data.get("status") != "ok":
                    last_err = data.get("message") or f"FlareSolverr 返回 {data.get('status')}"
                    continue
                solution = data.get("solution") or {}
                body = solution.get("response")
                if body is None:
                    last_err = "FlareSolverr 空响应"
                    continue

                user_agent = solution.get("userAgent") or ""
                solution_cookies = solution.get("cookies") or []
                cookie_dict = cookies_to_dict(solution_cookies)

                if self.cf_cache is not None and cookie_dict:
                    self.cf_cache.set_from_solution(
                        domain, "", solution_cookies, user_agent
                    )
                    self._log(f"[CF缓存] 已缓存 {domain} 的 clearance cookie（{len(cookie_dict)} 项）")

                if self.pool and used_proxy and active_node is not None:
                    self.pool.record_success(active_node.id)

                content = body.encode("utf-8", errors="ignore") if isinstance(body, str) else body
                return FetchResult(
                    url=solution.get("url", url),
                    status_code=int(solution.get("status", 200) or 200),
                    content=content,
                    headers={},
                    ok=True,
                    via="flaresolverr",
                    node_id=active_node.id if (active_node and used_proxy) else "",
                    cookies=cookie_dict,
                )
            except Exception as exc:
                last_err = str(exc)
                continue

        self._log(f"[FlareSolverr] 失败: {last_err}")
        return None

    # ------------------------------------------------------------------ #
    def get_status(self) -> Dict[str, Any]:
        return {
            "flaresolverr_url": self.flaresolverr_url,
            "flaresolverr_use_proxy": self.flaresolverr_use_proxy,
            "allow_direct_fallback": self.allow_direct_fallback,
            "max_redirects": self.max_redirects,
            "challenge_urls": sorted(self._challenge_urls),
            "cf_cache": self.cf_cache.stats() if self.cf_cache else None,
            "pool": self.pool.get_status() if self.pool else None,
        }
