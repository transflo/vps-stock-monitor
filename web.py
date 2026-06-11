from flask import Flask, request, jsonify, render_template, make_response, Response, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import safe_join
from core import StockMonitor
import json
import threading
import time
import os
from ipaddress import ip_address, ip_network

# Vue 前端构建产物目录
_DIST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'frontend', 'dist')

app = Flask(__name__, static_folder=None)   # 禁用默认 static，改用 SPA 服务
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)  # [H5] 信任 nginx 反向代理传来的 X-Forwarded-For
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
_MAX_NAME_LEN = 100    # [L3] 监控项名称最大长度
_MAX_URL_LEN  = 2048   # [L3] URL 最大长度

def _mask_value(value: str) -> str:
    """脱敏字符串：短值全隐藏，长值保留首尾各3个字符。"""
    if not value:
        return value
    if len(value) <= 6:
        return '*' * len(value)
    return value[:3] + '***' + value[-3:]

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
        html = f"""<!DOCTYPE html>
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
  <p class="tip">您的 IP：<span class="badge">{client_ip}</span></p>
  <p class="tip">如需重新开放，请设置环境变量 <code>DISABLE_LOCKDOWN=1</code> 后重启服务。</p>
</div>
</body></html>"""
        return make_response(html, 403)


@app.before_request
def _require_auth():
    """[H2] 若设置了 ADMIN_PASSWORD，则对所有接口启用 HTTP Basic Auth。"""
    if not ADMIN_PASSWORD:
        return  # 未设置密码，跳过认证（依赖内网锁定 / 外层 Nginx 认证）
    # 安全状态接口不需要认证（供前端倒计时轮询）
    if request.path == '/api/security/status':
        return
    auth = request.authorization
    if auth and auth.username == ADMIN_USER and auth.password == ADMIN_PASSWORD:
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
        "font-src 'self' https://fonts.gstatic.com; "
        "connect-src 'self'"
    )
    return response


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
    })


@app.route('/api/logs')
def api_logs():
    """返回监控日志，支持增量拉取。?since=<id> 只返回 id 更大的条目。"""
    since = request.args.get('since', 0, type=int)
    entries = monitor.get_logs_since(since)
    return jsonify(entries)


@app.route('/api/config/export')
def config_export():
    """导出完整配置文件"""
    config_json = json.dumps(monitor.config, indent=4, ensure_ascii=False)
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
            data = request.json

        if not isinstance(data, dict):
            return jsonify({"status": "error", "message": "配置格式无效，必须为 JSON 对象"}), 400
        if 'config' not in data or not isinstance(data['config'], dict):
            return jsonify({"status": "error", "message": "缺少 config 段或格式错误"}), 400

        # 确保必要键存在
        if 'stock' not in data:
            data['stock'] = {}
        if 'watch' not in data:
            data['watch'] = {}

        monitor.config = data
        monitor.save_config()
        monitor.reload()
        return jsonify({"status": "success", "message": "配置已导入并生效"})
    except json.JSONDecodeError:
        return jsonify({"status": "error", "message": "JSON 解析失败，请检查文件格式"}), 400
    except Exception as e:
        return jsonify({"status": "error", "message": f"导入失败: {e}"}), 500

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
    if os.path.isdir(_DIST_DIR):
        safe_path = safe_join(_DIST_DIR, path)
        if safe_path and os.path.isfile(safe_path):
            return send_from_directory(_DIST_DIR, path)
        return send_from_directory(_DIST_DIR, 'index.html')
    return '', 404


@app.route('/api/config', methods=['GET', 'POST'])
def config():
    if request.method == 'POST':
        data = request.json or {}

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

        monitor.config['config'] = clean
        monitor.save_config()
        monitor.reload()
        return jsonify({"status": "success", "message": "Config updated"})
    else:
        cfg = dict(monitor.config['config'])
        for k in _SENSITIVE_KEYS:
            if k in cfg:
                cfg[k] = _mask_value(str(cfg[k]))
        return jsonify(cfg)


@app.route('/api/stocks/bulk', methods=['POST'])
def stocks_bulk():
    """批量添加监控项，接受 [{name, url}, ...] 列表"""
    items = request.json
    if not isinstance(items, list):
        return jsonify({"status": "error", "message": "请求体必须为数组"}), 400

    added   = []
    skipped = []
    failed  = []
    # 已占用名称集合（包含已有监控项 + 当前批次已添加的）
    used_names = set(monitor.config['stock'].keys())

    for item in items:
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
        try:
            monitor.validate_stock_url(url)
        except ValueError as e:
            failed.append({"name": name, "reason": str(e)})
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
        data       = request.json or {}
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
        try:
            monitor.validate_stock_url(url)
        except ValueError as e:
            return jsonify({"status": "error", "message": f"URL 不合法: {e}"}), 400

        monitor.config['stock'][stock_name] = {"url": url, "status": False}
        monitor.save_config()
        return jsonify({"status": "success", "message": f"Stock '{stock_name}' added"})

    elif request.method == 'DELETE':
        stock_name = (request.json or {}).get('name', '')
        if stock_name in monitor.config['stock']:
            del monitor.config['stock'][stock_name]
            monitor.save_config()
            return jsonify({"status": "success", "message": f"Stock '{stock_name}' deleted"})
        return jsonify({"status": "error", "message": f"Stock '{stock_name}' not found"}), 404

    else:
        stock_list = [
            {"name": name, "url": details["url"], "status": details["status"]}
            for name, details in monitor.config['stock'].items()
        ]
        return jsonify(stock_list)


@app.route('/api/watch', methods=['GET', 'POST', 'DELETE'])
def watch():
    """新品监控 CRUD"""
    if request.method == 'POST':
        data = request.json or {}
        name = str(data.get('name', '')).strip()
        url  = str(data.get('url',  '')).strip()

        if not name or not url:
            return jsonify({"status": "error", "message": "名称和链接不能为空"}), 400
        if len(name) > _MAX_NAME_LEN:
            return jsonify({"status": "error", "message": f"名称长度不能超过 {_MAX_NAME_LEN} 字符"}), 400
        if len(url) > _MAX_URL_LEN:
            return jsonify({"status": "error", "message": f"URL 长度不能超过 {_MAX_URL_LEN} 字符"}), 400

        try:
            monitor.validate_stock_url(url)
        except ValueError as e:
            return jsonify({"status": "error", "message": f"URL 不合法: {e}"}), 400

        if 'watch' not in monitor.config:
            monitor.config['watch'] = {}

        if name in monitor.config['watch']:
            return jsonify({"status": "error", "message": f"'{name}' 已存在"}), 400

        monitor.config['watch'][name] = {
            "url": url,
            "known_products": {},
            "initialized": False,
            "last_check": None,
        }
        monitor.save_config()
        return jsonify({"status": "success", "message": f"新品监控 '{name}' 已添加，下次检测时首次扫描"})

    elif request.method == 'DELETE':
        name = (request.json or {}).get('name', '')
        watch = monitor.config.get('watch', {})
        if name in watch:
            del watch[name]
            monitor.save_config()
            return jsonify({"status": "success", "message": f"新品监控 '{name}' 已删除"})
        return jsonify({"status": "error", "message": f"'{name}' 不存在"}), 404

    else:  # GET
        watch = monitor.config.get('watch', {})
        result = []
        for name, item in watch.items():
            known = item.get('known_products', {})
            result.append({
                "name": name,
                "url": item['url'],
                "product_count": len(known),
                "initialized": item.get('initialized', False),
                "last_check": item.get('last_check'),
            })
        return jsonify(result)


if __name__ == '__main__':
    if ADMIN_PASSWORD:
        print(f"[认证] HTTP Basic Auth 已启用，用户名: {ADMIN_USER}")
    else:
        print("[认证] 未设置 ADMIN_PASSWORD，访问控制仅依赖内网锁定 / 外层 Nginx")

    thread = threading.Thread(target=monitor.start_monitoring)
    thread.daemon = True  # 设置为后台线程，主线程退出时自动退出
    thread.start()
    app.run(debug=False, host='0.0.0.0')
