import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react"
import {
  ActivityIcon,
  ArrowRightIcon,
  BoxesIcon,
  ChevronDownIcon,
  ChevronUpIcon,
  ClockIcon,
  ExternalLinkIcon,
  EyeIcon,
  GlobeIcon,
  ListPlusIcon,
  PackageCheckIcon,
  PackageIcon,
  PackageSearchIcon,
  PlayIcon,
  PlusIcon,
  RadarIcon,
  RefreshCwIcon,
  ScanSearchIcon,
  ServerIcon,
  ShieldCheckIcon,
  ShoppingCartIcon,
  Trash2Icon,
  TriangleAlertIcon,
  WifiIcon,
  ZapIcon,
} from "lucide-react"
import { toast } from "sonner"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogMedia,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty"
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Progress } from "@/components/ui/progress"
import { Spinner } from "@/components/ui/spinner"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Textarea } from "@/components/ui/textarea"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { api } from "@/lib/api"
import type {
  BulkAddResponse,
  KnownProduct,
  LogEntry,
  ProxyStatusResponse,
  StockItem,
  StorageStats,
  WatchItem,
} from "@/types/api"

type StockStatusFilter = "all" | "in_stock" | "out_of_stock"
type BadgeVariant = "default" | "secondary" | "destructive" | "outline" | "ghost"

const PROXY_MODE_LABELS: Record<string, string> = {
  direct_first: "直连优先",
  proxy_first: "代理优先",
  failover: "故障转移",
  proxy_only: "仅代理",
  direct_only: "仅直连",
}

const PROXY_STRATEGY_LABELS: Record<string, string> = {
  failover: "故障转移",
  round_robin: "轮询",
  priority: "优先级",
  random: "随机",
  least_latency: "最低延迟",
}

const PRESET_SAMPLES = [
  {
    label: "WHMCS 商品页",
    name: "示例商品页",
    url: "https://example.com/cart.php?a=add&pid=1",
  },
  {
    label: "常规库存页",
    name: "示例库存页",
    url: "https://example.com/stock",
  },
]

type LogCategory = "库存" | "新品" | "代理" | "系统"

const LOG_CATEGORY_VARIANTS: Record<LogCategory, BadgeVariant> = {
  库存: "secondary",
  新品: "default",
  代理: "outline",
  系统: "ghost",
}

function classifyLog(message: string): LogCategory {
  const lower = message.toLowerCase()
  if (lower.includes("proxy") || message.includes("代理")) return "代理"
  if (
    lower.includes("watch") ||
    lower.includes("whmcs") ||
    message.includes("新品")
  ) {
    return "新品"
  }
  if (lower.includes("stock") || message.includes("库存")) return "库存"
  return "系统"
}

function isSafeHttpUrl(value: string): boolean {
  try {
    const parsed = new URL(value)
    return parsed.protocol === "http:" || parsed.protocol === "https:"
  } catch {
    return false
  }
}

function deriveNameFromUrl(value: string): string {
  try {
    const parsed = new URL(value)
    const path = parsed.pathname.replace(/\/+$/, "")
    return `${parsed.hostname}${path}`
  } catch {
    return value
  }
}

function parseBulkInput(text: string): Array<{ name: string; url: string }> {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
    .map((line) => {
      const parts = line
        .split(/[,，\t]/)
        .map((part) => part.trim())
        .filter(Boolean)
      if (parts.length >= 2) {
        return { name: parts[0], url: parts[1] }
      }
      const url = parts[0] ?? line
      return { name: deriveNameFromUrl(url), url }
    })
}

function formatDateTime(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—"
  const date =
    typeof value === "number" ? new Date(value * 1000) : new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleString("zh-CN", { hour12: false })
}

function formatClock(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleTimeString("zh-CN", { hour12: false })
}

function StatusBar({
  label,
  count,
  total,
  variant,
}: {
  label: string
  count: number
  total: number
  variant: BadgeVariant
}) {
  const percent = total > 0 ? Math.round((count / total) * 100) : 0
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <Badge variant={variant}>{label}</Badge>
        <span className="text-sm tabular-nums text-muted-foreground">
          {count} 个 · {percent}%
        </span>
      </div>
      <Progress value={percent} />
    </div>
  )
}

function InfoRow({
  icon,
  label,
  value,
}: {
  icon: ReactNode
  label: string
  value: ReactNode
}) {
  return (
    <div className="flex items-center gap-3">
      <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground [&_svg:not([class*='size-'])]:size-4">
        {icon}
      </div>
      <div className="flex min-w-0 flex-1 flex-col">
        <span className="text-xs text-muted-foreground">{label}</span>
        <div className="truncate text-sm font-medium">{value}</div>
      </div>
    </div>
  )
}

function StockStatusBadge({ status }: { status: boolean | null }) {
  if (status === true) return <Badge variant="secondary">有货</Badge>
  if (status === false) return <Badge variant="destructive">缺货</Badge>
  return <Badge variant="outline">未知</Badge>
}

export function DashboardView({
  onNavigate,
}: {
  onNavigate: (tab: string) => void
}) {
  const [stocks, setStocks] = useState<StockItem[]>([])
  const [watch, setWatch] = useState<WatchItem[]>([])
  const [proxy, setProxy] = useState<ProxyStatusResponse | null>(null)
  const [storage, setStorage] = useState<StorageStats | null>(null)
  const [logs, setLogs] = useState<LogEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [triggering, setTriggering] = useState(false)

  const load = useCallback(async () => {
    try {
      const [stockList, watchList, proxyStatus, storageStats, logEntries] =
        await Promise.all([
          api.getStocks(),
          api.getWatch(),
          api.getProxyStatus().catch(() => null),
          api.getStorageStats().catch(() => null),
          api.getLogs(0).catch(() => [] as LogEntry[]),
        ])
      setStocks(stockList)
      setWatch(watchList)
      setProxy(proxyStatus)
      setStorage(storageStats)
      setLogs(logEntries)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "加载总览数据失败")
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  const refresh = useCallback(async () => {
    setRefreshing(true)
    await load()
  }, [load])

  useEffect(() => {
    // Kick off the initial fetch as an external subscription (microtask)
    // instead of a synchronous state update inside the effect body.
    void Promise.resolve().then(() => load())
  }, [load])

  const handleTrigger = useCallback(async () => {
    setTriggering(true)
    try {
      const res = await api.triggerMonitorCycle()
      toast.success(res.message || "已触发全量检测")
      await load()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "触发全量检测失败")
    } finally {
      setTriggering(false)
    }
  }, [load])

  const total = stocks.length
  const inStock = stocks.filter((item) => item.status === true).length
  const outOfStock = stocks.filter((item) => item.status === false).length
  const unknown = Math.max(total - inStock - outOfStock, 0)
  const availability = total > 0 ? Math.round((inStock / total) * 100) : 0

  const watchCount = watch.length
  const knownProducts =
    storage?.known_products_total ??
    watch.reduce((acc, item) => acc + (item.product_count ?? 0), 0)

  const pool = proxy?.pool ?? null
  const healthyNodes = pool?.counts.healthy ?? 0
  const totalNodes = pool?.counts.total ?? proxy?.node_count ?? 0
  const mode = proxy?.config.mode
  const strategy = proxy?.config.strategy
  const xray = pool?.xray ?? storage?.xray ?? null
  const xrayRunning = xray?.running ?? false
  const cfDomains =
    storage?.cf_cache?.domains.length ??
    proxy?.fetcher?.cf_cache?.domains.length ??
    0

  const modeLabel = mode ? PROXY_MODE_LABELS[mode] ?? mode : "未配置"
  const strategyLabel = strategy
    ? PROXY_STRATEGY_LABELS[strategy] ?? strategy
    : "未配置"

  const recentLogs = useMemo(() => [...logs].slice(-12).reverse(), [logs])

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="font-heading text-lg font-semibold">监控总览</h2>
          <p className="text-sm text-muted-foreground">
            库存、代理与运行日志的实时概览。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            onClick={() => void refresh()}
            disabled={refreshing || loading}
          >
            {refreshing ? (
              <Spinner data-icon="inline-start" />
            ) : (
              <RefreshCwIcon data-icon="inline-start" />
            )}
            刷新
          </Button>
          <Button onClick={() => void handleTrigger()} disabled={triggering}>
            {triggering ? (
              <Spinner data-icon="inline-start" />
            ) : (
              <ZapIcon data-icon="inline-start" />
            )}
            立即全量检测
          </Button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <CardHeader>
            <CardDescription>库存监控总数</CardDescription>
            <CardAction>
              <PackageIcon className="size-4 text-muted-foreground" />
            </CardAction>
          </CardHeader>
          <CardContent className="flex flex-col gap-1">
            <span className="font-heading text-2xl font-semibold tabular-nums">
              {total}
            </span>
            <span className="text-xs text-muted-foreground">
              个正在监控的商品页面
            </span>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardDescription>当前有货数量</CardDescription>
            <CardAction>
              <PackageCheckIcon className="size-4 text-muted-foreground" />
            </CardAction>
          </CardHeader>
          <CardContent className="flex flex-col gap-1">
            <span className="font-heading text-2xl font-semibold tabular-nums">
              {inStock}
            </span>
            <span className="text-xs text-muted-foreground">
              有货率 {availability}% · 缺货 {outOfStock}
            </span>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardDescription>新品监控列表数</CardDescription>
            <CardAction>
              <PackageSearchIcon className="size-4 text-muted-foreground" />
            </CardAction>
          </CardHeader>
          <CardContent className="flex flex-col gap-1">
            <span className="font-heading text-2xl font-semibold tabular-nums">
              {watchCount}
            </span>
            <span className="text-xs text-muted-foreground">
              已收录商品 {knownProducts} 个
            </span>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardDescription>出站代理健康节点数</CardDescription>
            <CardAction>
              <ServerIcon className="size-4 text-muted-foreground" />
            </CardAction>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            <span className="font-heading text-2xl font-semibold tabular-nums">
              {healthyNodes}{" "}
              <span className="text-base text-muted-foreground">
                / {totalNodes}
              </span>
            </span>
            <div className="flex flex-wrap items-center gap-1">
              <Badge variant="outline">{modeLabel}</Badge>
              <Badge variant="secondary">{strategyLabel}</Badge>
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>库存状态分布</CardTitle>
            <CardDescription>共 {total} 个监控目标</CardDescription>
            <CardAction>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onNavigate("stock")}
              >
                前往库存监控
                <ArrowRightIcon data-icon="inline-end" />
              </Button>
            </CardAction>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            {total === 0 ? (
              <Empty className="border">
                <EmptyHeader>
                  <EmptyMedia variant="icon">
                    <BoxesIcon />
                  </EmptyMedia>
                  <EmptyTitle>还没有监控目标</EmptyTitle>
                  <EmptyDescription>
                    前往库存监控页面添加第一个商品链接。
                  </EmptyDescription>
                </EmptyHeader>
              </Empty>
            ) : (
              <>
                <StatusBar
                  label="有货"
                  count={inStock}
                  total={total}
                  variant="secondary"
                />
                <StatusBar
                  label="缺货"
                  count={outOfStock}
                  total={total}
                  variant="destructive"
                />
                <StatusBar
                  label="未知"
                  count={unknown}
                  total={total}
                  variant="outline"
                />
              </>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>代理与 FlareSolverr 运行状态</CardTitle>
            <CardDescription>
              出站路由、选择策略与 Cloudflare 挑战处理
            </CardDescription>
            <CardAction>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onNavigate("proxy")}
              >
                代理设置
                <ArrowRightIcon data-icon="inline-end" />
              </Button>
            </CardAction>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-2">
            <InfoRow
              icon={<ActivityIcon />}
              label="路由模式"
              value={<Badge variant="outline">{modeLabel}</Badge>}
            />
            <InfoRow
              icon={<ShieldCheckIcon />}
              label="选择策略"
              value={<Badge variant="secondary">{strategyLabel}</Badge>}
            />
            <InfoRow
              icon={<WifiIcon />}
              label="Xray 运行状态"
              value={
                <Badge variant={xrayRunning ? "secondary" : "outline"}>
                  {xrayRunning ? "运行中" : "未运行"}
                </Badge>
              }
            />
            <InfoRow
              icon={<GlobeIcon />}
              label="CF Clearance 缓存域名"
              value={`${cfDomains} 个`}
            />
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>最近日志</CardTitle>
          <CardDescription>最新 {recentLogs.length} 条运行记录</CardDescription>
          <CardAction>
            <Button variant="ghost" size="sm" onClick={() => onNavigate("logs")}>
              查看全部
              <ArrowRightIcon data-icon="inline-end" />
            </Button>
          </CardAction>
        </CardHeader>
        <CardContent>
          {recentLogs.length === 0 ? (
            <Empty className="border">
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <ClockIcon />
                </EmptyMedia>
                <EmptyTitle>暂无日志</EmptyTitle>
                <EmptyDescription>
                  触发一次检测后即可在此查看运行记录。
                </EmptyDescription>
              </EmptyHeader>
            </Empty>
          ) : (
            <div className="flex flex-col gap-2">
              {recentLogs.map((entry) => {
                const category = classifyLog(entry.message)
                return (
                  <div
                    key={entry.id}
                    className="flex items-start gap-3 rounded-lg border p-2"
                  >
                    <span className="w-20 shrink-0 text-xs tabular-nums text-muted-foreground">
                      {formatClock(entry.time)}
                    </span>
                    <Badge
                      variant={LOG_CATEGORY_VARIANTS[category]}
                      className="shrink-0"
                    >
                      {category}
                    </Badge>
                    <span className="min-w-0 flex-1 text-sm break-words">
                      {entry.message}
                    </span>
                  </div>
                )
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

export function StocksView() {
  const [stocks, setStocks] = useState<StockItem[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [name, setName] = useState("")
  const [url, setUrl] = useState("")
  const [submitting, setSubmitting] = useState(false)
  const [checkingAll, setCheckingAll] = useState(false)
  const [checkingName, setCheckingName] = useState<string | null>(null)
  const [search, setSearch] = useState("")
  const [filter, setFilter] = useState<StockStatusFilter>("all")
  const [bulkOpen, setBulkOpen] = useState(false)
  const [bulkText, setBulkText] = useState("")
  const [bulkSubmitting, setBulkSubmitting] = useState(false)
  const [bulkResult, setBulkResult] = useState<BulkAddResponse | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<StockItem | null>(null)
  const [deleting, setDeleting] = useState(false)

  const load = useCallback(async () => {
    try {
      setStocks(await api.getStocks())
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "加载库存监控失败")
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  const refresh = useCallback(async () => {
    setRefreshing(true)
    await load()
  }, [load])

  useEffect(() => {
    // Kick off the initial fetch as an external subscription (microtask)
    // instead of a synchronous state update inside the effect body.
    void Promise.resolve().then(() => load())
  }, [load])

  const parsedBulk = useMemo(() => parseBulkInput(bulkText), [bulkText])

  const filteredStocks = useMemo(() => {
    const keyword = search.trim().toLowerCase()
    return stocks.filter((item) => {
      const matchesKeyword =
        keyword.length === 0 ||
        item.name.toLowerCase().includes(keyword) ||
        item.url.toLowerCase().includes(keyword)
      const matchesStatus =
        filter === "all" ||
        (filter === "in_stock" && item.status === true) ||
        (filter === "out_of_stock" && item.status === false)
      return matchesKeyword && matchesStatus
    })
  }, [stocks, search, filter])

  const handleAdd = useCallback(async () => {
    const trimmedName = name.trim()
    const trimmedUrl = url.trim()
    if (!trimmedName || !trimmedUrl) {
      toast.error("请填写名称和链接")
      return
    }
    if (!isSafeHttpUrl(trimmedUrl)) {
      toast.error("链接必须是有效的 http/https 地址")
      return
    }
    setSubmitting(true)
    try {
      const res = await api.addStock({ name: trimmedName, url: trimmedUrl })
      toast.success(res.message || "已添加监控项")
      setName("")
      setUrl("")
      await load()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "添加失败")
    } finally {
      setSubmitting(false)
    }
  }, [name, url, load])

  const handleBulkAdd = useCallback(async () => {
    if (parsedBulk.length === 0) {
      toast.error("请先粘贴要添加的链接")
      return
    }
    setBulkSubmitting(true)
    try {
      const res = await api.bulkAddStocks(parsedBulk)
      setBulkResult(res)
      toast.success(res.message || `已处理 ${parsedBulk.length} 条链接`)
      await load()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "批量添加失败")
    } finally {
      setBulkSubmitting(false)
    }
  }, [parsedBulk, load])

  const handleCheckAll = useCallback(async () => {
    setCheckingAll(true)
    try {
      await api.checkStocksNow()
      toast.success("已完成全部检测")
      await load()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "检测失败")
    } finally {
      setCheckingAll(false)
    }
  }, [load])

  const handleCheckOne = useCallback(
    async (stockName: string) => {
      setCheckingName(stockName)
      try {
        await api.checkStocksNow(stockName)
        toast.success(`已检测「${stockName}」`)
        await load()
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "检测失败")
      } finally {
        setCheckingName(null)
      }
    },
    [load]
  )

  const handleDelete = useCallback(async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await api.deleteStock(deleteTarget.name)
      toast.success(`已删除「${deleteTarget.name}」`)
      setDeleteTarget(null)
      await load()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "删除失败")
    } finally {
      setDeleting(false)
    }
  }, [deleteTarget, load])

  const applyPreset = useCallback((preset: (typeof PRESET_SAMPLES)[number]) => {
    setName(preset.name)
    setUrl(preset.url)
  }, [])

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="font-heading text-lg font-semibold">库存监控</h2>
          <p className="text-sm text-muted-foreground">
            添加商品链接并检测是否有货。
          </p>
        </div>
        <Button
          variant="outline"
          onClick={() => void refresh()}
          disabled={refreshing || loading}
        >
          {refreshing ? (
            <Spinner data-icon="inline-start" />
          ) : (
            <RefreshCwIcon data-icon="inline-start" />
          )}
          刷新
        </Button>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>添加库存监控</CardTitle>
            <CardDescription>
              填写名称与商品链接，系统会定期检测库存状态。
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <form
              onSubmit={(event) => {
                event.preventDefault()
                void handleAdd()
              }}
            >
              <FieldGroup>
                <Field>
                  <FieldLabel htmlFor="stock-name">名称</FieldLabel>
                  <Input
                    id="stock-name"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="例如：RackNerd 特价机"
                    autoComplete="off"
                  />
                </Field>
                <Field>
                  <FieldLabel htmlFor="stock-url">链接</FieldLabel>
                  <Input
                    id="stock-url"
                    value={url}
                    onChange={(event) => setUrl(event.target.value)}
                    placeholder={"https://example.com/cart.php?a=add&pid=1"}
                    autoComplete="off"
                  />
                  <FieldDescription>
                    仅支持 http/https 链接，系统会抓取页面判断是否有货。
                  </FieldDescription>
                </Field>
              </FieldGroup>
              <div className="mt-4 flex items-center gap-2">
                <Button type="submit" disabled={submitting}>
                  {submitting ? (
                    <Spinner data-icon="inline-start" />
                  ) : (
                    <PlusIcon data-icon="inline-start" />
                  )}
                  添加监控
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => {
                    setName("")
                    setUrl("")
                  }}
                >
                  清空
                </Button>
              </div>
            </form>
            <div className="flex flex-col gap-2">
              <span className="text-xs text-muted-foreground">
                快速填入示例：
              </span>
              <div className="flex flex-wrap gap-2">
                {PRESET_SAMPLES.map((preset) => (
                  <Button
                    key={preset.url}
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => applyPreset(preset)}
                  >
                    <ListPlusIcon data-icon="inline-start" />
                    {preset.label}
                  </Button>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>

        <Card>
          <Collapsible
            className="flex flex-col gap-(--card-spacing)"
            open={bulkOpen}
            onOpenChange={(open) => setBulkOpen(open)}
          >
            <CardHeader>
              <CardTitle>批量添加</CardTitle>
              <CardDescription>
                每行一条，支持「名称,链接」或仅「链接」。
              </CardDescription>
              <CardAction>
                <CollapsibleTrigger
                  render={<Button variant="outline" size="sm" />}
                >
                  {bulkOpen ? (
                    <ChevronUpIcon data-icon="inline-start" />
                  ) : (
                    <ChevronDownIcon data-icon="inline-start" />
                  )}
                  {bulkOpen ? "收起" : "展开"}
                </CollapsibleTrigger>
              </CardAction>
            </CardHeader>
            <CollapsibleContent>
              <CardContent className="flex flex-col gap-3">
                <Textarea
                  value={bulkText}
                  onChange={(event) => setBulkText(event.target.value)}
                  rows={6}
                  placeholder={
                    "RackNerd 特价机,https://example.com/cart.php?a=add&pid=1\nhttps://example.com/stock"
                  }
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Badge variant="secondary">
                    已解析 {parsedBulk.length} 条
                  </Badge>
                  <Button
                    onClick={() => void handleBulkAdd()}
                    disabled={bulkSubmitting || parsedBulk.length === 0}
                  >
                    {bulkSubmitting ? (
                      <Spinner data-icon="inline-start" />
                    ) : (
                      <ListPlusIcon data-icon="inline-start" />
                    )}
                    批量添加
                  </Button>
                </div>
                {bulkResult ? (
                  <Alert>
                    <TriangleAlertIcon />
                    <AlertTitle>批量添加结果</AlertTitle>
                    <AlertDescription>
                      <div className="flex flex-wrap gap-2">
                        <Badge variant="secondary">
                          新增 {bulkResult.added.length}
                        </Badge>
                        <Badge variant="outline">
                          跳过 {bulkResult.skipped.length}
                        </Badge>
                        <Badge variant="destructive">
                          失败 {bulkResult.failed.length}
                        </Badge>
                      </div>
                      {bulkResult.failed.length > 0 ? (
                        <ul className="mt-2 flex list-disc flex-col gap-1 pl-4">
                          {bulkResult.failed.map((item) => (
                            <li key={`${item.name}-${item.reason}`}>
                              {item.name}：{item.reason}
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </AlertDescription>
                  </Alert>
                ) : null}
              </CardContent>
            </CollapsibleContent>
          </Collapsible>
        </Card>
      </div>

      <AlertDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null)
        }}
      >
        <Card>
          <CardHeader>
            <CardTitle>库存监控列表</CardTitle>
            <CardDescription>
              共 {stocks.length} 个监控项，当前显示 {filteredStocks.length} 个。
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="搜索名称或链接"
                  className="w-full sm:max-w-xs"
                />
                <ToggleGroup
                  value={[filter]}
                  onValueChange={(values) => {
                    if (values.length > 0) {
                      setFilter(values[0] as StockStatusFilter)
                    }
                  }}
                >
                  <ToggleGroupItem value="all">全部</ToggleGroupItem>
                  <ToggleGroupItem value="in_stock">有货</ToggleGroupItem>
                  <ToggleGroupItem value="out_of_stock">缺货</ToggleGroupItem>
                </ToggleGroup>
              </div>
              <Button
                onClick={() => void handleCheckAll()}
                disabled={checkingAll || stocks.length === 0}
              >
                {checkingAll ? (
                  <Spinner data-icon="inline-start" />
                ) : (
                  <PlayIcon data-icon="inline-start" />
                )}
                全部立即检测
              </Button>
            </div>

            {filteredStocks.length === 0 ? (
              <Empty className="border">
                <EmptyHeader>
                  <EmptyMedia variant="icon">
                    <PackageSearchIcon />
                  </EmptyMedia>
                  <EmptyTitle>
                    {stocks.length === 0 ? "还没有库存监控项" : "没有匹配的监控项"}
                  </EmptyTitle>
                  <EmptyDescription>
                    {stocks.length === 0
                      ? "使用上方表单添加第一个商品链接。"
                      : "尝试调整搜索关键词或筛选条件。"}
                  </EmptyDescription>
                </EmptyHeader>
              </Empty>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>名称</TableHead>
                    <TableHead>链接</TableHead>
                    <TableHead>状态</TableHead>
                    <TableHead className="text-right">操作</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredStocks.map((item) => (
                    <TableRow key={item.name}>
                      <TableCell className="font-medium">{item.name}</TableCell>
                      <TableCell>
                        {isSafeHttpUrl(item.url) ? (
                          <a
                            href={item.url}
                            target="_blank"
                            rel="noreferrer noopener"
                            className="inline-flex max-w-[280px] items-center gap-1 text-primary hover:underline"
                          >
                            <span className="truncate">{item.url}</span>
                            <ExternalLinkIcon className="size-3 shrink-0" />
                          </a>
                        ) : (
                          <span className="text-muted-foreground">
                            {item.url}
                          </span>
                        )}
                      </TableCell>
                      <TableCell>
                        <StockStatusBadge status={item.status} />
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center justify-end gap-2">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => void handleCheckOne(item.name)}
                            disabled={checkingName === item.name}
                          >
                            {checkingName === item.name ? (
                              <Spinner data-icon="inline-start" />
                            ) : (
                              <PlayIcon data-icon="inline-start" />
                            )}
                            立即检测
                          </Button>
                          <AlertDialogTrigger
                            render={
                              <Button
                                variant="destructive"
                                size="icon-sm"
                              />
                            }
                            onClick={() => setDeleteTarget(item)}
                          >
                            <Trash2Icon />
                            <span className="sr-only">删除 {item.name}</span>
                          </AlertDialogTrigger>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogMedia>
              <Trash2Icon />
            </AlertDialogMedia>
            <AlertDialogTitle>删除监控项</AlertDialogTitle>
            <AlertDialogDescription>
              确定要删除「{deleteTarget?.name}」吗？删除后不会再检测该链接的库存。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>取消</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => void handleDelete()}
              disabled={deleting}
            >
              {deleting ? (
                <Spinner data-icon="inline-start" />
              ) : (
                <Trash2Icon data-icon="inline-start" />
              )}
              删除
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

export function WatchView() {
  const [watch, setWatch] = useState<WatchItem[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [name, setName] = useState("")
  const [url, setUrl] = useState("")
  const [submitting, setSubmitting] = useState(false)
  const [checkingAll, setCheckingAll] = useState(false)
  const [checkingName, setCheckingName] = useState<string | null>(null)
  const [dialogItem, setDialogItem] = useState<WatchItem | null>(null)
  const [dialogProducts, setDialogProducts] = useState<
    Record<string, KnownProduct>
  >({})
  const [addingProduct, setAddingProduct] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<WatchItem | null>(null)
  const [deleting, setDeleting] = useState(false)

  const load = useCallback(async () => {
    try {
      setWatch(await api.getWatch())
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "加载新品监控失败")
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  const refresh = useCallback(async () => {
    setRefreshing(true)
    await load()
  }, [load])

  useEffect(() => {
    // Kick off the initial fetch as an external subscription (microtask)
    // instead of a synchronous state update inside the effect body.
    void Promise.resolve().then(() => load())
  }, [load])

  const handleAdd = useCallback(async () => {
    const trimmedName = name.trim()
    const trimmedUrl = url.trim()
    if (!trimmedName || !trimmedUrl) {
      toast.error("请填写名称和链接")
      return
    }
    if (!isSafeHttpUrl(trimmedUrl)) {
      toast.error("链接必须是有效的 http/https 地址")
      return
    }
    setSubmitting(true)
    try {
      const res = await api.addWatch({ name: trimmedName, url: trimmedUrl })
      toast.success(res.message || "已添加监控列表")
      setName("")
      setUrl("")
      await load()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "添加失败")
    } finally {
      setSubmitting(false)
    }
  }, [name, url, load])

  const handleCheckAll = useCallback(async () => {
    setCheckingAll(true)
    try {
      await api.checkWatchNow()
      toast.success("已完成全部扫描")
      await load()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "扫描失败")
    } finally {
      setCheckingAll(false)
    }
  }, [load])

  const handleScanOne = useCallback(
    async (item: WatchItem) => {
      setCheckingName(item.name)
      try {
        const res = await api.checkWatchNow(item.name)
        const products = res.results[item.name] ?? {}
        setDialogProducts(products)
        setDialogItem(item)
        const count = Object.keys(products).length
        toast.success(
          count > 0 ? `发现 ${count} 个商品` : "本次扫描未发现新商品"
        )
        await load()
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "扫描失败")
      } finally {
        setCheckingName(null)
      }
    },
    [load]
  )

  const openProducts = useCallback((item: WatchItem) => {
    setDialogProducts(item.known_products ?? {})
    setDialogItem(item)
  }, [])

  const handleAddProduct = useCallback(async (product: KnownProduct) => {
    setAddingProduct(product.url)
    try {
      const res = await api.addStock({ name: product.name, url: product.url })
      toast.success(res.message || `已将「${product.name}」加入库存监控`)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "加入库存监控失败")
    } finally {
      setAddingProduct(null)
    }
  }, [])

  const handleDelete = useCallback(async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await api.deleteWatch(deleteTarget.name)
      toast.success(`已删除「${deleteTarget.name}」`)
      setDeleteTarget(null)
      await load()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "删除失败")
    } finally {
      setDeleting(false)
    }
  }, [deleteTarget, load])

  const products = Object.values(dialogProducts)

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="font-heading text-lg font-semibold">新品监控</h2>
          <p className="text-sm text-muted-foreground">
            监控 WHMCS 商品列表，自动发现新上架商品。
          </p>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>添加新品监控</CardTitle>
          <CardDescription>
            监控 WHMCS 商品列表页，自动发现新上架的商品。
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <Alert>
            <RadarIcon />
            <AlertTitle>监控规则说明</AlertTitle>
            <AlertDescription>
              系统会解析页面中形如 <code>A/xxx</code> 的子路径，并结合{" "}
              <code>{"cart.php?a=add&pid="}</code> 链接规则识别商品。建议填写商品列表页或分类页地址。
            </AlertDescription>
          </Alert>
          <form
            onSubmit={(event) => {
              event.preventDefault()
              void handleAdd()
            }}
          >
            <FieldGroup>
              <Field>
                <FieldLabel htmlFor="watch-name">名称</FieldLabel>
                <Input
                  id="watch-name"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="例如：某商家新品列表"
                  autoComplete="off"
                />
              </Field>
              <Field>
                <FieldLabel htmlFor="watch-url">链接</FieldLabel>
                <Input
                  id="watch-url"
                  value={url}
                  onChange={(event) => setUrl(event.target.value)}
                  placeholder="https://example.com/store"
                  autoComplete="off"
                />
                <FieldDescription>
                  填写 WHMCS 商品列表页地址，系统会按规则提取新商品。
                </FieldDescription>
              </Field>
            </FieldGroup>
            <div className="mt-4 flex items-center gap-2">
              <Button type="submit" disabled={submitting}>
                {submitting ? (
                  <Spinner data-icon="inline-start" />
                ) : (
                  <PlusIcon data-icon="inline-start" />
                )}
                添加监控列表
              </Button>
              <Button
                type="button"
                variant="ghost"
                onClick={() => {
                  setName("")
                  setUrl("")
                }}
              >
                清空
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <AlertDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null)
        }}
      >
        <Dialog
          open={dialogItem !== null}
          onOpenChange={(open) => {
            if (!open) setDialogItem(null)
          }}
        >
          <Card>
            <CardHeader>
              <CardTitle>新品监控列表</CardTitle>
              <CardDescription>
                共 {watch.length} 个监控列表，发现新商品后会自动通知。
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <div className="flex flex-wrap items-center justify-end gap-2">
                <Button
                  variant="outline"
                  onClick={() => void refresh()}
                  disabled={refreshing || loading}
                >
                  {refreshing ? (
                    <Spinner data-icon="inline-start" />
                  ) : (
                    <RefreshCwIcon data-icon="inline-start" />
                  )}
                  刷新
                </Button>
                <Button
                  onClick={() => void handleCheckAll()}
                  disabled={checkingAll || watch.length === 0}
                >
                  {checkingAll ? (
                    <Spinner data-icon="inline-start" />
                  ) : (
                    <ScanSearchIcon data-icon="inline-start" />
                  )}
                  立即扫描全部
                </Button>
              </div>

              {watch.length === 0 ? (
                <Empty className="border">
                  <EmptyHeader>
                    <EmptyMedia variant="icon">
                      <RadarIcon />
                    </EmptyMedia>
                    <EmptyTitle>还没有新品监控列表</EmptyTitle>
                    <EmptyDescription>
                      使用上方表单添加第一个 WHMCS 商品列表页。
                    </EmptyDescription>
                  </EmptyHeader>
                </Empty>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>名称</TableHead>
                      <TableHead>链接</TableHead>
                      <TableHead>已收录商品</TableHead>
                      <TableHead>上次检测</TableHead>
                      <TableHead className="text-right">操作</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {watch.map((item) => (
                      <TableRow key={item.name}>
                        <TableCell className="font-medium">
                          {item.name}
                        </TableCell>
                        <TableCell>
                          {isSafeHttpUrl(item.url) ? (
                            <a
                              href={item.url}
                              target="_blank"
                              rel="noreferrer noopener"
                              className="inline-flex max-w-[240px] items-center gap-1 text-primary hover:underline"
                            >
                              <span className="truncate">{item.url}</span>
                              <ExternalLinkIcon className="size-3 shrink-0" />
                            </a>
                          ) : (
                            <span className="text-muted-foreground">
                              {item.url}
                            </span>
                          )}
                        </TableCell>
                        <TableCell>
                          {item.product_count > 0 ? (
                            <Badge variant="secondary">
                              已收录 {item.product_count} 个
                            </Badge>
                          ) : (
                            <Badge variant="outline">待首次扫描</Badge>
                          )}
                        </TableCell>
                        <TableCell className="text-muted-foreground">
                          {formatDateTime(item.last_check)}
                        </TableCell>
                        <TableCell>
                          <div className="flex items-center justify-end gap-2">
                            <DialogTrigger
                              render={<Button variant="outline" size="sm" />}
                              onClick={() => openProducts(item)}
                            >
                              <EyeIcon data-icon="inline-start" />
                              查看已发现商品
                            </DialogTrigger>
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => void handleScanOne(item)}
                              disabled={checkingName === item.name}
                            >
                              {checkingName === item.name ? (
                                <Spinner data-icon="inline-start" />
                              ) : (
                                <ScanSearchIcon data-icon="inline-start" />
                              )}
                              立即扫描
                            </Button>
                            <AlertDialogTrigger
                              render={
                                <Button variant="destructive" size="icon-sm" />
                              }
                              onClick={() => setDeleteTarget(item)}
                            >
                              <Trash2Icon />
                              <span className="sr-only">删除 {item.name}</span>
                            </AlertDialogTrigger>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>

          <DialogContent className="sm:max-w-lg">
            <DialogHeader>
              <DialogTitle>{dialogItem?.name ?? "已发现商品"}</DialogTitle>
              <DialogDescription>
                {products.length > 0
                  ? `共发现 ${products.length} 个商品，可一键加入库存监控。`
                  : "暂未发现商品，可点击「立即扫描」重新抓取。"}
              </DialogDescription>
            </DialogHeader>
            {products.length === 0 ? (
              <Empty className="border">
                <EmptyHeader>
                  <EmptyMedia variant="icon">
                    <PackageSearchIcon />
                  </EmptyMedia>
                  <EmptyTitle>暂无商品</EmptyTitle>
                  <EmptyDescription>
                    该监控列表尚未发现商品。
                  </EmptyDescription>
                </EmptyHeader>
              </Empty>
            ) : (
              <div className="flex max-h-[55vh] flex-col gap-2 overflow-y-auto">
                {products.map((product) => (
                  <div
                    key={product.url}
                    className="flex items-center justify-between gap-3 rounded-lg border p-2"
                  >
                    <div className="flex min-w-0 flex-col">
                      <span className="truncate text-sm font-medium">
                        {product.name}
                      </span>
                      <span className="truncate text-xs text-muted-foreground">
                        {product.url}
                      </span>
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => void handleAddProduct(product)}
                      disabled={addingProduct === product.url}
                    >
                      {addingProduct === product.url ? (
                        <Spinner data-icon="inline-start" />
                      ) : (
                        <ShoppingCartIcon data-icon="inline-start" />
                      )}
                      加入库存监控
                    </Button>
                  </div>
                ))}
              </div>
            )}
            <DialogFooter>
              <DialogClose render={<Button variant="outline" />}>
                关闭
              </DialogClose>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogMedia>
              <Trash2Icon />
            </AlertDialogMedia>
            <AlertDialogTitle>删除监控列表</AlertDialogTitle>
            <AlertDialogDescription>
              确定要删除「{deleteTarget?.name}」吗？删除后不会再扫描该列表的新品。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>取消</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => void handleDelete()}
              disabled={deleting}
            >
              {deleting ? (
                <Spinner data-icon="inline-start" />
              ) : (
                <Trash2Icon data-icon="inline-start" />
              )}
              删除
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
