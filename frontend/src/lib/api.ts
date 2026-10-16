import type {
  AppConfig,
  BulkAddResponse,
  KnownProduct,
  LogEntry,
  NodeTestResult,
  ProxyConfig,
  ProxyNode,
  ProxyStatusResponse,
  SecurityStatus,
  StockItem,
  StorageStats,
  WatchItem,
  XrayStatus,
} from "@/types/api"

async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method || "GET").toUpperCase()
  const headers = new Headers(options.headers || {})

  if (["POST", "PUT", "DELETE", "PATCH"].includes(method)) {
    headers.set("X-Requested-With", "XMLHttpRequest")
    if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json")
    }
  }

  const res = await fetch(url, {
    ...options,
    method,
    headers,
  })

  const isJson = (res.headers.get("content-type") || "").includes("application/json")
  const data = isJson ? await res.json() : await res.text()

  if (!res.ok) {
    const message =
      typeof data === "object" && data && "message" in data
        ? String((data as { message?: string }).message)
        : `HTTP ${res.status}`
    throw new Error(message)
  }

  if (
    typeof data === "object" &&
    data !== null &&
    "status" in data &&
    (data as { status?: string }).status === "error"
  ) {
    throw new Error(
      String((data as { message?: string }).message || "请求失败")
    )
  }

  return data as T
}

export const api = {
  // Security
  getSecurityStatus: () => request<SecurityStatus>("/api/security/status"),

  // Logs
  getLogs: (since = 0) => request<LogEntry[]>(`/api/logs?since=${since}`),
  clearLogs: () =>
    request<{ status: string; message: string }>("/api/logs", {
      method: "DELETE",
    }),

  // Config
  getConfig: () => request<AppConfig>("/api/config"),
  updateConfig: (cfg: Partial<AppConfig>) =>
    request<{ status: string; message: string }>("/api/config", {
      method: "POST",
      body: JSON.stringify(cfg),
    }),
  exportConfigUrl: () => "/api/config/export",
  importConfigFile: (file: File) => {
    const formData = new FormData()
    formData.append("file", file)
    return request<{ status: string; message: string }>("/api/config/import", {
      method: "POST",
      body: formData,
    })
  },

  // Stocks
  getStocks: () => request<StockItem[]>("/api/stocks"),
  addStock: (payload: { name: string; url: string }) =>
    request<{ status: string; message: string }>("/api/stocks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteStock: (name: string) =>
    request<{ status: string; message: string }>("/api/stocks", {
      method: "DELETE",
      body: JSON.stringify({ name }),
    }),
  bulkAddStocks: (items: Array<{ name: string; url: string }>) =>
    request<BulkAddResponse>("/api/stocks/bulk", {
      method: "POST",
      body: JSON.stringify(items),
    }),
  checkStocksNow: (name?: string) =>
    request<{ status: string; results: Record<string, boolean | null> }>(
      "/api/stocks/check",
      {
        method: "POST",
        body: JSON.stringify(name ? { name } : {}),
      }
    ),

  // Watch (New products)
  getWatch: () => request<WatchItem[]>("/api/watch"),
  addWatch: (payload: { name: string; url: string }) =>
    request<{ status: string; message: string }>("/api/watch", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteWatch: (name: string) =>
    request<{ status: string; message: string }>("/api/watch", {
      method: "DELETE",
      body: JSON.stringify({ name }),
    }),
  checkWatchNow: (name?: string) =>
    request<{
      status: string
      results: Record<string, Record<string, KnownProduct>>
    }>("/api/watch/check", {
      method: "POST",
      body: JSON.stringify(name ? { name } : {}),
    }),

  // Monitor loop trigger
  triggerMonitorCycle: () =>
    request<{ status: string; message: string }>("/api/monitor/check-now", {
      method: "POST",
      body: JSON.stringify({}),
    }),

  // Proxy pool & Xray
  getProxyStatus: () => request<ProxyStatusResponse>("/api/proxy/status"),
  updateProxyConfig: (cfg: Partial<ProxyConfig>) =>
    request<{ status: string; message: string }>("/api/proxy/config", {
      method: "POST",
      body: JSON.stringify(cfg),
    }),
  getProxyNodes: () => request<ProxyNode[]>("/api/proxy/nodes"),
  addProxyNode: (node: Record<string, unknown>) =>
    request<{ status: string; message: string; node: ProxyNode }>(
      "/api/proxy/nodes",
      {
        method: "POST",
        body: JSON.stringify(node),
      }
    ),
  updateProxyNode: (id: string, node: Record<string, unknown>) =>
    request<{ status: string; message: string; node: ProxyNode }>(
      `/api/proxy/nodes/${encodeURIComponent(id)}`,
      {
        method: "PUT",
        body: JSON.stringify(node),
      }
    ),
  deleteProxyNode: (id: string) =>
    request<{ status: string; message: string }>(
      `/api/proxy/nodes/${encodeURIComponent(id)}`,
      {
        method: "DELETE",
      }
    ),
  parseProxyLinks: (text: string) =>
    request<{ status: string; count: number; nodes: ProxyNode[] }>(
      "/api/proxy/parse",
      {
        method: "POST",
        body: JSON.stringify({ text }),
      }
    ),
  importProxyLinks: (text: string) =>
    request<{
      status: string
      message: string
      count: number
      parsed: number
    }>("/api/proxy/nodes/import", {
      method: "POST",
      body: JSON.stringify({ text }),
    }),
  testProxyNode: (id: string) =>
    request<{ status: string; result: NodeTestResult }>(
      `/api/proxy/nodes/${encodeURIComponent(id)}/test`,
      {
        method: "POST",
        body: JSON.stringify({}),
      }
    ).catch(async () => {
      // Even when node test fails, backend returns { status: "error", result }
      const res = await fetch(
        `/api/proxy/nodes/${encodeURIComponent(id)}/test`,
        {
          method: "POST",
          headers: {
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/json",
          },
          body: JSON.stringify({}),
        }
      )
      return (await res.json()) as { status: string; result: NodeTestResult }
    }),
  testAllProxyNodes: () =>
    request<{ status: string; results: NodeTestResult[] }>(
      "/api/proxy/test-all",
      {
        method: "POST",
        body: JSON.stringify({}),
      }
    ),
  restartXray: () =>
    request<{ status: string; message: string; xray: XrayStatus | null }>(
      "/api/proxy/xray/restart",
      {
        method: "POST",
        body: JSON.stringify({}),
      }
    ),

  // Storage & cleanup
  getStorageStats: () => request<StorageStats>("/api/system/storage"),
  cleanupStorage: (opts: { clear_logs?: boolean; clear_cf_cache?: boolean }) =>
    request<{
      status: string
      removed: Record<string, number>
      storage: StorageStats
    }>("/api/system/cleanup", {
      method: "POST",
      body: JSON.stringify(opts),
    }),
}
