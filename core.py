import json
import time
import requests
from bs4 import BeautifulSoup
from datetime import datetime
import os
import random
import socket
from collections import deque
from ipaddress import ip_address, ip_network
from urllib.parse import urlparse, urljoin
import threading
import re

# ── [H1] SSRF 防护：禁止访问的私有 / 保留地址段 ──────────────────────────────
_ALLOWED_SCHEMES = {'http', 'https'}
_PRIVATE_NETS_SSRF = [
    ip_network("127.0.0.0/8"),       # 回环
    ip_network("10.0.0.0/8"),        # RFC 1918
    ip_network("172.16.0.0/12"),     # RFC 1918
    ip_network("192.168.0.0/16"),    # RFC 1918
    ip_network("169.254.0.0/16"),    # 链路本地 / 云元数据 (169.254.169.254)
    ip_network("0.0.0.0/8"),         # 保留
    ip_network("::1/128"),           # IPv6 回环
    ip_network("fc00::/7"),          # IPv6 私有 ULA
]


class StockMonitor:
    _dns_lock = threading.Lock()  # [H1] DNS pinning 线程安全锁

    def __init__(self, config_path='data/config.json'):
        self.config_path = config_path
        self.blocked_urls = set()  # 存储已经代理过的URL
        self.proxy_host = os.getenv("PROXY_HOST", None)  # 从环境变量读取

        # ── 日志缓冲 ─────────────────────────────────────────────────
        self.log_buffer = deque(maxlen=500)
        self._log_index = 0
        self._log_lock = threading.Lock()

        self.load_config()

    # ── 日志系统：同时输出到终端和内存缓冲 ────────────────────────────
    def log(self, *args):
        """替代 print()，同时写入内存日志缓冲供前端读取。"""
        msg = ' '.join(str(a) for a in args)
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with self._log_lock:
            self._log_index += 1
            entry = {
                'id': self._log_index,
                'time': ts,
                'message': msg,
            }
            self.log_buffer.append(entry)
        print(f"{ts}  {msg}")

    def get_logs_since(self, since_id=0):
        """返回 id > since_id 的所有日志条目列表。"""
        with self._log_lock:
            return [e for e in self.log_buffer if e['id'] > since_id]

    # ── [H1] SSRF 防护：URL 安全校验 ─────────────────────────────────────────
    def validate_stock_url(self, url: str) -> None:
        """校验监控 URL 的安全性，防止 SSRF 攻击。不合法则抛出 ValueError。"""
        try:
            parsed = urlparse(url.strip())
        except Exception:
            raise ValueError("URL 格式无效")

        if parsed.scheme not in _ALLOWED_SCHEMES:
            raise ValueError(f"不允许的协议 '{parsed.scheme}'，仅支持 http/https")

        hostname = parsed.hostname
        if not hostname:
            raise ValueError("URL 缺少主机名")

        # DNS 解析后检查是否指向私有/保留 IP（防止 SSRF 探测内网）
        try:
            ip_str = socket.gethostbyname(hostname)
            ip_obj = ip_address(ip_str)
            if any(ip_obj in net for net in _PRIVATE_NETS_SSRF):
                raise ValueError(f"不允许监控内网/本地地址: {hostname} ({ip_str})")
        except socket.gaierror:
            raise ValueError(f"无法解析域名: {hostname}")

    # ── [H1] DNS 固定：解析 → 校验 → 锁定 IP，防止 DNS 重绑定绕过 SSRF ──
    def _pin_dns(self, hostname: str):
        """解析 hostname → 校验 IP → 返回 IP。
        调用方需在 with _pin_dns(host) 内发起 HTTP 请求，
        期间 socket.getaddrinfo 被临时替换以确保始终使用已验证的 IP。
        """
        original = socket.getaddrinfo
        ip_str = socket.gethostbyname(hostname)
        ip_obj = ip_address(ip_str)
        if any(ip_obj in net for net in _PRIVATE_NETS_SSRF):
            raise ValueError(f"不允许监控内网/本地地址: {hostname} ({ip_str})")

        def _pinned(host, port, family=0, type=0, proto=0, flags=0):
            if host == hostname:
                return original(ip_str, port, family, type, proto, flags)
            return original(host, port, family, type, proto, flags)

        class _Guard:
            def __enter__(self_):
                self._dns_lock.acquire()
                socket.getaddrinfo = _pinned

            def __exit__(self_, *a):
                socket.getaddrinfo = original
                self._dns_lock.release()

        return _Guard()

    # 加载配置文件
    def load_config(self):
        # [M1] 目录权限限制：仅所有者可读写
        config_dir = os.path.dirname(self.config_path)
        if config_dir and not os.path.exists(config_dir):
            os.makedirs(config_dir, mode=0o700)

        if not os.path.exists(self.config_path):
            self.create_initial_config()

        with open(self.config_path, 'r') as f:
            self.config = json.load(f)
        self.frequency = int(self.config['config'].get('frequency', 300))
        # 确保 watch 键存在（兼容旧配置文件）
        if 'watch' not in self.config:
            self.config['watch'] = {}
        self.log("配置已加载")

    # 创建初始的配置文件
    def create_initial_config(self):
        default_config = {
            "config": {
                "frequency": 30,
                "telegrambot": "",
                "chat_id": "",
            },
            "stock": {}
        }
        with open(self.config_path, 'w') as f:
            json.dump(default_config, f, indent=4)
        # [M1] 限制文件权限：仅所有者可读写，保护 Token 等敏感信息
        try:
            os.chmod(self.config_path, 0o600)
        except Exception:
            pass
        self.log("配置文件已生成：", self.config_path)

    # 保存配置文件
    def save_config(self):
        with open(self.config_path, 'w') as f:
            json.dump(self.config, f, indent=4)
        # [M1] 保持文件权限限制
        try:
            os.chmod(self.config_path, 0o600)
        except Exception:
            pass
        self.log("配置已更新")

    # 检查商品库存状态
    def check_stock(self, url, alert_class="alert alert-danger error-heading"):

        # [H1] SSRF 防护：先校验 URL 结构，不合法直接跳过
        try:
            self.validate_stock_url(url)
        except ValueError as e:
            self.log(f"[安全] 跳过不合法的 URL {url}: {e}")
            return None

        hostname = urlparse(url).hostname

        headers = {
            'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
            'accept-language': 'zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6',
            'cache-control': 'max-age=0',
            'priority': 'u=0, i',
            'sec-ch-ua': '"Chromium";v="130", "Microsoft Edge";v="130", "Not?A_Brand";v="99"',
            'sec-ch-ua-mobile': '?0',
            'sec-ch-ua-platform': '"Windows"',
            'sec-fetch-dest': 'document',
            'sec-fetch-mode': 'navigate',
            'sec-fetch-site': 'cross-site',
            'sec-fetch-user': '?1',
            'upgrade-insecure-requests': '1',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0',
        }

        def fetch_flaresolverr(target_url):
            self.log(f"[代理] 通过 FlareSolverr 请求 {target_url}")
            fs_headers = {"Content-Type": "application/json"}
            data = {
                "cmd": "request.get",
                "url": target_url,
                "maxTimeout": 60000
            }
            # [M2] 设置超时，防止线程永久阻塞
            resp = requests.post(
                f'{self.proxy_host}/v1', headers=fs_headers, json=data, timeout=90
            )
            # [L2] 用 .get() 安全解析响应，避免 KeyError 导致的静默失败
            sol = resp.json().get('solution', {})
            page_content = sol.get('response', '')
            if not page_content:
                raise ValueError("FlareSolverr 返回了空响应")
            return resp, page_content

        try:
            if not self.proxy_host:
                # [M2] 设置超时；[H1] DNS 固定防止重绑定
                with self._pin_dns(hostname):
                    response = requests.get(url, headers=headers, timeout=15)
                self.log(f"[直连] {url} → {response.status_code}")
                if response.status_code == 403:
                    self.log(f"[错误] {url} 返回 403，需配置代理")
                    return None
                content = response.content

            else:
                if url in self.blocked_urls:
                    self.log(f'[代理] {url} 在屏蔽列表中，使用代理')
                    response, content = fetch_flaresolverr(url)
                    # 5% 的概率删除该 URL，定期重试直连
                    if random.random() < 0.05:
                        self.log(f"[代理] 概率重试：从屏蔽列表移除 {url}")
                        self.blocked_urls.remove(url)

                else:
                    # [M2] 设置超时；[H1] DNS 固定防止重绑定
                    with self._pin_dns(hostname):
                        response = requests.get(url, headers=headers, timeout=15)
                    if response.status_code == 403:
                        self.log(f'[直连] {url} 返回 403，切换代理')
                        response, content = fetch_flaresolverr(url)
                        if response.status_code == 200:
                            self.blocked_urls.add(url)
                    else:
                        # [M5] 修复：仅在直连成功时设置 content，
                        #       避免覆盖 fetch_flaresolverr 返回的字符串
                        content = response.content

                if response.status_code != 200:
                    self.log(f"[错误] {url} 代理请求失败，状态码 {response.status_code}")
                    return None

            # [M5] 修复 bytes/str 类型混用：统一转为字符串再处理
            #      直连路径 content 是 bytes；FlareSolverr 路径 content 是 str
            content_str = (
                content if isinstance(content, str)
                else content.decode('utf-8', errors='ignore')
            )

            soup = BeautifulSoup(content_str, 'html.parser')

            if '宝塔防火墙正在检查您的访问' in content_str:
                # todo: 绕过宝塔防火墙拦截
                self.log(f'[拦截] {url} 被宝塔防火墙拦截')
                return None

            # 首先检查是否有指定 class 的 div
            out_of_stock = soup.find('div', class_=alert_class)
            if out_of_stock:
                return False  # 缺货

            # 其次，检查页面中是否包含缺货关键词
            out_of_stock_keywords = ['out of stock', '缺货', 'sold out', 'no stock', '缺貨中']
            page_text = soup.get_text().lower()
            for keyword in out_of_stock_keywords:
                if keyword in page_text:
                    return False  # 缺货

            return True  # 有货

        except Exception as e:
            self.log(f"[异常] {url}: {e}")
            return None

    # 推送库存变更通知
    def send_message(self, message):
        notice_type = self.config['config'].get('notice_type', 'telegram')

        if notice_type == 'telegram':
            telegram_token = self.config['config'].get('telegrambot')
            chat_id = self.config['config'].get('chat_id')
            url = f"https://api.telegram.org/bot{telegram_token}/sendMessage"
            payload = {"chat_id": chat_id, "text": message}
            try:
                # [M2] 设置超时
                response = requests.get(url, params=payload, timeout=10)
                if response.status_code == 200:
                    self.log("[通知] Telegram 消息发送成功")
                else:
                    self.log(f"[通知] Telegram 发送失败: {response.status_code}")
            except Exception as e:
                self.log(f"[通知] Telegram 发送异常: {e}")

        elif notice_type == 'wechat':
            wechat_key = self.config['config'].get('wechat_key')
            if wechat_key:
                url = f"https://xizhi.qqoq.net/{wechat_key}.send"
                payload = {'title': '库存变更通知', 'content': message}
                try:
                    # [M2] 设置超时
                    response = requests.get(url, params=payload, timeout=10)
                    if response.status_code == 200:
                        self.log(f"[通知] 微信消息发送成功")
                    else:
                        self.log(f"[通知] 微信发送失败: {response.status_code}")
                except Exception as e:
                    self.log(f"[通知] 微信发送异常: {e}")
            else:
                self.log("[通知] 微信 KEY 未配置")

        elif notice_type == 'custom':
            custom_url = self.config['config'].get('custom_url')
            if custom_url:
                custom_url_with_message = custom_url.replace("{message}", message)
                try:
                    # [M2] 设置超时
                    response = requests.get(custom_url_with_message, timeout=10)
                    if response.status_code == 200:
                        self.log(f"[通知] 自定义通知发送成功")
                    else:
                        self.log(f"[通知] 自定义通知失败: {response.status_code}")
                except Exception as e:
                    self.log(f"[通知] 自定义通知异常: {e}")
            else:
                self.log("[通知] 自定义 URL 未配置")

    # 刷新配置文件中的库存状态
    def update_stock_status(self):
        has_change = False
        for name, item in self.config['stock'].items():
            url = item['url']
            last_status = item.get('status', False)

            current_status = self.check_stock(url)

            if current_status is not None and current_status != last_status:
                status_text = "有货" if current_status else "缺货"
                message = f"{name} 库存变动 {status_text}\n购买 {url}"
                self.send_message(message)
                self.config['stock'][name]['status'] = current_status
                has_change = True

            status_icon = "🟢" if current_status else ("🔴" if current_status is False else "⚪")
            status_label = "有货" if current_status else ("缺货" if current_status is False else "未知")
            self.log(f"[监控] {status_icon} {name}: {status_label}")

        if has_change:
            self.save_config()

    # ── WHMCS 新品监控 ────────────────────────────────────────────────────────

    def _extract_products_from_page(self, content_str, base_url):
        """从商品列表页提取所有子路径链接作为商品。

        规则：列表页 URL 为 A，则页面中 A/xxx 格式的链接视为独立商品。
        例：A = https://example.com/store/vps
            → https://example.com/store/vps/kvm-1g  ✓ 算商品
            → https://example.com/store/dedicated    ✗ 不算
            → https://example.com/about              ✗ 不算
        """
        soup = BeautifulSoup(content_str, 'html.parser')
        products = {}

        parsed_base = urlparse(base_url)
        base_path = parsed_base.path.rstrip('/')

        # 无意义链接文本黑名单（取到这些文本时跳过，改用 DOM 上下文或路径提取名称）
        _IGNORE_TEXTS = {
            'order', 'order now', 'buy', 'buy now', 'learn more', 'more',
            'view', 'details', 'get started', 'configure', 'select',
            '立即购买', '购买', '订购', '查看', '了解更多', '详情', '选择',
        }

        for link in soup.find_all('a', href=True):
            href = link['href']
            full_url = urljoin(base_url, href)
            parsed = urlparse(full_url)

            # 必须同域名
            if parsed.netloc != parsed_base.netloc:
                continue

            link_path = parsed.path.rstrip('/')

            # 核心规则：路径必须以 base_path/ 开头（即 A/xxx 格式）
            if not link_path.startswith(base_path + '/'):
                continue

            # 用相对子路径作为唯一标识（去掉查询参数和锚点）
            rel_path = link_path[len(base_path):]   # e.g. "/kvm-1g"
            if not rel_path or rel_path == '/':
                continue

            if rel_path in products:
                continue

            # ── 名称提取 ──
            # 优先：链接自身文本
            name = link.get_text(strip=True)
            if not name or len(name) > 200 or name.lower() in _IGNORE_TEXTS:
                # 次选：DOM 上下文（标题元素）
                name = self._find_product_name(link)
            if not name:
                # 兜底：从 URL 路径提取可读名称
                slug = rel_path.strip('/').split('/')[0]
                name = slug.replace('-', ' ').replace('_', ' ').strip().title()
            if not name:
                name = rel_path

            clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
            products[rel_path] = {
                'name': name,
                'url': clean_url,
            }

        # ── 诊断：0 个商品时输出调试信息 ──
        if not products:
            all_links = soup.find_all('a', href=True)
            self.log(f"[新品] ⚠️ 未检测到商品（页面 {len(content_str)} 字符，{len(all_links)} 个链接）")
            self.log(f"[新品] 匹配规则：子路径以 {base_path}/ 开头的链接")

            # 输出同域名链接样本供排查
            same_host = []
            for a in all_links:
                p = urlparse(urljoin(base_url, a['href']))
                if p.netloc == parsed_base.netloc:
                    same_host.append(p.path)
            if same_host:
                self.log(f"[新品] 同域名路径样本（前8条）：")
                for s in same_host[:8]:
                    self.log(f"[新品]   → {s}")

            if 'cloudflare' in content_str.lower() or 'cf-browser-verification' in content_str.lower():
                self.log(f"[新品] ⚠️ 页面疑似被 Cloudflare 拦截，建议配置 FlareSolverr 代理")
            if '宝塔防火墙' in content_str:
                self.log(f"[新品] ⚠️ 页面被宝塔防火墙拦截")

        return products

    def _find_product_name(self, link_element):
        """从订单按钮向上遍历 DOM，查找所属商品的名称。"""
        parent = link_element.parent
        for _ in range(10):
            if parent is None or parent.name in ('body', 'html', '[document]'):
                break

            # 查找标题元素
            for tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
                title_el = parent.find(tag)
                if title_el:
                    text = title_el.get_text(strip=True)
                    if text and len(text) < 200:
                        return text

            # 查找 class 包含 title/name/heading 的元素
            for el in parent.find_all(attrs={'class': True}):
                classes = ' '.join(el.get('class', []))
                if re.search(r'title|name|heading|header', classes, re.I):
                    text = el.get_text(strip=True)
                    if text and len(text) < 200:
                        return text

            parent = parent.parent

        return None

    def _fetch_page_content(self, url):
        """获取页面内容（支持 FlareSolverr 代理），返回字符串或 None。"""
        # [H1] SSRF 防护：请求前校验 URL
        try:
            self.validate_stock_url(url)
        except ValueError as e:
            self.log(f"[安全] 跳过不合法的 URL: {e}")
            return None

        hostname = urlparse(url).hostname
        headers = {
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9',
            'accept-language': 'zh-CN,zh;q=0.9,en;q=0.8',
        }
        try:
            if self.proxy_host and url in self.blocked_urls:
                fs_data = {"cmd": "request.get", "url": url, "maxTimeout": 60000}
                resp = requests.post(
                    f'{self.proxy_host}/v1',
                    headers={"Content-Type": "application/json"},
                    json=fs_data, timeout=90
                )
                return resp.json().get('solution', {}).get('response', '')

            # [H1] DNS 固定防止重绑定攻击
            with self._pin_dns(hostname):
                resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code == 403 and self.proxy_host:
                self.log(f"[新品] 直连 403，切换代理")
                fs_data = {"cmd": "request.get", "url": url, "maxTimeout": 60000}
                resp = requests.post(
                    f'{self.proxy_host}/v1',
                    headers={"Content-Type": "application/json"},
                    json=fs_data, timeout=90
                )
                self.blocked_urls.add(url)
                return resp.json().get('solution', {}).get('response', '')
            elif resp.status_code != 200:
                self.log(f"[新品] 请求失败: HTTP {resp.status_code}")
                return None
            else:
                return resp.content.decode('utf-8', errors='ignore')
        except ValueError as e:
            self.log(f"[安全] {e}")
            return None
        except Exception as e:
            self.log(f"[新品] 请求异常: {e}")
            return None

    def update_watch_list(self):
        """检查新品监控列表，发现新商品时发送通知。"""
        watch = self.config.get('watch', {})
        if not watch:
            return

        has_change = False
        for wname, item in watch.items():
            url = item['url']
            known = item.get('known_products', {})
            initialized = item.get('initialized', False)

            self.log(f"[新品] 检查 {wname}: {url}")

            try:
                self.validate_stock_url(url)
            except ValueError as e:
                self.log(f"[安全] 跳过不合法的 URL: {e}")
                continue

            content_str = self._fetch_page_content(url)
            if not content_str:
                continue

            current_products = self._extract_products_from_page(content_str, url)
            self.log(f"[新品] {wname} 页面包含 {len(current_products)} 个商品")

            if not initialized:
                self.log(f"[新品] {wname} 首次扫描，记录 {len(current_products)} 个已有商品")
                item['known_products'] = current_products
                item['initialized'] = True
                has_change = True
            else:
                new_products = {k: v for k, v in current_products.items() if k not in known}
                if new_products:
                    self.log(f"[新品] 🎉 {wname} 发现 {len(new_products)} 个新商品！")
                    for key, info in new_products.items():
                        display = info['name']
                        self.log(f"[新品]   └─ {display}: {info['url']}")

                    msg_lines = [f"🆕 {wname} 发现新商品上架！"]
                    for key, info in new_products.items():
                        msg_lines.append(f"• {info['name']}\n  {info['url']}")
                    self.send_message('\n'.join(msg_lines))

                    known.update(new_products)
                    item['known_products'] = known
                    has_change = True
                else:
                    self.log(f"[新品] {wname} 无新商品")

            item['last_check'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            has_change = True

        if has_change:
            self.save_config()

    # 监控主循环
    def start_monitoring(self):
        self.log("🚀 开始库存监控...")
        while True:
            stock_count = len(self.config.get('stock', {}))
            watch_count = len(self.config.get('watch', {}))
            self.log(f"── 开始新一轮检测（{stock_count} 个库存监控，{watch_count} 个新品监控）──")
            try:
                self.update_stock_status()
                self.update_watch_list()
            except Exception as e:
                self.log(f'[异常] 监控循环错误: {e}')
            self.log(f"── 检测完毕，{self.frequency} 秒后再次检测 ──")
            time.sleep(self.frequency)

    # 外部重载配置方法
    def reload(self):
        self.log("重新加载配置...")
        self.load_config()


# 示例运行
if __name__ == "__main__":
    monitor = StockMonitor()
    monitor.start_monitoring()
