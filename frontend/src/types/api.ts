export interface SecurityStatus {
  locked: boolean
  disabled: boolean
  elapsed: number
  remaining: number
  lockdown_delay: number
  auth_enabled: boolean
}

export interface LogEntry {
  id: number
  time: string
  message: string
}

export interface AppConfig {
  frequency: number
  telegrambot: string
  chat_id: string
  notice_type: "telegram" | "wechat" | "custom"
  wechat_key: string
  custom_url: string
  deepseek_api_key?: string
  deepseek_base_url?: string
  deepseek_model?: string
}

export interface StockItem {
  name: string
  url: string
  status: boolean | null
}

export interface BulkAddResponse {
  status: string
  added: string[]
  skipped: string[]
  failed: Array<{ name: string; reason: string }>
  message: string
}

export interface KnownProduct {
  name: string
  url: string
}

export interface WatchItem {
  name: string
  url: string
  product_count: number
  known_products?: Record<string, KnownProduct>
  initialized: boolean
  last_check: string | null
}

export type ProxyProtocol =
  | "vless"
  | "vmess"
  | "trojan"
  | "shadowsocks"
  | "socks"
  | "http"
  | "hysteria2"

export type ProxyMode =
  | "direct_first"
  | "proxy_first"
  | "failover"
  | "proxy_only"
  | "direct_only"

export type ProxyStrategy =
  | "failover"
  | "round_robin"
  | "priority"
  | "random"
  | "least_latency"

export interface ProxyNode {
  id: string
  name: string
  protocol: ProxyProtocol | string
  enabled: boolean
  priority: number
  address: string
  port: number | null
  uuid?: string
  password?: string
  username?: string
  method?: string
  flow?: string
  alter_id?: number
  alterId?: number
  vmess_security?: string
  scy?: string
  encryption?: string
  network?: string
  security?: string
  sni?: string
  fingerprint?: string
  public_key?: string
  publicKey?: string
  short_id?: string
  shortId?: string
  spider_x?: string
  spiderX?: string
  alpn?: string[] | string
  path?: string
  host?: string
  service_name?: string
  serviceName?: string
  mode?: string
  header_type?: string
  headerType?: string
  allow_insecure?: boolean
  allowInsecure?: boolean
  transport_tls?: boolean
  mux_enabled?: boolean
  muxEnabled?: boolean
  mux_concurrency?: number
  muxConcurrency?: number
  obfs?: string
  obfs_password?: string
  obfsPassword?: string
  executable?: boolean
  executable_reason?: string
  executableReason?: string
  status?: "healthy" | "degraded" | "down" | "untested" | string
  consecutive_failures?: number
  success_count?: number
  fail_count?: number
  latency_ms?: number | null
  exit_ip?: string
  last_check?: number | null
  last_error?: string
  cooldown_until?: number
  source?: string
}

export interface XrayStatus {
  available: boolean
  binary: string | null
  running: boolean
  pid: number | null
  config_path: string
  bind_host: string
  base_port: number
  ports: Record<string, number>
  uptime: number
  last_error: string
  stderr_tail: string[]
  message: string
}

export interface CfCacheStats {
  entries: number
  max_entries: number
  ttl: number
  path: string | null
  domains: string[]
}

export interface ProxyConfig {
  enabled: boolean
  mode: ProxyMode
  strategy: ProxyStrategy
  allow_direct_fallback: boolean
  cooldown_seconds: number
  failure_threshold: number
  flaresolverr_url: string
  flaresolverr_use_proxy: boolean
}

export interface ProxyPoolStatus {
  strategy: ProxyStrategy
  mode: ProxyMode
  allow_direct_fallback: boolean
  cooldown_seconds: number
  failure_threshold: number
  counts: {
    total: number
    healthy: number
    enabled: number
  }
  nodes: ProxyNode[]
  xray: XrayStatus | null
}

export interface FetcherStatus {
  flaresolverr_url: string | null
  flaresolverr_use_proxy: boolean
  allow_direct_fallback: boolean
  max_redirects: number
  challenge_urls: string[]
  cf_cache: CfCacheStats | null
  pool: ProxyPoolStatus | null
}

export interface ProxyStatusResponse {
  status: string
  config: ProxyConfig
  node_count: number
  pool: ProxyPoolStatus | null
  fetcher: FetcherStatus | null
}

export interface NodeTestResult {
  ok: boolean
  node_id: string
  latency_ms?: number
  exit_ip?: string
  error?: string
  status?: string
}

export interface StorageStats {
  config_path: string
  config_bytes: number
  data_dir: string
  data_dir_bytes: number
  data_dir_files: number
  log_entries: number
  log_maxlen: number
  stock_count: number
  watch_count: number
  known_products_total: number
  max_known_products: number
  proxy_nodes: number
  cf_cache: CfCacheStats | null
  xray: XrayStatus | null
}
