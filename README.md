# VPS Stock Monitor

VPS Stock Monitor 是一个现代化的 VPS 库存与新品上架监控面板，采用 **Flask + Xray-core + FlareSolverr** 后端与 **React + Vite + Tailwind CSS v4 + shadcn/ui** 前端架构。

## 核心特性

- **库存监控 & 批量导入**：支持单个或批量监控 WHMCS 等商家商品购买链接，支持立即单点检测与全量检测。
- **WHMCS 新品上架监控**：自动扫描分类列表页（支持 `/store/...` 子路径、`index.php?rp=/store/...` 路由参数与 `cart.php?a=add&pid=`），发现新商品上架即时推送通知，并可一键加入库存监控。
- **3x-ui 风格多 IP 出站代理池 + Xray-core 引擎**：
  - 支持一键导入节点分享链接与订阅（`vless://`, `vmess://`, `trojan://`, `ss://`, `socks5://`, `http://`, `hy2://`）。
  - 支持参照 `3x-ui` 的 `panel/outbound` 手动配置出站节点（传输协议 `tcp`/`ws`/`grpc`/`httpupgrade`/`xhttp`/`kcp`/`http`，安全层 `none`/`tls`/`reality`，`mux` 多路复用）。
  - 内置 `Xray-core` 自动为每个出站节点分配本地入站端口并驱动代理请求。
  - 支持 `direct_first`（直连优先）、`failover`（代理优先故障转移）、`proxy_only`、`direct_only` 路由模式，以及 `failover`、`priority`、`least_latency`、`round_robin`、`random` 选路策略与连续失败自动熔断冷却恢复。
- **FlareSolverr + 多 IP 代理协同与 `cf_clearance` 缓存**：
  - 遇到 Cloudflare 5 秒盾 / WAF 质询（HTTP 403/503）时自动升级至 FlareSolverr 过盾，支持复用当前活动代理节点并在失败时自动回退。
  - 过盾成功后按域名缓存 `cf_clearance` Cookie 与 `User-Agent`（`data/cf_cache.json`），后续周期直接通过轻量 `requests` 复用，无需每轮启动无头浏览器。
- **长期运行存储空间优化**：
  - `last_check` 仅在内存更新，仅当库存状态或已知商品集合发生实质变化时原子写盘（`os.replace`）。
  - `known_products` 单项容量上限 500 条、内存日志环形缓冲上限 500 条（单条 500 字符）、`cf_clearance` 缓存上限 100 条并自动过期清理。
  - Docker 容器启用 `json-file` 日志轮转（`10m × 3`）、Nginx 关闭高频轮询 `access_log`、FlareSolverr 挂载 `/tmp` `tmpfs` 内存盘并启用 `init: true` 回收 Chromium 僵尸进程。
- **默认本地安全绑定与安全加固**：
  - `docker-compose.yml` 与 `web.py` 默认仅绑定 `127.0.0.1`（`127.0.0.1:8080:8080`、`127.0.0.1:5000:5000`），默认不暴露公网。
  - 全链路 SSRF 防护（覆盖 IPv4/IPv6 私有地址段、链路本地元数据地址及最大 5 跳手动重定向逐跳校验）。
  - 线程安全 `RLock`、CSRF Header 校验、时序安全 Basic Auth（`hmac.compare_digest`）与完整安全响应头。

## 快速启动（Docker Compose）

```bash
git clone https://github.com/transflo/vps-stock-monitor.git
cd vps-stock-monitor
docker compose up -d --build
```

默认仅绑定本地回环地址：
- Web 面板（经 Nginx）：`http://127.0.0.1:8080`
- 后端直连端口：`http://127.0.0.1:5000`
