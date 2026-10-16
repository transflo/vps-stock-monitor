"""Flask web application: REST API + SPA host for VPS Stock Monitor."""

import html
import hmac
import json
import os
import threading
import time
from ipaddress import ip_address, ip_network

from flask import (
    Flask,
    Response,
    jsonify,
    make_response,
    request,
    send_from_directory,
)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import safe_join

from core import StockMonitor
from proxy import (
    MODES,
    STRATEGIES,
    ProxyNode,
    parse_link,
    parse_links,
)

# Vue 前端构建产物目录
_DIST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'frontend', 'dist')

app = Flask(__name__, static_folder=None)   # 禁用默认 static，改用 SPA 服务

# [H5] 仅在显式信任反向代理时才启用 ProxyFix（否则伪造 X-Forwarded-For 可绕过锁定）
if os.getenv("TRUST_PROXY", "").lower() in ("1", "true", "yes"):
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

# [H3] 请求体大小上限，防止内存耗尽
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024

monitor = StockMonitor()

# ── 安全锁定配置 ────────────────────────────────────────────────────────────────
STARTUP_TIME     = time.time()
LOCKDOWN_DELAY   = int(os.getenv("LOCKDOWN_DELAY", 60))    # 宽限期（秒），默认 60 s
DISABLE_LOCKDOWN = os.getenv("DISABLE_LOCKDOWN", "").lower() in ("1", "true", "yes")

# RFC 1918 私有地址 + 回环 + IPv6 私有
_PRIVATE_NETS = [
    ip_network("127.0.0.0/8"),
    ip_network("10.0.0.0/8"),
    ip_network("172.16.0.0/12"),
    ip_network("192.168.0.0/16"),
    ip_network("::1/128"),
    ip_network("fc00::/7"),   # 涵盖 fd00::/8 (ULA)
]


def _is_private(ip_str: str) -> bool:
    """判断 IP 是否为内网/回环地址。"""
    try:
        ip = ip_address(ip_str.split("%")[0])  # 去掉 IPv6 zone-id
        return any(ip in net for net in _PRIVATE_NETS)
    except ValueError:
        return False


# ── [H2] 访问认证配置 ────────────────────────────────────────────────────────────
# 设置环境变量 ADMIN_PASSWORD 启用 HTTP Basic Auth；未设置则跳过认证（依赖内网锁定/Nginx）
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_USER     = os.getenv("ADMIN_USER", "admin")

# ── [H3] 配置字段白名单与长度限制 ───────────────────────────────────────────────
_ALLOWED_CONFIG_KEYS = frozenset({
    'frequency', 'telegrambot', 'chat_id', 'notice_type', 'wechat_key', 'custom_url',
    'deepseek_api_key', 'deepseek_base_url', 'deepseek_model',
})
# [H4] API 响应中需脱敏的字段（仅脱敏不在设置页面展示的字段，避免破坏编辑流程）
_SENSITIVE_KEYS = frozenset({'deepseek_api_key'})

_PROXY_CONFIG_KEYS = frozenset({
    'enabled', 'mode', 'strategy', 'allow_direct_fallback', 'cooldown_seconds',
    'failure_threshold', 'flaresolverr_url', 'flaresolverr_use_proxy',
})

_MAX_NAME_LEN = 100    # [L3] 监控项名称最大长度
_MAX_URL_LEN  = 2048   # [L3] URL 最大长度


def _mask_value(value: str) -> str:
    """脱敏字符串：短值全隐藏，长值保留首尾各3个字符。"""
    if not value:
        return value
    if len(value) <= 6:
        return '*' * len(value)
    return value[:3] + '***' + value[-3:]


def _is_masked_or_unchanged(submitted: str, current: str) -> bool:
    """判断提交值是否其实是脱敏值（应保留原值）。"""
    if not isinstance(submitted, str):
        return False
    if '***' in submitted:
        return True
    if current and submitted == _mask_value(str(current)):
        return True
    return False


def _validated_url(raw: str):
    """校验 URL，返回 (ok, error)。"""
    try:
        monitor.validate_stock_url(raw)
        return True, None
    except ValueError as e:
        return False, str(e)


# ────────────────────────────────────────────────────────────────────────────────

@app.before_request
def _enforce_intranet_only():
    """宽限期结束后，拒绝所有来自公网 IP 的请求。"""
    if DISABLE_LOCKDOWN:
        return
    if time.time() - STARTUP_TIME < LOCKDOWN_DELAY:
        return   # 仍在宽限期，放行
    client_ip = request.remote_addr or ""
    if not _is_private(client_ip):
        safe_ip = html.escape(client_ip)
        body = f"""<!DOCTYPE html>
<html lang="zh"><head><meta charset="UTF-8"><title>访问受限 403</title>
<style>
  *{{box-sizing:border-box;margin:0;padding:0}}
  body{{font-family:Arial,sans-serif;background:#f0f2f5;
        display:flex;align-items:center;justify-content:center;min-height:100vh}}
  .card{{background:#fff;border-radius:12px;padding:40px 48px;text-align:center;
          box-shadow:0 4px 32px rgba(0,0,0,.1);max-width:440px;width:90%}}
  .icon{{font-size:56px;margin-bottom:16px}}
  h1{{color:#f56c6c;font-size:22px;margin-bottom:12px}}
  p{{color:#606266;line-height:1.7;margin-bottom:8px}}
  .badge{{display:inline-block;background:#fef0f0;color:#f56c6c;
           border:1px solid #fde2e2;border-radius:4px;
           padding:2px 10px;font-family:monospace;font-size:13px}}
  .tip{{margin-top:20px;font-size:12px;color:#909399}}
</style></head><body>
<div class="card">
  <div class="icon">🔒</div>
  <h1>公网访问已关闭</h1>
  <p>系统启动超过 <b>{LOCKDOWN_DELAY}</b> 秒后已自动锁定，<br>仅允许通过 <b>内网地址</b> 访问本面板。</p>
  <p class="tip">您的 IP：<span class="badge">{safe_ip}</span></p>
  <p class="tip">如需重新开放，请设置环境变量 <code>DISABLE_LOCKDOWN=1</code> 后重启服务。</p>
</div>
</body></html>"""
        return make_response(body, 403)


@app.before_request
def _require_auth():
    """[H2] 若设置了 ADMIN_PASSWORD，则对所有接口启用 HTTP Basic Auth。"""
    if not ADMIN_PASSWORD:
        return  # 未设置密码，跳过认证（依赖内网锁定 / 外层 Nginx 认证）
    # 安全状态接口不需要认证（供前端倒计时轮询）
    if request.path == '/api/security/status':
        return
    auth = request.authorization
    if (auth and auth.username == ADMIN_USER
            and hmac.compare_digest(str(auth.password or ""), ADMIN_PASSWORD)):
        return  # 认证通过
    # 返回 401，触发浏览器原生 Basic Auth 对话框
    return make_response(
        "需要身份验证", 401,
        {'WWW-Authenticate': 'Basic realm="Stock Monitor"'}
    )


@app.before_request
def _require_csrf():
    """[H5] 对状态变更请求验证 CSRF header（跨域请求无法设置自定义 header）。"""
    if request.method in ('POST', 'PUT', 'DELETE', 'PATCH'):
        if request.headers.get('X-Requested-With') != 'XMLHttpRequest':
            return jsonify({"status": "error", "message": "CSRF 验证失败"}), 403


@app.after_request
def _add_security_headers(response):
    """[H6] 为所有响应添加安全头。"""
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
    # CSP: 仅允许本站脚本/样式/图片，禁止 eval/inline
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "img-src 'self' data: https:; "
        "font-src 'self' data: https://fonts.gstatic.com; "
        "connect-src 'self'"
    )
    return response


@app.errorhandler(404)
def _not_found(err):
    if request.path.startswith('/api/'):
        return jsonify({"status": "error", "message": "接口不存在"}), 404
    return err


@app.errorhandler(413)
def _too_large(err):
    return jsonify({"status": "error", "message": "请求体过大"}), 413


# ── 安全状态 ─────────────────────────────────────────────────────────────────────

@app.route('/api/security/status')
def security_status():
    """返回当前安全锁定状态，供前端倒计时使用。"""
    elapsed   = time.time() - STARTUP_TIME
    locked    = (not DISABLE_LOCKDOWN) and (elapsed >= LOCKDOWN_DELAY)
    remaining = max(0.0, LOCKDOWN_DELAY - elapsed)
    return jsonify({
        "locked":         locked,
        "disabled":       DISABLE_LOCKDOWN,
        "elapsed":        int(elapsed),
        "remaining":      round(remaining, 1),
        "lockdown_delay": LOCKDOWN_DELAY,
        "auth_enabled":   bool(ADMIN_PASSWORD),
    })


# ── 日志 ─────────────────────────────────────────────────────────────────────────

@app.route('/api/logs', methods=['GET', 'DELETE'])
def api_logs():
    """GET 返回监控日志（支持 ?since=<id> 增量拉取）；DELETE 清空日志。"""
    if request.method == 'DELETE':
        cleared = monitor.clear_logs()
        return jsonify({"status": "success", "message": f"已清空 {cleared} 条日志"})
    since = request.args.get('since', 0, type=int)
    entries = monitor.get_logs_since(since)
    return jsonify(entries)


# ── 配置 ─────────────────────────────────────────────────────────────────────────

@app.route('/api/config/export')
def config_export():
    """导出完整配置文件"""
    with monitor._config_lock:
        config_json = json.dumps(monitor.config, indent=2, ensure_ascii=False)
    return Response(
        config_json,
        mimetype='application/json',
        headers={'Content-Disposition': 'attachment; filename=stock-monitor-config.json'}
    )


@app.route('/api/config/import', methods=['POST'])
def config_import():
    """导入配置文件（支持文件上传或 JSON body）"""
    try:
        if 'file' in request.files:
            data = json.load(request.files['file'])
        else:
            data = request.get_json(silent=True)

        if not isinstance(data, dict):
            return jsonify({"status": "error", "message": "配置格式无效，必须为 JSON 对象"}), 400
        if 'config' not in data or not isinstance(data['config'], dict):
            return jsonify({"status": "error", "message": "缺少 config 段或格式错误"}), 400

        if not isinstance(data.get('stock'), dict):
            data['stock'] = {}
        if not isinstance(data.get('watch'), dict):
            data['watch'] = {}

        # [H1] 校验所有 URL
        for section in ('stock', 'watch'):
            for name, item in list(data[section].items()):
                if not isinstance(item, dict):
                    return jsonify({"status": "error",
                                    "message": f"{section}.{name} 格式错误"}), 400
                url = item.get('url')
                if not url:
                    return jsonify({"status": "error",
                                    "message": f"{section}.{name} 缺少 url"}), 400
                ok, err = _validated_url(str(url))
                if not ok:
                    return jsonify({"status": "error",
                                    "message": f"{section}.{name} URL 不合法: {err}"}), 400

        custom_url = data['config'].get('custom_url')
        if custom_url:
            ok, err = _validated_url(str(custom_url))
            if not ok:
                return jsonify({"status": "error",
                                "message": f"custom_url 不合法: {err}"}), 400

        # 保留 proxy 段（导入文件通常不含）
        if not isinstance(data.get('proxy'), dict):
            with monitor._config_lock:
                data['proxy'] = monitor.config.get('proxy', {})

        with monitor._config_lock:
            monitor.config = data
        monitor.save_config()
        monitor.reload()
        return jsonify({"status": "success", "message": "配置已导入并生效"})
    except json.JSONDecodeError:
        return jsonify({"status": "error", "message": "JSON 解析失败，请检查文件格式"}), 400
    except Exception as e:
        return jsonify({"status": "error", "message": f"导入失败: {e}"}), 500


@app.route('/api/config', methods=['GET', 'POST'])
def config():
    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({"status": "error", "message": "请求体必须为 JSON 对象"}), 400

        # [H3] 白名单过滤：只保留已知安全的字段，拒绝任意键注入
        clean = {k: v for k, v in data.items() if k in _ALLOWED_CONFIG_KEYS}

        # frequency 范围限制：10s ~ 86400s（1 天）
        if 'frequency' in clean:
            try:
                clean['frequency'] = max(10, min(86400, int(clean['frequency'])))
            except (TypeError, ValueError):
                return jsonify({"status": "error", "message": "frequency 必须为整数（10-86400）"}), 400

        # notice_type 枚举校验
        if 'notice_type' in clean and clean['notice_type'] not in ('telegram', 'wechat', 'custom'):
            return jsonify({"status": "error", "message": "notice_type 无效"}), 400

        # [H1] custom_url SSRF 校验
        if clean.get('custom_url'):
            ok, err = _validated_url(str(clean['custom_url']))
            if not ok:
                return jsonify({"status": "error", "message": f"custom_url 不合法: {err}"}), 400

        # [修复] 合并更新 + 脱敏值回传保护（含 *** 或等于掩码值时保留原密钥）
        with monitor._config_lock:
            current = monitor.config.setdefault('config', {})
            merged = {}
            for k, v in clean.items():
                cur = current.get(k, '')
                if isinstance(v, str) and _is_masked_or_unchanged(v, cur):
                    continue  # 保留原值
                merged[k] = v
            current.update(merged)
        monitor.save_config()
        monitor.reload()
        return jsonify({"status": "success", "message": "Config updated"})
    else:
        with monitor._config_lock:
            cfg = dict(monitor.config.get('config', {}))
        for k in _SENSITIVE_KEYS:
            if k in cfg:
                cfg[k] = _mask_value(str(cfg[k]))
        return jsonify(cfg)


# ── 库存监控项 ───────────────────────────────────────────────────────────────────

@app.route('/api/stocks/bulk', methods=['POST'])
def stocks_bulk():
    """批量添加监控项，接受 [{name, url}, ...] 列表"""
    items = request.get_json(silent=True)
    if not isinstance(items, list):
        return jsonify({"status": "error", "message": "请求体必须为数组"}), 400

    added   = []
    skipped = []
    failed  = []
    with monitor._config_lock:
        used_names = set(monitor.config['stock'].keys())

        for item in items:
            if not isinstance(item, dict):
                failed.append({"name": "", "reason": "条目格式错误"})
                continue
            name = str(item.get('name', '')).strip()
            url  = str(item.get('url',  '')).strip()

            # [L3] 基本校验与长度限制
            if not name or not url:
                failed.append({"name": name, "reason": "名称或 URL 为空"})
                continue
            if len(name) > _MAX_NAME_LEN:
                failed.append({"name": name, "reason": f"名称超过 {_MAX_NAME_LEN} 字符"})
                continue
            if len(url) > _MAX_URL_LEN:
                failed.append({"name": name, "reason": f"URL 超过 {_MAX_URL_LEN} 字符"})
                continue

            # [H1] SSRF 防护：校验 URL 安全性
            ok, err = _validated_url(url)
            if not ok:
                failed.append({"name": name, "reason": err})
                continue

            # ── 名称去重：同域名多个链接自动加后缀 ──
            final_name = name
            counter = 1
            while final_name in used_names:
                counter += 1
                final_name = f"{name}-{counter}"

            monitor.config['stock'][final_name] = {"url": url, "status": False}
            used_names.add(final_name)
            added.append(final_name)

    if added:
        monitor.save_config()

    return jsonify({
        "status":  "success",
        "added":   added,
        "skipped": skipped,
        "failed":  failed,
        "message": f"成功添加 {len(added)} 项，跳过 {len(skipped)} 项（已存在），失败 {len(failed)} 项"
    })


@app.route('/api/stocks', methods=['GET', 'POST', 'DELETE'])
def stocks():
    if request.method == 'POST':
        data       = request.get_json(silent=True) or {}
        stock_name = str(data.get('name', '')).strip()
        url        = str(data.get('url',  '')).strip()

        # 基本校验
        if not stock_name or not url:
            return jsonify({"status": "error", "message": "名称和链接不能为空"}), 400

        # [L3] 长度限制
        if len(stock_name) > _MAX_NAME_LEN:
            return jsonify({"status": "error", "message": f"名称长度不能超过 {_MAX_NAME_LEN} 字符"}), 400
        if len(url) > _MAX_URL_LEN:
            return jsonify({"status": "error", "message": f"URL 长度不能超过 {_MAX_URL_LEN} 字符"}), 400

        # [H1] SSRF 防护：校验 URL 安全性
        ok, err = _validated_url(url)
        if not ok:
            return jsonify({"status": "error", "message": f"URL 不合法: {err}"}), 400

        with monitor._config_lock:
            monitor.config['stock'][stock_name] = {"url": url, "status": False}
        monitor.save_config()
        return jsonify({"status": "success", "message": f"Stock '{stock_name}' added"})

    elif request.method == 'DELETE':
        stock_name = (request.get_json(silent=True) or {}).get('name', '')
        with monitor._config_lock:
            if stock_name in monitor.config['stock']:
                del monitor.config['stock'][stock_name]
                found = True
            else:
                found = False
        if found:
            monitor.save_config()
            return jsonify({"status": "success", "message": f"Stock '{stock_name}' deleted"})
        return jsonify({"status": "error", "message": f"Stock '{stock_name}' not found"}), 404

    else:
        with monitor._config_lock:
            stock_list = [
                {"name": name,
                 "url": details.get("url"),
                 "status": details.get("status", False)}
                for name, details in monitor.config['stock'].items()
            ]
        return jsonify(stock_list)


@app.route('/api/stocks/check', methods=['POST'])
def stocks_check():
    """立即检查单个库存项（body {name}）或全部库存项。"""
    data = request.get_json(silent=True) or {}
    name = str(data.get('name', '')).strip()

    results = {}
    if name:
        with monitor._config_lock:
            exists = name in monitor.config.get('stock', {})
        if not exists:
            return jsonify({"status": "error", "message": f"'{name}' 不存在"}), 404
        results[name] = monitor.check_stock_now(name)
    else:
        with monitor._config_lock:
            names = list(monitor.config.get('stock', {}).keys())
        for n in names:
            results[n] = monitor.check_stock_now(n)

    return jsonify({"status": "success", "results": results})


# ── 新品监控项 ───────────────────────────────────────────────────────────────────

@app.route('/api/watch', methods=['GET', 'POST', 'DELETE'])
def watch():
    """新品监控 CRUD"""
    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        name = str(data.get('name', '')).strip()
        url  = str(data.get('url',  '')).strip()

        if not name or not url:
            return jsonify({"status": "error", "message": "名称和链接不能为空"}), 400
        if len(name) > _MAX_NAME_LEN:
            return jsonify({"status": "error", "message": f"名称长度不能超过 {_MAX_NAME_LEN} 字符"}), 400
        if len(url) > _MAX_URL_LEN:
            return jsonify({"status": "error", "message": f"URL 长度不能超过 {_MAX_URL_LEN} 字符"}), 400

        ok, err = _validated_url(url)
        if not ok:
            return jsonify({"status": "error", "message": f"URL 不合法: {err}"}), 400

        with monitor._config_lock:
            monitor.config.setdefault('watch', {})
            if name in monitor.config['watch']:
                return jsonify({"status": "error", "message": f"'{name}' 已存在"}), 400

            monitor.config['watch'][name] = {
                "url": url,
                "known_products": {},
                "initialized": False,
                "last_check": None,
            }
        monitor.save_config()
        monitor.trigger_check_now()
        return jsonify({"status": "success", "message": f"新品监控 '{name}' 已添加，正在首次扫描"})

    elif request.method == 'DELETE':
        name = (request.get_json(silent=True) or {}).get('name', '')
        with monitor._config_lock:
            watch_map = monitor.config.get('watch', {})
            if name in watch_map:
                del watch_map[name]
                found = True
            else:
                found = False
        if found:
            monitor.save_config()
            return jsonify({"status": "success", "message": f"新品监控 '{name}' 已删除"})
        return jsonify({"status": "error", "message": f"'{name}' 不存在"}), 404

    else:  # GET
        with monitor._config_lock:
            watch_map = monitor.config.get('watch', {})
            result = []
            for name, item in watch_map.items():
                known = item.get('known_products') or {}
                result.append({
                    "name": name,
                    "url": item.get('url'),
                    "product_count": len(known),
                    "known_products": known,
                    "initialized": item.get('initialized', False),
                    "last_check": item.get('last_check'),
                })
        return jsonify(result)


@app.route('/api/watch/check', methods=['POST'])
def watch_check():
    """立即扫描单个新品监控项（body {name}）或全部，返回当前商品列表。"""
    data = request.get_json(silent=True) or {}
    name = str(data.get('name', '')).strip()

    results = {}
    if name:
        with monitor._config_lock:
            exists = name in monitor.config.get('watch', {})
        if not exists:
            return jsonify({"status": "error", "message": f"'{name}' 不存在"}), 404
        results[name] = monitor.scan_watch_item(name) or {}
    else:
        with monitor._config_lock:
            names = list(monitor.config.get('watch', {}).keys())
        for n in names:
            results[n] = monitor.scan_watch_item(n) or {}

    return jsonify({"status": "success", "results": results})


# ── 监控线程控制 ─────────────────────────────────────────────────────────────────

@app.route('/api/monitor/check-now', methods=['POST'])
def monitor_check_now():
    """立即唤醒监控线程执行一轮检测。"""
    monitor.trigger_check_now()
    return jsonify({"status": "success", "message": "已触发立即检测"})


# ── 代理池 ───────────────────────────────────────────────────────────────────────

@app.route('/api/proxy/status')
def proxy_status():
    with monitor._config_lock:
        cfg = dict(monitor.config.get('proxy', {}))
    pool_status = monitor.pool.get_status() if monitor.pool else None
    return jsonify({
        "status": "success",
        "config": {k: v for k, v in cfg.items() if k != 'nodes'},
        "node_count": len(cfg.get('nodes') or []),
        "pool": pool_status,
        "fetcher": monitor.fetcher.get_status() if monitor.fetcher else None,
    })


@app.route('/api/proxy/config', methods=['POST'])
def proxy_config():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "请求体必须为 JSON 对象"}), 400

    clean = {k: v for k, v in data.items() if k in _PROXY_CONFIG_KEYS}
    if 'mode' in clean and clean['mode'] not in MODES:
        return jsonify({"status": "error", "message": f"mode 无效，可选: {list(MODES)}"}), 400
    if 'strategy' in clean and clean['strategy'] not in STRATEGIES:
        return jsonify({"status": "error", "message": f"strategy 无效，可选: {list(STRATEGIES)}"}), 400
    if 'cooldown_seconds' in clean:
        try:
            clean['cooldown_seconds'] = max(0, int(clean['cooldown_seconds']))
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": "cooldown_seconds 必须为整数"}), 400
    if 'failure_threshold' in clean:
        try:
            clean['failure_threshold'] = max(1, int(clean['failure_threshold']))
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": "failure_threshold 必须为整数"}), 400
    for k in ('enabled', 'allow_direct_fallback', 'flaresolverr_use_proxy'):
        if k in clean:
            clean[k] = bool(clean[k])
    if clean.get('flaresolverr_url'):
        ok, err = _validated_url(str(clean['flaresolverr_url']))
        if not ok:
            return jsonify({"status": "error", "message": f"flaresolverr_url 不合法: {err}"}), 400

    with monitor._config_lock:
        monitor.config.setdefault('proxy', {}).update(clean)
    monitor.sync_proxy_runtime(restart_xray=True)
    monitor.save_config()
    return jsonify({"status": "success", "message": "代理配置已更新"})


@app.route('/api/proxy/nodes', methods=['GET', 'POST'])
def proxy_nodes():
    if request.method == 'POST':
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"status": "error", "message": "节点配置必须为 JSON 对象"}), 400
        try:
            node = monitor.add_proxy_node(data)
        except Exception as e:
            return jsonify({"status": "error", "message": f"节点解析失败: {e}"}), 400
        return jsonify({"status": "success", "message": "节点已添加", "node": node.to_dict()})

    nodes = monitor.pool.all_nodes() if monitor.pool else []
    return jsonify([n.to_dict() for n in nodes])


@app.route('/api/proxy/nodes/<node_id>', methods=['PUT', 'DELETE'])
def proxy_node_detail(node_id):
    if request.method == 'PUT':
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({"status": "error", "message": "节点配置必须为 JSON 对象"}), 400
        node = monitor.update_proxy_node(node_id, data)
        if node is None:
            return jsonify({"status": "error", "message": "节点不存在或数据无效"}), 404
        return jsonify({"status": "success", "message": "节点已更新", "node": node.to_dict()})

    removed = monitor.remove_proxy_node(node_id)
    if not removed:
        return jsonify({"status": "error", "message": "节点不存在"}), 404
    return jsonify({"status": "success", "message": "节点已删除"})


@app.route('/api/proxy/parse', methods=['POST'])
def proxy_parse():
    """解析分享链接 / 订阅（不保存），返回节点列表。"""
    data = request.get_json(silent=True) or {}
    text = data.get('text') or data.get('link') or data.get('links') or data.get('subscription') or ''
    if isinstance(text, list):
        text = '\n'.join(str(t) for t in text)
    text = str(text).strip()
    if not text:
        return jsonify({"status": "error", "message": "缺少链接内容"}), 400

    if '\n' not in text and '://' in text:
        try:
            node = parse_link(text, source='link')
            nodes = [node]
        except Exception as e:
            return jsonify({"status": "error", "message": f"解析失败: {e}"}), 400
    else:
        nodes = parse_links(text, source='subscription', dedupe=True)

    return jsonify({
        "status": "success",
        "count": len(nodes),
        "nodes": [n.to_manual() for n in nodes],
    })


@app.route('/api/proxy/nodes/import', methods=['POST'])
def proxy_nodes_import():
    """批量导入分享链接 / 订阅并保存。"""
    data = request.get_json(silent=True) or {}
    text = data.get('text') or data.get('links') or data.get('subscription') or ''
    if isinstance(text, list):
        text = '\n'.join(str(t) for t in text)
    text = str(text).strip()
    if not text:
        return jsonify({"status": "error", "message": "缺少链接内容"}), 400

    nodes = parse_links(text, source='subscription', dedupe=True)
    if not nodes:
        return jsonify({"status": "error", "message": "未解析出任何节点"}), 400

    added = 0
    with monitor._config_lock:
        lst = monitor.config.setdefault('proxy', {}).setdefault('nodes', [])
        existing = {nd.get('id') for nd in lst if isinstance(nd, dict)}
        for n in nodes:
            if n.id in existing:
                continue
            lst.append(n.to_dict())
            existing.add(n.id)
            added += 1
    monitor.sync_proxy_runtime()
    monitor.save_config()
    return jsonify({"status": "success", "message": f"已导入 {added} 个节点",
                    "count": added, "parsed": len(nodes)})


@app.route('/api/proxy/nodes/<node_id>/test', methods=['POST'])
def proxy_node_test(node_id):
    if monitor.pool is None:
        return jsonify({"status": "error", "message": "代理池未初始化"}), 500
    result = monitor.pool.test_node(node_id)
    return jsonify({"status": "success" if result.get('ok') else "error", "result": result})


@app.route('/api/proxy/test-all', methods=['POST'])
def proxy_test_all():
    if monitor.pool is None:
        return jsonify({"status": "error", "message": "代理池未初始化"}), 500
    results = monitor.pool.test_all_nodes()
    return jsonify({"status": "success", "results": results})


@app.route('/api/proxy/xray/restart', methods=['POST'])
def proxy_xray_restart():
    monitor.sync_proxy_runtime(restart_xray=True)
    xray_status = monitor.xray.get_status() if monitor.xray else None
    return jsonify({"status": "success", "message": "Xray 已重启", "xray": xray_status})


# ── 系统 / 存储 ──────────────────────────────────────────────────────────────────

@app.route('/api/system/storage')
def system_storage():
    return jsonify(monitor.get_storage_stats())


@app.route('/api/system/cleanup', methods=['POST'])
def system_cleanup():
    data = request.get_json(silent=True) or {}
    clear_logs = bool(data.get('clear_logs', False))
    clear_cf = bool(data.get('clear_cf_cache', False))
    removed = monitor.cleanup_storage(clear_logs=clear_logs, clear_cf_cache=clear_cf)
    return jsonify({"status": "success", "removed": removed,
                    "storage": monitor.get_storage_stats()})


# ── SPA 静态文件服务 ──────────────────────────────────────────────────────────────

@app.route('/')
def serve_index():
    """SPA 入口"""
    if os.path.isdir(_DIST_DIR):
        return send_from_directory(_DIST_DIR, 'index.html')
    return '<h1>Frontend not built</h1><p>Run <code>cd frontend && npm run build</code></p>', 404


@app.route('/<path:path>')
def serve_static(path):
    """优先服务静态文件，找不到则回退到 index.html（SPA 客户端路由）"""
    if path.startswith('api/'):
        return jsonify({"status": "error", "message": "接口不存在"}), 404
    if os.path.isdir(_DIST_DIR):
        safe_path = safe_join(_DIST_DIR, path)
        if safe_path and os.path.isfile(safe_path):
            return send_from_directory(_DIST_DIR, path)
        return send_from_directory(_DIST_DIR, 'index.html')
    return '', 404


if __name__ == '__main__':
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "5000"))

    if ADMIN_PASSWORD:
        print(f"[认证] HTTP Basic Auth 已启用，用户名: {ADMIN_USER}")
    else:
        print("[认证] 未设置 ADMIN_PASSWORD，访问控制仅依赖内网锁定 / 外层 Nginx")

    thread = threading.Thread(target=monitor.start_monitoring)
    thread.daemon = True  # 设置为后台线程，主线程退出时自动退出
    thread.start()
    app.run(debug=False, host=HOST, port=PORT)
