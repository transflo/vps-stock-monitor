"""Xray-core execution engine.

Generates an Xray ``config.json`` that exposes one local ``mixed`` inbound per
enabled, executable node and routes each inbound to its matching outbound.

Design notes
------------
* The Xray binary is located from (in order): an explicit path, the ``XRAY_BIN``
  environment variable, ``shutil.which("xray")`` and ``/usr/local/bin/xray``.
* Logging is configured with ``loglevel: "warning"`` and ``access``/``error``
  set to ``"none"`` so Xray never writes log files to disk.  Anything Xray emits
  on stderr is captured into a bounded in-memory deque (200 lines) for the UI.
* When the binary is unavailable the manager degrades gracefully: callers
  (:mod:`proxy.pool`) fall back to direct ``requests`` for socks/http nodes and
  report the status cleanly via :meth:`get_status`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from collections import deque
from typing import Any, Deque, Dict, Iterable, List, Optional

from .models import ProxyNode

DEFAULT_BASE_PORT = 20000
DEFAULT_BIND_HOST = "127.0.0.1"
DOCKER_BIND_HOST = "0.0.0.0"
_STDERR_MAXLEN = 200
_STDOUT_MAXLEN = 200


def locate_xray_binary(configured: Optional[str] = None) -> Optional[str]:
    """Find the xray executable using the documented search order."""
    candidates = [
        configured,
        os.getenv("XRAY_BIN"),
        shutil.which("xray"),
        "/usr/local/bin/xray",
    ]
    for cand in candidates:
        if not cand:
            continue
        cand = os.path.expanduser(str(cand))
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


class XrayManager:
    """Manage an Xray-core subprocess and its generated configuration."""

    def __init__(
        self,
        base_port: int = DEFAULT_BASE_PORT,
        bind_host: Optional[str] = None,
        data_dir: str = "data/xray",
        config_path: Optional[str] = None,
        xray_bin: Optional[str] = None,
        logger=None,
    ) -> None:
        self.data_dir = data_dir
        self.config_path = config_path or os.path.join(data_dir, "config.json")
        self.base_port = int(base_port)
        self._bind_host_override = bind_host
        self.binary = locate_xray_binary(xray_bin)
        self._logger = logger

        self.proc: Optional[subprocess.Popen] = None
        self.stderr_lines: Deque[str] = deque(maxlen=_STDERR_MAXLEN)
        self.stdout_lines: Deque[str] = deque(maxlen=_STDOUT_MAXLEN)
        self._node_ports: Dict[str, int] = {}
        self._lock = threading.RLock()
        self._started_at: Optional[float] = None
        self._last_error: str = ""
        self._readers: List[threading.Thread] = []

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    def _log(self, *args) -> None:
        if self._logger:
            try:
                self._logger(*args)
            except Exception:
                pass

    @property
    def bind_host(self) -> str:
        """Inbound listen address.

        Defaults to ``127.0.0.1``; when ``FLARESOLVERR_PROXY_HOST`` is set (i.e.
        running under docker-compose with a flaresolverr sidecar) it becomes
        ``0.0.0.0`` so the flaresolverr container can reach ``http://app:<port>``.
        """
        if self._bind_host_override:
            return self._bind_host_override
        if os.getenv("FLARESOLVERR_PROXY_HOST"):
            return DOCKER_BIND_HOST
        return DEFAULT_BIND_HOST

    @property
    def available(self) -> bool:
        return bool(self.binary)

    def is_running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def port_for(self, node_id: str) -> Optional[int]:
        return self._node_ports.get(node_id)

    def inbound_url(self, node_id: str) -> Optional[str]:
        """Local ``http://`` proxy URL of the mixed inbound for a node."""
        port = self._node_ports.get(node_id)
        if not port:
            return None
        return f"http://127.0.0.1:{port}"

    def flaresolverr_inbound_url(self, node_id: str) -> Optional[str]:
        """Proxy URL reachable from the FlareSolverr container (or local host)."""
        port = self._node_ports.get(node_id)
        if not port:
            return None
        host = os.getenv("FLARESOLVERR_PROXY_HOST", "").strip() or "127.0.0.1"
        return f"http://{host}:{port}"

    # ------------------------------------------------------------------ #
    # config generation
    # ------------------------------------------------------------------ #
    def generate_config(self, nodes: Iterable[ProxyNode]) -> Dict[str, Any]:
        """Build the Xray config dict and (re)assign per-node ports."""
        executable = [n for n in nodes if n.enabled and n.executable]
        executable.sort(key=lambda n: (n.priority, n.id))

        self._node_ports = {}
        inbounds: List[Dict[str, Any]] = []
        outbounds: List[Dict[str, Any]] = []
        rules: List[Dict[str, Any]] = []

        for i, node in enumerate(executable):
            port = self.base_port + i
            self._node_ports[node.id] = port
            tag_in = f"in-{node.id}"
            tag_out = f"out-{node.id}"
            inbounds.append({
                "tag": tag_in,
                "listen": self.bind_host,
                "port": port,
                "protocol": "mixed",
                "settings": {"auth": "noauth", "udp": True},
                "sniffing": {
                    "enabled": True,
                    "destOverride": ["http", "tls", "quic"],
                },
            })
            outbounds.append(node.to_xray_outbound(tag_out))
            rules.append({
                "type": "field",
                "inboundTag": [tag_in],
                "outboundTag": tag_out,
            })

        outbounds.append({
            "tag": "direct",
            "protocol": "freedom",
            "settings": {"domainStrategy": "UseIP"},
        })
        outbounds.append({"tag": "block", "protocol": "blackhole"})

        return {
            "log": {"loglevel": "warning", "access": "none", "error": "none"},
            "inbounds": inbounds,
            "outbounds": outbounds,
            "routing": {"domainStrategy": "AsIs", "rules": rules},
        }

    def write_config(self, config: Dict[str, Any]) -> str:
        os.makedirs(os.path.dirname(os.path.abspath(self.config_path)) or ".", exist_ok=True)
        tmp = f"{self.config_path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.config_path)
        return self.config_path

    # ------------------------------------------------------------------ #
    # process lifecycle
    # ------------------------------------------------------------------ #
    def start(self, nodes: Iterable[ProxyNode]) -> bool:
        """Generate the config and launch Xray.  Returns True on success."""
        with self._lock:
            self.stop()
            if not self.binary:
                self._last_error = (
                    "未找到 xray 可执行文件（可通过 XRAY_BIN 环境变量或配置文件指定）"
                )
                self._log(f"[Xray] {self._last_error}")
                return False

            config = self.generate_config(nodes)
            try:
                self.write_config(config)
            except Exception as exc:  # pragma: no cover - IO failure
                self._last_error = f"写入配置失败: {exc}"
                self._log(f"[Xray] {self._last_error}")
                return False

            try:
                self.proc = subprocess.Popen(
                    [self.binary, "-c", self.config_path],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1,
                    cwd=self.data_dir if os.path.isdir(self.data_dir) else None,
                )
            except Exception as exc:
                self._last_error = f"启动 xray 失败: {exc}"
                self._log(f"[Xray] {self._last_error}")
                self.proc = None
                return False

            self._started_at = time.time()
            self._last_error = ""
            self.stderr_lines.clear()
            self.stdout_lines.clear()
            self._spawn_reader(self.proc.stderr, self.stderr_lines, "stderr")
            self._spawn_reader(self.proc.stdout, self.stdout_lines, "stdout")

            # give it a moment to fail fast on a bad config
            time.sleep(0.4)
            if self.proc.poll() is not None:
                combined = list(self.stderr_lines) + list(self.stdout_lines)
                self._last_error = (
                    f"xray 启动后立即退出 (code={self.proc.returncode}): "
                    + (combined[-1] if combined else "")
                )
                self._log(f"[Xray] {self._last_error}")
                return False

            self._log(
                f"[Xray] 已启动 pid={self.proc.pid} "
                f"inbounds={len(config['inbounds'])} bind={self.bind_host}"
            )
            return True

    def restart(self, nodes: Iterable[ProxyNode]) -> bool:
        return self.start(nodes)

    def _spawn_reader(self, stream, buffer: Deque[str], label: str) -> None:
        if stream is None:
            return

        def _run():
            try:
                for line in iter(stream.readline, ""):
                    if not line:
                        break
                    buffer.append(line.rstrip("\n"))
            except Exception:
                pass
            finally:
                try:
                    stream.close()
                except Exception:
                    pass

        thread = threading.Thread(target=_run, name=f"xray-{label}", daemon=True)
        thread.start()
        self._readers.append(thread)

    def stop(self, timeout: float = 5.0) -> None:
        with self._lock:
            proc = self.proc
            self.proc = None
            if proc is None:
                return
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=timeout)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        try:
                            proc.wait(timeout=2)
                        except Exception:
                            pass
            except Exception:
                pass
            finally:
                for stream in (proc.stdout, proc.stderr):
                    try:
                        if stream:
                            stream.close()
                    except Exception:
                        pass

    # ------------------------------------------------------------------ #
    # status
    # ------------------------------------------------------------------ #
    def get_status(self) -> Dict[str, Any]:
        running = self.is_running()
        status: Dict[str, Any] = {
            "available": self.available,
            "binary": self.binary,
            "running": running,
            "pid": self.proc.pid if running and self.proc else None,
            "config_path": os.path.abspath(self.config_path),
            "bind_host": self.bind_host,
            "base_port": self.base_port,
            "ports": dict(self._node_ports),
            "uptime": (time.time() - self._started_at) if (running and self._started_at) else 0,
            "last_error": self._last_error,
            "stderr_tail": (list(self.stderr_lines) + list(self.stdout_lines))[-20:],
        }
        if not self.available:
            status["message"] = (
                "未安装 xray 二进制，vless/vmess/trojan/ss 节点无法执行；"
                "socks/http 节点将直接通过 requests 使用。"
            )
        elif not running:
            status["message"] = "xray 未运行"
        else:
            status["message"] = "xray 运行中"
        return status

    def tail_stderr(self, lines: int = 20) -> List[str]:
        return list(self.stderr_lines)[-lines:]
