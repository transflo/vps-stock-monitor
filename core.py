"""Core monitoring engine for VPS Stock Monitor.

Responsibilities
----------------
* Thread-safe, atomically-persisted JSON configuration.
* SSRF-safe URL validation (IPv4 + IPv6 + redirect hops).
* WHMCS stock / new-product scraping with proxy-pool + FlareSolverr support.
* Bounded, low-footprint long-term storage (logs, known products, caches).

The proxy / Xray / FlareSolverr plumbing lives in the ``proxy`` package and is
wired up here through :meth:`StockMonitor.sync_proxy_runtime`.
"""

from __future__ import annotations

import json
import os
import re
import socket
import threading
import time
from collections import deque
from datetime import datetime
from ipaddress import ip_address, ip_network
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from proxy import (
    MODES,
    STRATEGIES,
    CfClearanceCache,
    Fetcher,
    ProxyNode,
    ProxyPool,
    XrayManager,
    create_stack,
)

# ── [H1] SSRF 防护：禁止访问的私有 / 保留地址段（IPv4 + IPv6）───────────────
_ALLOWED_SCHEMES = {'http', 'https'}
_PRIVATE_NETS_SSRF = [
    ip_network("127.0.0.0/8"),       # 回环
    ip_network("10.0.0.0/8"),        # RFC 1918
    ip_network("172.16.0.0/12"),     # RFC 1918
    ip_network("192.168.0.0/16"),    # RFC 1918
    ip_network("169.254.0.0/16"),    # 链路本地 / 云元数据 (169.254.169.254)
    ip_network("0.0.0.0/8"),         # 保留
    ip_network("100.64.0.0/10"),     # CGNAT (RFC 6598)
    ip_network("::1/128"),           # IPv6 回环
    ip_network("fc00::/7"),          # IPv6 私有 ULA
    ip_network("fe80::/10"),         # IPv6 链路本地
    ip_network("::ffff:0:0/96"),     # IPv4 映射的 IPv6
]

#: 缺货关键词（大小写不敏感，命中即视为缺货）
_OUT_OF_STOCK_KEYWORDS = [
    'out of stock', '缺货', '缺貨', '缺貨中', '缺货中', 'sold out', 'no stock',
    '售罄', '售完', '已售完', '已售罄', 'currently out of stock',
    'temporarily out of stock', 'unavailable',
]

#: 无意义链接文本黑名单（取到这些文本时改用 DOM 上下文 / 路径提取名称）
_IGNORE_TEXTS = {
    'order', 'order now', 'buy', 'buy now', 'learn more', 'more',
    'view', 'details', 'get started', 'configure', 'select', 'add to cart',
    '立即购买', '立即購買', '购买', '購買', '订购', '訂購',
    '立即订购', '立即訂購', '加入购物车', '加入購物車',
    '查看', '了解更多', '详情', '选择',
}

_MAX_LOG_LEN = 500
_MAX_KNOWN_PRODUCTS = 500
_MAX_LOG_BUFFER = 500
_MAX_NAME_LEN = 200

#: 单品卡片容器：class 含这些词（但非复数列表容器）时视为单品卡片
_PRODUCT_CARD_WORDS = {'product', 'package', 'plan', 'card', 'item'}
_PRODUCT_CARD_PLURAL = {'products', 'packages', 'plans', 'rows', 'row', 'items', 'cards'}

_DEFAULT_CONFIG_SECTION = {
    'frequency': 300,
    'telegrambot': '',
    'chat_id': '',
    'notice_type': 'telegram',
    'wechat_key': '',
    'custom_url': '',
    'deepseek_api_key': '',
    'deepseek_base_url': '',
    'deepseek_model': '',
}


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on', 'y')


def _as_int(value: Any, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


class StockMonitor:
    """Thread-safe stock / new-product monitor with proxy-pool support."""

    def __init__(self, config_path: str = 'data/config.json'):
        self.config_path = config_path

        # ── 线程安全 ─────────────────────────────────────────────────
        self._config_lock = threading.RLock()
        self._proxy_lock = threading.RLock()
        self._log_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()

        # ── 日志缓冲 ─────────────────────────────────────────────────
        self.log_buffer: deque = deque(maxlen=_MAX_LOG_BUFFER)
        self._log_index = 0

        # ── 存储上限 ─────────────────────────────────────────────────
        self.max_known_products = _MAX_KNOWN_PRODUCTS

        # ── 代理运行时（由 sync_proxy_runtime 装配）────────────────────
        self.xray: Optional[XrayManager] = None
        self.pool: Optional[ProxyPool] = None
        self.cf_cache: Optional[CfClearanceCache] = None
        self.fetcher: Optional[Fetcher] = None

        self.load_config()
        self._init_proxy_stack()

    # ── 日志系统：同时输出到终端和内存缓冲 ────────────────────────────
    def log(self, *args):
        """替代 print()，同时写入内存日志缓冲供前端读取。"""
        msg = ' '.join(str(a) for a in args)
        if len(msg) > _MAX_LOG_LEN:               # [存储] 单条日志上限 500 字符
            msg = msg[: _MAX_LOG_LEN - 3] + '...'
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with self._log_lock:
            self._log_index += 1
            entry = {'id': self._log_index, 'time': ts, 'message': msg}
            self.log_buffer.append(entry)
        try:
            print(f"{ts}  {msg}")
        except Exception:
            pass

    def get_logs_since(self, since_id: int = 0) -> List[Dict[str, Any]]:
        """返回 id > since_id 的所有日志条目列表。"""
        with self._log_lock:
            return [e for e in self.log_buffer if e['id'] > since_id]

    def clear_logs(self) -> int:
        with self._log_lock:
            n = len(self.log_buffer)
            self.log_buffer.clear()
        return n

    # ── [H1] SSRF 防护：URL 安全校验（IPv4 + IPv6）─────────────────────────
    def validate_stock_url(self, url: str) -> None:
        """校验监控 URL 的安全性，防止 SSRF 攻击。不合法则抛出 ValueError。"""
        try:
            parsed = urlparse((url or '').strip())
        except Exception:
            raise ValueError("URL 格式无效")

        if parsed.scheme not in _ALLOWED_SCHEMES:
            raise ValueError(f"不允许的协议 '{parsed.scheme}'，仅支持 http/https")

        hostname = parsed.hostname
        if not hostname:
            raise ValueError("URL 缺少主机名")

        # DNS 解析后检查每一个返回的 IP（含 IPv4 映射的 IPv6）
        try:
            infos = socket.getaddrinfo(hostname, None)
        except socket.gaierror:
            raise ValueError(f"无法解析域名: {hostname}")
        except Exception as exc:
            raise ValueError(f"域名解析失败: {hostname} ({exc})")

        if not infos:
            raise ValueError(f"无法解析域名: {hostname}")

        for info in infos:
            try:
                ip_str = str(info[4][0]).split('%')[0]  # 去掉 IPv6 zone-id
            except Exception:
                continue
            try:
                ip_obj = ip_address(ip_str)
            except ValueError:
                continue

            candidates = [ip_obj]
            mapped = getattr(ip_obj, 'ipv4_mapped', None)
            if mapped is not None:
                candidates.append(mapped)

            for cand in candidates:
                if (any(cand in net for net in _PRIVATE_NETS_SSRF)
                        or cand.is_private or cand.is_loopback or cand.is_link_local
                        or cand.is_multicast or cand.is_reserved or cand.is_unspecified):
                    raise ValueError(f"不允许监控内网/本地地址: {hostname} ({ip_str})")

    # ── 配置加载 / 保存 ──────────────────────────────────────────────────
    def _default_config(self) -> Dict[str, Any]:
        return {
            'config': dict(_DEFAULT_CONFIG_SECTION),
            'stock': {},
            'watch': {},
            'proxy': self._default_proxy_config(),
        }

    def _default_proxy_config(self) -> Dict[str, Any]:
        return {
            'enabled': True,
            'mode': 'direct_first',
            'strategy': 'failover',
            'allow_direct_fallback': True,
            'cooldown_seconds': 300,
            'failure_threshold': 3,
            'flaresolverr_url': os.getenv("PROXY_HOST", "") or "",
            'flaresolverr_use_proxy': True,
            'nodes': [],
        }

    def load_config(self):
        config_dir = os.path.dirname(os.path.abspath(self.config_path))
        if config_dir and not os.path.exists(config_dir):
            os.makedirs(config_dir, mode=0o700, exist_ok=True)

        if not os.path.exists(self.config_path):
            self.create_initial_config()

        data = None
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception as e:
            self.log(f"[配置] 读取失败，使用默认配置: {e}")
            data = None

        if not isinstance(data, dict):
            data = self._default_config()

        # ── 归一化各段，坏类型绝不崩溃 ──
        cfg = data.get('config')
        if not isinstance(cfg, dict):
            cfg = {}
        for k, v in _DEFAULT_CONFIG_SECTION.items():
            if k not in cfg:
                cfg[k] = v
        data['config'] = cfg

        for section in ('stock', 'watch', 'proxy'):
            if not isinstance(data.get(section), dict):
                data[section] = {}

        # ── proxy 段默认值与类型修正 ──
        proxy = data['proxy']
        nodes = proxy.get('nodes')
        if not isinstance(nodes, list):
            nodes = []
            proxy['nodes'] = nodes
        default_mode = 'direct_first' if not nodes else 'failover'
        proxy.setdefault('enabled', True)
        proxy.setdefault('mode', default_mode)
        proxy.setdefault('strategy', 'failover')
        proxy.setdefault('allow_direct_fallback', True)
        proxy.setdefault('cooldown_seconds', 300)
        proxy.setdefault('failure_threshold', 3)
        proxy.setdefault('flaresolverr_url', os.getenv("PROXY_HOST", "") or "")
        proxy.setdefault('flaresolverr_use_proxy', True)

        proxy['enabled'] = _as_bool(proxy.get('enabled'), True)
        proxy['allow_direct_fallback'] = _as_bool(proxy.get('allow_direct_fallback'), True)
        proxy['flaresolverr_use_proxy'] = _as_bool(proxy.get('flaresolverr_use_proxy'), True)
        if proxy.get('mode') not in MODES:
            proxy['mode'] = default_mode if default_mode in MODES else 'failover'
        if proxy.get('strategy') not in STRATEGIES:
            proxy['strategy'] = 'failover'
        proxy['cooldown_seconds'] = max(0, _as_int(proxy.get('cooldown_seconds'), 300))
        proxy['failure_threshold'] = max(1, _as_int(proxy.get('failure_threshold'), 3))
        if not isinstance(proxy.get('flaresolverr_url'), str):
            proxy['flaresolverr_url'] = str(proxy.get('flaresolverr_url') or '')

        self.config = data
        self.frequency = max(10, _as_int(cfg.get('frequency'), 300))
        self.log("配置已加载")

    # 创建初始的配置文件
    def create_initial_config(self):
        config_dir = os.path.dirname(os.path.abspath(self.config_path))
        if config_dir and not os.path.exists(config_dir):
            os.makedirs(config_dir, mode=0o700, exist_ok=True)
        default_config = self._default_config()
        tmp = f"{self.config_path}.tmp"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(default_config, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.config_path)
        try:
            os.chmod(self.config_path, 0o600)
        except Exception:
            pass
        self.log("配置文件已生成：", self.config_path)

    # 保存配置文件（原子写入）
    def save_config(self):
        with self._config_lock:
            config_dir = os.path.dirname(os.path.abspath(self.config_path))
            if config_dir and not os.path.exists(config_dir):
                os.makedirs(config_dir, mode=0o700, exist_ok=True)
            tmp = f"{self.config_path}.tmp"
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.config_path)
            try:
                os.chmod(self.config_path, 0o600)
            except Exception:
                pass
        self.log("配置已更新")

    # ── 代理 / Xray / FlareSolverr 集成 ────────────────────────────────────
    def _init_proxy_stack(self):
        """按配置装配 XrayManager / ProxyPool / CfClearanceCache / Fetcher。"""
        data_dir = os.path.dirname(os.path.abspath(self.config_path)) or 'data'
        with self._config_lock:
            proxy_cfg = dict(self.config.get('proxy') or {})
        stack = create_stack(
            config={
                'nodes': [],
                'strategy': proxy_cfg.get('strategy', 'failover'),
                'mode': proxy_cfg.get('mode', 'failover'),
                'allow_direct_fallback': proxy_cfg.get('allow_direct_fallback', True),
                'cooldown_seconds': proxy_cfg.get('cooldown_seconds', 300),
                'failure_threshold': proxy_cfg.get('failure_threshold', 3),
                'flaresolverr_url': proxy_cfg.get('flaresolverr_url'),
                'flaresolverr_use_proxy': proxy_cfg.get('flaresolverr_use_proxy', True),
                'pool_path': os.path.join(data_dir, 'proxies.json'),
                'cf_cache_path': os.path.join(data_dir, 'cf_cache.json'),
            },
            logger=self.log,
            data_dir=data_dir,
        )
        self.pool: ProxyPool = stack['pool']
        self.xray: XrayManager = stack['xray']
        self.cf_cache: CfClearanceCache = stack['cache']
        self.fetcher: Fetcher = stack['fetcher']
        self.sync_proxy_runtime()

    def sync_proxy_runtime(self, restart_xray: bool = False):
        """将 ``self.config['proxy']`` 同步到 pool / fetcher / xray 运行时。"""
        with self._config_lock:
            cfg = self.config.setdefault('proxy', {})
            pool = self.pool
            if pool is not None:
                if cfg.get('strategy') in STRATEGIES:
                    pool.strategy = cfg['strategy']
                if cfg.get('mode') in MODES:
                    pool.mode = cfg['mode']
                pool.allow_direct_fallback = _as_bool(cfg.get('allow_direct_fallback'), True)
                pool.cooldown_seconds = max(0, _as_int(cfg.get('cooldown_seconds'), 300))
                pool.failure_threshold = max(1, _as_int(cfg.get('failure_threshold'), 3))

                # 从配置重建节点注册表（保留已有节点的运行时健康状态）
                old_nodes = dict(pool.nodes)
                cfg_nodes = cfg.get('nodes') or []
                rebuilt: Dict[str, ProxyNode] = {}
                for nd in cfg_nodes:
                    try:
                        node = nd if isinstance(nd, ProxyNode) else ProxyNode.from_dict(nd)
                        prev = old_nodes.get(node.id)
                        if prev is not None and (
                            prev.protocol == node.protocol
                            and prev.address == node.address
                            and prev.port == node.port
                        ):
                            node.status = prev.status
                            node.latency_ms = prev.latency_ms
                            node.exit_ip = prev.exit_ip
                            node.success_count = prev.success_count
                            node.fail_count = prev.fail_count
                            node.consecutive_failures = prev.consecutive_failures
                            node.last_check = prev.last_check
                            node.last_error = prev.last_error
                            node.cooldown_until = prev.cooldown_until
                        rebuilt[node.id] = node
                    except Exception:
                        continue
                pool.nodes = rebuilt
                # 序列化回配置（保证 id / 字段一致）
                cfg['nodes'] = [n.to_dict() for n in pool.all_nodes()]

            if self.fetcher is not None:
                self.fetcher.flaresolverr_url = (
                    cfg.get('flaresolverr_url') or os.getenv("FLARESOLVERR_URL")
                    or os.getenv("PROXY_HOST") or None
                )
                self.fetcher.flaresolverr_use_proxy = _as_bool(
                    cfg.get('flaresolverr_use_proxy'), True)
                self.fetcher.allow_direct_fallback = _as_bool(
                    cfg.get('allow_direct_fallback'), True)

            # ── Xray 生命周期 ──
            if self.pool is not None and self.xray is not None:
                enabled_executable = [
                    n for n in self.pool.all_nodes() if n.enabled and n.executable
                ]
                if _as_bool(cfg.get('enabled'), True) and enabled_executable:
                    if restart_xray or not self.xray.is_running():
                        self.pool.start_xray()
                else:
                    self.pool.stop_xray()

    # ── 代理节点 CRUD（供 Web API 调用）────────────────────────────────────
    def add_proxy_node(self, data: Any) -> ProxyNode:
        node = data if isinstance(data, ProxyNode) else ProxyNode.from_manual(data)
        with self._config_lock:
            self.config.setdefault('proxy', {}).setdefault('nodes', []).append(node.to_dict())
        self.sync_proxy_runtime()
        self.save_config()
        return node

    def update_proxy_node(self, node_id: str, data: Dict[str, Any]) -> Optional[ProxyNode]:
        with self._config_lock:
            nodes = self.config.setdefault('proxy', {}).setdefault('nodes', [])
            idx = None
            for i, nd in enumerate(nodes):
                if isinstance(nd, dict) and nd.get('id') == node_id:
                    idx = i
                    break
            if idx is None:
                return None
            merged = dict(nodes[idx])
            merged.update(data or {})
            merged['id'] = node_id
            try:
                node = ProxyNode.from_manual(merged)
            except Exception:
                return None
            nodes[idx] = node.to_dict()
        self.sync_proxy_runtime()
        self.save_config()
        return node

    def remove_proxy_node(self, node_id: str) -> bool:
        with self._config_lock:
            nodes = self.config.setdefault('proxy', {}).setdefault('nodes', [])
            new_nodes = [n for n in nodes if not (isinstance(n, dict) and n.get('id') == node_id)]
            if len(new_nodes) == len(nodes):
                return False
            self.config['proxy']['nodes'] = new_nodes
        self.sync_proxy_runtime()
        self.save_config()
        return True

    # ── 库存检查 ────────────────────────────────────────────────────────────
    def check_stock(self, url: str, alert_class: str = "alert alert-danger error-heading"):
        # [H1] SSRF 防护：先校验 URL，不合法直接跳过
        try:
            self.validate_stock_url(url)
        except ValueError as e:
            self.log(f"[安全] 跳过不合法的 URL {url}: {e}")
            return None

        if self.fetcher is None:
            self.log("[错误] 抓取器未初始化")
            return None

        res = self.fetcher.fetch(url, validate_url_fn=self.validate_stock_url)
        if (not res.ok) or res.status_code >= 400 or not res.text:
            detail = res.error or f"HTTP {res.status_code}"
            self.log(f"[错误] {url} 请求失败: {detail}")
            return None

        try:
            content_str = res.text
            soup = BeautifulSoup(content_str, 'html.parser')

            if '宝塔防火墙正在检查您的访问' in content_str:
                self.log(f'[拦截] {url} 被宝塔防火墙拦截')
                return None

            # 1) 显式缺货提示块
            if soup.find('div', class_=alert_class) or soup.select_one('.alert-danger.error-heading'):
                return False

            final_url = res.url or url
            final_parsed = urlparse(final_url)
            orig_parsed = urlparse(url)
            qs = parse_qs(final_parsed.query)
            action = (qs.get('a') or [''])[0]

            # 2) 重定向语义判断
            if final_parsed.path.rstrip('/').endswith('/cart.php') or final_parsed.path.rstrip('/') == 'cart.php':
                if action in ('confproduct', 'view', 'add'):
                    # 加入购物车成功且无错误提示 => 有货
                    if not soup.select_one('.error-heading'):
                        return True
                else:
                    # 重定向到裸 /cart.php => 不可购买
                    return False
            else:
                # 原始 URL 比最终 URL 更深（/store/cat/item -> /store/cat）=> 缺货
                orig_path = orig_parsed.path.rstrip('/')
                final_path = final_parsed.path.rstrip('/')
                if orig_path and final_path and orig_path != final_path \
                        and orig_path.startswith(final_path + '/'):
                    return False

            # 3) 缺货关键词
            page_text = soup.get_text().lower()
            for keyword in _OUT_OF_STOCK_KEYWORDS:
                if keyword.lower() in page_text:
                    return False

            # 4) 无配置表单时，检查数量标记是否全部为 0
            if not soup.select_one('#frmConfigureProduct'):
                qty_els = soup.select('.qty, .package-qty')
                if qty_els:
                    all_zero = True
                    for el in qty_els:
                        text = re.sub(r'\s+', ' ', el.get_text(' ', strip=True)).lower()
                        is_zero = bool(re.search(r'(^|\D)0(\D|$)', text))
                        says_avail = ('available' in text) or ('可用' in text)
                        if not (is_zero and says_avail):
                            all_zero = False
                            break
                    if all_zero:
                        return False

            return True
        except Exception as e:
            self.log(f"[异常] {url}: {e}")
            return None

    # 推送库存变更通知
    def send_message(self, message: str):
        with self._config_lock:
            cfg = dict(self.config.get('config') or {})
        notice_type = cfg.get('notice_type', 'telegram')

        if notice_type == 'telegram':
            telegram_token = cfg.get('telegrambot')
            chat_id = cfg.get('chat_id')
            if not telegram_token or not chat_id:
                self.log("[通知] Telegram 未配置")
                return
            url = f"https://api.telegram.org/bot{telegram_token}/sendMessage"
            payload = {"chat_id": chat_id, "text": message}
            try:
                response = requests.get(url, params=payload, timeout=10)
                if response.status_code == 200:
                    self.log("[通知] Telegram 消息发送成功")
                else:
                    self.log(f"[通知] Telegram 发送失败: {response.status_code}")
            except Exception as e:
                self.log(f"[通知] Telegram 发送异常: {e}")

        elif notice_type == 'wechat':
            wechat_key = cfg.get('wechat_key')
            if wechat_key:
                url = f"https://xizhi.qqoq.net/{wechat_key}.send"
                payload = {'title': '库存变更通知', 'content': message}
                try:
                    response = requests.get(url, params=payload, timeout=10)
                    if response.status_code == 200:
                        self.log("[通知] 微信消息发送成功")
                    else:
                        self.log(f"[通知] 微信发送失败: {response.status_code}")
                except Exception as e:
                    self.log(f"[通知] 微信发送异常: {e}")
            else:
                self.log("[通知] 微信 KEY 未配置")

        elif notice_type == 'custom':
            custom_url = cfg.get('custom_url')
            if custom_url:
                # [H1] SSRF 防护：自定义通知 URL 也必须校验
                try:
                    self.validate_stock_url(custom_url)
                except ValueError as e:
                    self.log(f"[安全] 自定义通知 URL 不合法，已跳过: {e}")
                    return
                custom_url_with_message = custom_url.replace(
                    "{message}", quote(str(message)))
                try:
                    response = requests.get(custom_url_with_message, timeout=10)
                    if response.status_code == 200:
                        self.log("[通知] 自定义通知发送成功")
                    else:
                        self.log(f"[通知] 自定义通知失败: {response.status_code}")
                except Exception as e:
                    self.log(f"[通知] 自定义通知异常: {e}")
            else:
                self.log("[通知] 自定义 URL 未配置")

    # 刷新配置文件中的库存状态
    def update_stock_status(self):
        has_change = False
        with self._config_lock:
            stock_items = list(self.config.get('stock', {}).items())
        for name, item in stock_items:
            url = item.get('url')
            if not url:
                continue
            last_status = item.get('status', False)
            current_status = self.check_stock(url)

            if current_status is not None and current_status != last_status:
                status_text = "有货" if current_status else "缺货"
                message = f"{name} 库存变动 {status_text}\n购买 {url}"
                self.send_message(message)
                with self._config_lock:
                    self.config['stock'][name]['status'] = current_status
                has_change = True

            status_icon = "🟢" if current_status else ("🔴" if current_status is False else "⚪")
            status_label = "有货" if current_status else ("缺货" if current_status is False else "未知")
            self.log(f"[监控] {status_icon} {name}: {status_label}")

        if has_change:
            self.save_config()

    def check_stock_now(self, name: str) -> Optional[bool]:
        """立即检查单个库存项，返回状态并持久化。"""
        with self._config_lock:
            item = self.config.get('stock', {}).get(name)
            if not item:
                return None
            url = item.get('url')
        status = self.check_stock(url)
        if status is not None:
            with self._config_lock:
                if name in self.config.get('stock', {}):
                    self.config['stock'][name]['status'] = status
            self.save_config()
        return status

    # ── WHMCS 新品监控 ────────────────────────────────────────────────────
    @staticmethod
    def _effective_store_path(parsed_url) -> str:
        """返回用于子路径匹配的“有效店铺路径”。

        ``/index.php?rp=/store/sg-lite/sg-lite-500m`` 这类 URL 的有效路径是
        ``rp`` 参数的值，而不是 ``/index.php``。
        """
        qs = parse_qs(parsed_url.query)
        if 'rp' in qs and qs['rp']:
            return qs['rp'][0].rstrip('/')
        return parsed_url.path.rstrip('/')

    def _is_product_card(self, el) -> bool:
        """判断元素是否为单个商品卡片容器（而非复数列表容器）。"""
        if el is None or not getattr(el, 'name', None):
            return False
        el_id = el.get('id') or ''
        if re.fullmatch(r'product\d+', el_id):
            return True
        for cls in (el.get('class') or []):
            cls = cls.lower()
            if cls in _PRODUCT_CARD_PLURAL:
                continue
            if cls in _PRODUCT_CARD_WORDS:
                return True
            parts = re.split(r'[-_]+', cls)
            if any(p in _PRODUCT_CARD_WORDS for p in parts) \
                    and not any(p in _PRODUCT_CARD_PLURAL for p in parts):
                return True
        return False

    @staticmethod
    def _clean_name(text: str) -> Optional[str]:
        if not text:
            return None
        text = re.sub(r'\s+', ' ', text).strip()
        if not text or len(text) > _MAX_NAME_LEN:
            return None
        if text.lower() in _IGNORE_TEXTS:
            return None
        return text

    def _name_in_container(self, container) -> Optional[str]:
        """在商品卡片（或其父容器）内按优先级查找商品名。"""
        if container is None:
            return None

        # 1) id 匹配 product\d*-name | title | name
        el = container.find(id=re.compile(r'product\d*-name|title|name', re.I))
        if el is not None:
            name = self._clean_name(el.get_text(' ', strip=True))
            if name:
                return name

        # 2) h1..h6
        for tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            el = container.find(tag)
            if el is not None:
                name = self._clean_name(el.get_text(' ', strip=True))
                if name:
                    return name

        # 3) class 匹配 product-title|package-title|product-name|title|name|heading
        for el in container.find_all(attrs={'class': True}):
            classes = ' '.join(el.get('class') or [])
            if re.search(r'qty|price', classes, re.I):
                continue
            if re.search(r'product-title|package-title|product-name|title|name|heading',
                         classes, re.I):
                name = self._clean_name(el.get_text(' ', strip=True))
                if name:
                    return name

        # 4) <header> 内，剔除 .qty / .badge
        header = container.find('header')
        if header is not None:
            clone = BeautifulSoup(str(header), 'html.parser')
            for bad in clone.select('.qty, .badge'):
                bad.decompose()
            name = self._clean_name(clone.get_text(' ', strip=True))
            if name:
                return name

        return None

    def _find_product_name(self, link_element) -> Optional[str]:
        """从订单按钮向上遍历 DOM，查找所属商品的名称。

        一旦判定父级为单品卡片就停止上溯，避免泄漏到相邻商品卡片。
        """
        parent = link_element.parent
        for _ in range(12):
            if parent is None or getattr(parent, 'name', None) in ('body', 'html', '[document]'):
                break
            name = self._name_in_container(parent)
            if name:
                return name
            if self._is_product_card(parent):
                break  # 单品卡片内未找到名称 -> 不再向上泄漏
            parent = parent.parent
        return None

    def _product_name_for_link(self, link, rel_path: str) -> str:
        """为订单链接解析商品名（优先卡片容器，其次链接文本，最后路径 slug）。"""
        classes = [c.lower() for c in (link.get('class') or [])]
        is_button = any(c == 'btn' or c.startswith('btn-') for c in classes)

        if is_button:
            name = self._find_product_name(link)
            if not name:
                name = link.get_text(strip=True)
        else:
            name = link.get_text(strip=True)
            if not name or len(name) > _MAX_NAME_LEN or name.lower() in _IGNORE_TEXTS:
                name = self._find_product_name(link)

        name = self._clean_name(name) if name else None
        if not name:
            slug = rel_path.strip('/').split('/')[0]
            name = slug.replace('-', ' ').replace('_', ' ').strip().title()
        if not name:
            name = rel_path
        return name

    def _extract_products_from_page(self, content_str: str, base_url: str) -> Dict[str, Dict[str, str]]:
        """从商品列表页提取所有子路径链接作为商品。

        规则：列表页 URL 为 A，则页面中 A/xxx 格式的链接视为独立商品。
        例：A = https://example.com/store/vps
            → https://example.com/store/vps/kvm-1g  ✓ 算商品
            → https://example.com/store/dedicated    ✗ 不算
        """
        soup = BeautifulSoup(content_str, 'html.parser')
        products: Dict[str, Dict[str, str]] = {}

        parsed_base = urlparse(base_url)
        base_path = self._effective_store_path(parsed_base)

        for link in soup.find_all('a', href=True):
            href = link['href']
            full_url = urljoin(base_url, href)
            parsed = urlparse(full_url)

            # 必须同域名
            if parsed.netloc != parsed_base.netloc:
                continue

            qs = parse_qs(parsed.query)
            via_rp = 'rp' in qs and bool(qs['rp'])
            link_path = self._effective_store_path(parsed)

            # 核心规则：路径必须以 base_path/ 开头（即 A/xxx 格式）
            if not link_path.startswith(base_path + '/'):
                continue

            rel_path = link_path[len(base_path):]   # e.g. "/kvm-1g"
            if not rel_path or rel_path == '/':
                continue
            if rel_path in products:
                continue

            name = self._product_name_for_link(link, rel_path)

            if via_rp:
                clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}?rp={link_path}"
            else:
                clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

            products[rel_path] = {'name': name, 'url': clean_url}

        # ── 兜底：若无子路径商品，尝试 cart.php?a=add&pid=<id> 链接 ──
        if not products:
            for link in soup.find_all('a', href=True):
                href = link['href']
                full_url = urljoin(base_url, href)
                parsed = urlparse(full_url)
                if parsed.netloc != parsed_base.netloc:
                    continue
                qs = parse_qs(parsed.query)
                if not parsed.path.rstrip('/').endswith('cart.php'):
                    continue
                if (qs.get('a') or [''])[0] != 'add':
                    continue
                pid = (qs.get('pid') or [''])[0]
                if not pid:
                    continue
                key = f"/pid-{pid}"
                if key in products:
                    continue
                name = self._product_name_for_link(link, key)
                products[key] = {
                    'name': name,
                    'url': full_url.split('#')[0],
                }

        # ── 诊断：0 个商品时输出调试信息 ──
        if not products:
            all_links = soup.find_all('a', href=True)
            self.log(f"[新品] ⚠️ 未检测到商品（页面 {len(content_str)} 字符，{len(all_links)} 个链接）")
            self.log(f"[新品] 匹配规则：子路径以 {base_path}/ 开头的链接")

            same_host = []
            for a in all_links:
                p = urlparse(urljoin(base_url, a['href']))
                if p.netloc == parsed_base.netloc:
                    same_host.append(p.path)
            if same_host:
                self.log("[新品] 同域名路径样本（前8条）：")
                for s in same_host[:8]:
                    self.log(f"[新品]   → {s}")

            low = content_str.lower()
            if 'cloudflare' in low or 'cf-browser-verification' in low:
                self.log("[新品] ⚠️ 页面疑似被 Cloudflare 拦截，建议配置 FlareSolverr 代理")
            if '宝塔防火墙' in content_str:
                self.log("[新品] ⚠️ 页面被宝塔防火墙拦截")

        return products

    def _fetch_page_content(self, url: str) -> Optional[str]:
        """获取页面内容（支持代理池 / FlareSolverr），返回字符串或 None。"""
        try:
            self.validate_stock_url(url)
        except ValueError as e:
            self.log(f"[安全] 跳过不合法的 URL: {e}")
            return None

        if self.fetcher is None:
            return None

        res = self.fetcher.fetch(url, validate_url_fn=self.validate_stock_url)
        if (not res.ok) or not res.text:
            detail = res.error or f"HTTP {res.status_code}"
            self.log(f"[新品] 请求失败: {detail}")
            return None
        return res.text

    def scan_watch_item(self, name: str) -> Optional[Dict[str, Dict[str, str]]]:
        """立即扫描单个新品监控项并返回当前商品列表。"""
        with self._config_lock:
            item = self.config.get('watch', {}).get(name)
            if not item:
                return None
            url = item.get('url')
        content_str = self._fetch_page_content(url)
        if not content_str:
            return {}
        return self._extract_products_from_page(content_str, url)

    def update_watch_list(self):
        """检查新品监控列表，发现新商品时发送通知。

        仅在 ``initialized`` 变化或发现新商品时写盘；``last_check`` 只更新内存，
        避免每次循环都重写配置文件（长期存储优化）。
        """
        with self._config_lock:
            watch_items = list(self.config.get('watch', {}).items())
        if not watch_items:
            return

        has_change = False
        for wname, item in watch_items:
            url = item.get('url')
            if not url:
                continue
            known = item.get('known_products') or {}
            initialized = item.get('initialized', False)

            self.log(f"[新品] 检查 {wname}: {url}")

            try:
                self.validate_stock_url(url)
            except ValueError as e:
                self.log(f"[安全] 跳过不合法的 URL: {e}")
                continue

            content_str = self._fetch_page_content(url)
            if not content_str:
                item['last_check'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                continue

            current_products = self._extract_products_from_page(content_str, url)
            self.log(f"[新品] {wname} 页面包含 {len(current_products)} 个商品")

            if not initialized:
                self.log(f"[新品] {wname} 首次扫描，记录 {len(current_products)} 个已有商品")
                if len(current_products) > self.max_known_products:
                    current_products = dict(list(current_products.items())[-self.max_known_products:])
                item['known_products'] = current_products
                item['initialized'] = True
                has_change = True
            else:
                new_products = {k: v for k, v in current_products.items() if k not in known}
                if new_products:
                    self.log(f"[新品] 🎉 {wname} 发现 {len(new_products)} 个新商品！")
                    for key, info in new_products.items():
                        self.log(f"[新品]   └─ {info['name']}: {info['url']}")

                    msg_lines = [f"🆕 {wname} 发现新商品上架！"]
                    for key, info in new_products.items():
                        msg_lines.append(f"• {info['name']}\n  {info['url']}")
                    self.send_message('\n'.join(msg_lines))

                    known.update(new_products)
                    # 上限裁剪（保留最新记录）
                    if len(known) > self.max_known_products:
                        known = dict(list(known.items())[-self.max_known_products:])
                    item['known_products'] = known
                    has_change = True
                else:
                    self.log(f"[新品] {wname} 无新商品")

            # last_check 只更新内存，不触发写盘
            item['last_check'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        if has_change:
            self.save_config()

    # ── 监控主循环 ─────────────────────────────────────────────────────────
    def start_monitoring(self):
        self.log("🚀 开始库存监控...")
        while not self._stop_event.is_set():
            stock_count = len(self.config.get('stock', {}))
            watch_count = len(self.config.get('watch', {}))
            self.log(f"── 开始新一轮检测（{stock_count} 个库存监控，{watch_count} 个新品监控）──")
            try:
                self.update_stock_status()
                self.update_watch_list()
            except Exception as e:
                self.log(f'[异常] 监控循环错误: {e}')
            self.log(f"── 检测完毕，{self.frequency} 秒后再次检测 ──")
            # 可被 reload() / trigger_check_now() 立即唤醒
            self._wake_event.wait(timeout=self.frequency)
            self._wake_event.clear()

    def stop_monitoring(self):
        self._stop_event.set()
        self._wake_event.set()

    def trigger_check_now(self) -> bool:
        """立即唤醒监控线程执行一轮检测。"""
        self._wake_event.set()
        return True

    # 外部重载配置方法
    def reload(self):
        self.log("重新加载配置...")
        self.load_config()
        self.sync_proxy_runtime()
        self._wake_event.set()

    # ── 长期存储管理 ───────────────────────────────────────────────────────
    def get_storage_stats(self) -> Dict[str, Any]:
        with self._config_lock:
            cfg_bytes = os.path.getsize(self.config_path) if os.path.exists(self.config_path) else 0
            stock_count = len(self.config.get('stock', {}))
            watch = self.config.get('watch', {})
            watch_count = len(watch)
            known_total = sum(len(i.get('known_products') or {}) for i in watch.values())
            proxy_nodes = len(self.config.get('proxy', {}).get('nodes') or [])

        data_dir = os.path.dirname(os.path.abspath(self.config_path)) or 'data'
        data_bytes = 0
        file_count = 0
        if os.path.isdir(data_dir):
            for root, _dirs, files in os.walk(data_dir):
                for fn in files:
                    try:
                        data_bytes += os.path.getsize(os.path.join(root, fn))
                        file_count += 1
                    except OSError:
                        pass

        with self._log_lock:
            log_entries = len(self.log_buffer)

        return {
            'config_path': os.path.abspath(self.config_path),
            'config_bytes': cfg_bytes,
            'data_dir': os.path.abspath(data_dir),
            'data_dir_bytes': data_bytes,
            'data_dir_files': file_count,
            'log_entries': log_entries,
            'log_maxlen': self.log_buffer.maxlen,
            'stock_count': stock_count,
            'watch_count': watch_count,
            'known_products_total': known_total,
            'max_known_products': self.max_known_products,
            'proxy_nodes': proxy_nodes,
            'cf_cache': self.cf_cache.stats() if self.cf_cache else None,
            'xray': self.xray.get_status() if self.xray else None,
        }

    def cleanup_storage(self, clear_logs: bool = False, clear_cf_cache: bool = False) -> Dict[str, Any]:
        removed: Dict[str, Any] = {}
        if clear_logs:
            removed['log_entries'] = self.clear_logs()
        if clear_cf_cache and self.cf_cache is not None:
            try:
                removed['cf_entries'] = len(self.cf_cache)
                self.cf_cache.clear()
            except Exception:
                pass

        trimmed = 0
        with self._config_lock:
            for item in self.config.get('watch', {}).values():
                kp = item.get('known_products') or {}
                if len(kp) > self.max_known_products:
                    keep = dict(list(kp.items())[-self.max_known_products:])
                    item['known_products'] = keep
                    trimmed += len(kp) - len(keep)
        if trimmed:
            removed['known_products_trimmed'] = trimmed
            self.save_config()

        self.log(f"[存储] 清理完成: {removed}")
        return removed


# 示例运行
if __name__ == "__main__":
    monitor = StockMonitor()
    monitor.start_monitoring()
