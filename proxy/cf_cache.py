"""Cloudflare clearance (``cf_clearance``) cookie cache.

Keeps a bounded, in-memory cache mirrored to a small JSON file
(``data/cf_cache.json``) so that a clearance cookie solved once by FlareSolverr
can be reused by fast ``requests`` calls on subsequent monitor cycles instead of
launching a headless Chromium every time.

Entries are keyed by ``(domain, route_key)`` and store the raw cookie dict, a
ready-to-send ``Cookie`` header, the browser ``user_agent`` that solved the
challenge, and timestamps.  Expired entries are pruned automatically and the
file is written atomically, and only when a *new* cookie has actually been
solved (never on reads).
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Dict, List, Optional, Union

DEFAULT_TTL = 1800        # 30 minutes
DEFAULT_MAX_ENTRIES = 100


def build_cookie_header(cookies: Union[Dict[str, str], List[Dict[str, Any]], None]) -> str:
    """Build a ``name=value; name2=value2`` Cookie header from various shapes."""
    if not cookies:
        return ""
    if isinstance(cookies, dict):
        return "; ".join(f"{k}={v}" for k, v in cookies.items())
    parts = []
    for c in cookies:
        if isinstance(c, dict) and c.get("name"):
            parts.append(f"{c['name']}={c.get('value', '')}")
    return "; ".join(parts)


def cookies_to_dict(cookies: Union[Dict[str, str], List[Dict[str, Any]], None]) -> Dict[str, str]:
    """Normalise a cookies value into a flat ``{name: value}`` dict."""
    if not cookies:
        return {}
    if isinstance(cookies, dict):
        return {str(k): str(v) for k, v in cookies.items()}
    out: Dict[str, str] = {}
    for c in cookies:
        if isinstance(c, dict) and c.get("name"):
            out[str(c["name"])] = str(c.get("value", ""))
    return out


class CfClearanceCache:
    """Bounded cache of Cloudflare clearance solutions."""

    def __init__(
        self,
        path: Optional[str] = "data/cf_cache.json",
        max_entries: int = DEFAULT_MAX_ENTRIES,
        ttl: int = DEFAULT_TTL,
        logger=None,
    ) -> None:
        self.path = path
        self.max_entries = int(max_entries)
        self.ttl = int(ttl)
        self._logger = logger
        self._lock = threading.RLock()
        self._cache: Dict[str, Dict[str, Any]] = {}
        if self.path:
            self._load()

    # ------------------------------------------------------------------ #
    def _log(self, *args) -> None:
        if self._logger:
            try:
                self._logger(*args)
            except Exception:
                pass

    @staticmethod
    def make_key(domain: str, route_key: str = "") -> str:
        return f"{(domain or '').lower()}|{route_key or ''}"

    @staticmethod
    def _expired(entry: Dict[str, Any], now: Optional[float] = None) -> bool:
        now = now if now is not None else time.time()
        return entry.get("expires_at", 0) <= now

    # ------------------------------------------------------------------ #
    def get(self, domain: str, route_key: str = "", touch: bool = True) -> Optional[Dict[str, Any]]:
        """Return a valid entry for ``(domain, route_key)`` or ``None``."""
        with self._lock:
            self._prune_locked()
            now = time.time()
            entry = self._cache.get(self.make_key(domain, route_key))
            if entry and not self._expired(entry, now):
                if touch:
                    entry["last_used"] = now
                return dict(entry)
            # fall back to a domain-level entry
            if route_key:
                entry = self._cache.get(self.make_key(domain, ""))
                if entry and not self._expired(entry, now):
                    if touch:
                        entry["last_used"] = now
                    return dict(entry)
            return None

    def cookie_header_for(self, domain: str, route_key: str = "") -> str:
        entry = self.get(domain, route_key)
        return entry.get("cookie_header", "") if entry else ""

    def user_agent_for(self, domain: str, route_key: str = "") -> str:
        entry = self.get(domain, route_key)
        return entry.get("user_agent", "") if entry else ""

    def cookies_for(self, domain: str, route_key: str = "") -> Dict[str, str]:
        entry = self.get(domain, route_key)
        return dict(entry.get("cookies", {})) if entry else {}

    # ------------------------------------------------------------------ #
    def set(
        self,
        domain: str,
        route_key: str = "",
        cookies: Union[Dict[str, str], List[Dict[str, Any]], None] = None,
        cookie_header: Optional[str] = None,
        user_agent: str = "",
        ttl: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Store a solved clearance cookie; writes the file atomically.

        The file is only rewritten when the solution differs from what is
        already cached (a "new" cookie), keeping disk churn minimal.
        """
        cookie_dict = cookies_to_dict(cookies)
        header = cookie_header if cookie_header is not None else build_cookie_header(cookie_dict)
        now = time.time()
        entry = {
            "cookies": cookie_dict,
            "cookie_header": header,
            "user_agent": user_agent or "",
            "created_at": now,
            "last_used": now,
            "expires_at": now + int(ttl if ttl is not None else self.ttl),
        }
        key = self.make_key(domain, route_key)
        with self._lock:
            existing = self._cache.get(key)
            is_new = not (
                existing
                and existing.get("cookie_header") == entry["cookie_header"]
                and existing.get("user_agent") == entry["user_agent"]
            )
            self._cache[key] = entry
            self._prune_locked()
            if is_new:
                self._save_locked()
        return dict(entry)

    def set_from_solution(
        self,
        domain: str,
        route_key: str,
        solution_cookies: Union[Dict[str, str], List[Dict[str, Any]], None],
        user_agent: str = "",
        ttl: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Convenience wrapper for a FlareSolverr ``solution`` payload."""
        return self.set(
            domain,
            route_key,
            cookies=solution_cookies,
            user_agent=user_agent,
            ttl=ttl,
        )

    # ------------------------------------------------------------------ #
    def clear(self) -> None:
        with self._lock:
            self._cache = {}
            self._save_locked()

    def invalidate(self, domain: str, route_key: str = "") -> None:
        """Remove cached clearance entry when a domain re-challenges."""
        with self._lock:
            removed = False
            for rk in (route_key, ""):
                if self._cache.pop(self.make_key(domain, rk), None) is not None:
                    removed = True
            if removed:
                self._save_locked()

    def __len__(self) -> int:
        with self._lock:
            self._prune_locked()
            return len(self._cache)

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            self._prune_locked()
            return {
                "entries": len(self._cache),
                "max_entries": self.max_entries,
                "ttl": self.ttl,
                "path": self.path,
                "domains": sorted({k.split("|", 1)[0] for k in self._cache}),
            }

    # ------------------------------------------------------------------ #
    def _prune_locked(self) -> None:
        now = time.time()
        expired = [k for k, v in self._cache.items() if self._expired(v, now)]
        for k in expired:
            self._cache.pop(k, None)
        if len(self._cache) > self.max_entries:
            ordered = sorted(
                self._cache.items(),
                key=lambda kv: kv[1].get("last_used", kv[1].get("created_at", 0)),
            )
            for k, _ in ordered[: len(self._cache) - self.max_entries]:
                self._cache.pop(k, None)

    def _load(self) -> None:
        try:
            if not self.path or not os.path.isfile(self.path):
                return
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            entries = data.get("entries", data) if isinstance(data, dict) else {}
            if isinstance(entries, dict):
                with self._lock:
                    for key, entry in entries.items():
                        if isinstance(entry, dict) and "expires_at" in entry:
                            self._cache[key] = entry
                    self._prune_locked()
        except Exception as exc:  # pragma: no cover - corrupt file
            self._log(f"[CF缓存] 加载失败: {exc}")

    def _save_locked(self) -> None:
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)) or ".", exist_ok=True)
            tmp = f"{self.path}.tmp"
            payload = {"version": 1, "entries": self._cache}
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            try:
                os.chmod(self.path, 0o600)
            except Exception:
                pass
        except Exception as exc:  # pragma: no cover
            self._log(f"[CF缓存] 保存失败: {exc}")
