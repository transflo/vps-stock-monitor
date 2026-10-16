"use client"

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
} from "react"
import { toast } from "sonner"
import {
  DownloadIcon,
  PauseIcon,
  PlayIcon,
  RefreshCwIcon,
  SaveIcon,
  ScrollTextIcon,
  ShieldCheckIcon,
  Trash2Icon,
  UploadIcon,
} from "lucide-react"

import { api } from "@/lib/api"
import type { AppConfig, LogEntry, StorageStats } from "@/types/api"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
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
import { ScrollArea } from "@/components/ui/scroll-area"
import { Separator } from "@/components/ui/separator"
import { Spinner } from "@/components/ui/spinner"
import { Switch } from "@/components/ui/switch"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 Bytes"
  if (bytes < 1024) return `${bytes} Bytes`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback
}

const FREQUENCY_PRESETS = [30, 60, 180, 300, 600] as const
const FREQUENCY_MIN = 10
const FREQUENCY_MAX = 86400

const NOTICE_TYPES: Array<{
  value: AppConfig["notice_type"]
  label: string
}> = [
  { value: "telegram", label: "Telegram Bot" },
  { value: "wechat", label: "微信息知" },
  { value: "custom", label: "自定义 Webhook" },
]

/* -------------------------------------------------------------------------- */
/*                                  Settings                                  */
/* -------------------------------------------------------------------------- */

export function SettingsView() {
  const [form, setForm] = useState<AppConfig | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)

  const [storage, setStorage] = useState<StorageStats | null>(null)
  const [storageLoading, setStorageLoading] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)

  const [importOpen, setImportOpen] = useState(false)
  const [pendingFile, setPendingFile] = useState<File | null>(null)
  const [importing, setImporting] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const loadConfig = useCallback(async () => {
    const cfg = await api.getConfig().catch((err) => {
      toast.error(errorMessage(err, "加载配置失败"))
      return null
    })
    if (cfg) setForm(cfg)
    setLoading(false)
  }, [])

  const loadStorage = useCallback(async () => {
    const stats = await api.getStorageStats().catch((err) => {
      toast.error(errorMessage(err, "加载存储统计失败"))
      return null
    })
    if (stats) setStorage(stats)
    setStorageLoading(false)
  }, [])

  useEffect(() => {
    // Kick off the initial fetch as an external subscription (microtask)
    // instead of a synchronous state update inside the effect body.
    void Promise.resolve()
      .then(() => loadConfig())
      .then(() => loadStorage())
  }, [loadConfig, loadStorage])

  const update = (patch: Partial<AppConfig>) => {
    setForm((prev) => (prev ? { ...prev, ...patch } : prev))
  }

  const handleSave = async () => {
    if (!form) return
    const frequency = Number(form.frequency)
    if (
      !Number.isFinite(frequency) ||
      frequency < FREQUENCY_MIN ||
      frequency > FREQUENCY_MAX
    ) {
      toast.error(`监控检测间隔需在 ${FREQUENCY_MIN} - ${FREQUENCY_MAX} 秒之间`)
      return
    }
    setSaving(true)
    try {
      const res = await api.updateConfig({ ...form, frequency })
      setForm((prev) => (prev ? { ...prev, frequency } : prev))
      toast.success(res.message || "配置已保存")
    } catch (err) {
      toast.error(errorMessage(err, "保存配置失败"))
    } finally {
      setSaving(false)
    }
  }

  const handleExport = () => {
    window.location.href = api.exportConfigUrl()
  }

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (file) {
      setPendingFile(file)
      setImportOpen(true)
    }
    event.target.value = ""
  }

  const confirmImport = async () => {
    if (!pendingFile) return
    setImporting(true)
    try {
      const res = await api.importConfigFile(pendingFile)
      toast.success(res.message || "配置导入成功")
      await Promise.all([loadConfig(), loadStorage()])
    } catch (err) {
      toast.error(errorMessage(err, "配置导入失败"))
    } finally {
      setImporting(false)
      setImportOpen(false)
      setPendingFile(null)
    }
  }

  const runCleanup = async (
    key: string,
    opts: { clear_logs?: boolean; clear_cf_cache?: boolean }
  ) => {
    setBusy(key)
    try {
      const res = await api.cleanupStorage(opts)
      setStorage(res.storage)
      const removed = Object.entries(res.removed ?? {})
        .filter(([, value]) => value > 0)
        .map(([name, value]) => `${name}: ${value}`)
        .join("，")
      toast.success(removed ? `清理完成（${removed}）` : "清理完成")
    } catch (err) {
      toast.error(errorMessage(err, "清理失败"))
    } finally {
      setBusy(null)
    }
  }

  if (loading && !form) {
    return (
      <div className="flex items-center justify-center p-10">
        <Spinner className="size-5" />
      </div>
    )
  }

  if (!form) {
    return (
      <Alert variant="destructive">
        <AlertTitle>无法加载配置</AlertTitle>
        <AlertDescription>请检查后端服务是否可用，然后重试。</AlertDescription>
      </Alert>
    )
  }

  const cf = storage?.cf_cache ?? null
  const logPercent =
    storage && storage.log_maxlen > 0
      ? Math.min(100, (storage.log_entries / storage.log_maxlen) * 100)
      : 0
  const knownPercent =
    storage && storage.max_known_products > 0
      ? Math.min(
          100,
          (storage.known_products_total / storage.max_known_products) * 100
        )
      : 0
  const cfPercent =
    cf && cf.max_entries > 0
      ? Math.min(100, (cf.entries / cf.max_entries) * 100)
      : 0

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <CardTitle>通知与轮询配置</CardTitle>
          <CardDescription>
            配置监控检测间隔与通知渠道，保存后立即生效。
          </CardDescription>
        </CardHeader>
        <CardContent>
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="frequency">监控检测间隔（秒）</FieldLabel>
              <Input
                id="frequency"
                type="number"
                min={FREQUENCY_MIN}
                max={FREQUENCY_MAX}
                value={form.frequency}
                onChange={(event) =>
                  update({ frequency: Number(event.target.value) })
                }
              />
              <FieldDescription>
                范围 {FREQUENCY_MIN} - {FREQUENCY_MAX} 秒。数值越小检测越频繁，
                但会占用更多网络与 CPU 资源。
              </FieldDescription>
              <div className="flex flex-wrap gap-2">
                {FREQUENCY_PRESETS.map((preset) => (
                  <Button
                    key={preset}
                    type="button"
                    size="sm"
                    variant={
                      Number(form.frequency) === preset ? "default" : "outline"
                    }
                    onClick={() => update({ frequency: preset })}
                  >
                    {preset}s
                  </Button>
                ))}
              </div>
            </Field>

            <Field>
              <FieldLabel>通知方式</FieldLabel>
              <ToggleGroup
                value={[form.notice_type]}
                onValueChange={(values) => {
                  if (values.length > 0) {
                    update({
                      notice_type: values[0] as AppConfig["notice_type"],
                    })
                  }
                }}
              >
                {NOTICE_TYPES.map((item) => (
                  <ToggleGroupItem key={item.value} value={item.value}>
                    {item.label}
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
              <FieldDescription>
                选择库存补货与新品通知的推送渠道。
              </FieldDescription>
            </Field>

            {form.notice_type === "telegram" && (
              <>
                <Field>
                  <FieldLabel htmlFor="telegrambot">Bot Token</FieldLabel>
                  <Input
                    id="telegrambot"
                    value={form.telegrambot}
                    onChange={(event) =>
                      update({ telegrambot: event.target.value })
                    }
                    placeholder="123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ"
                    autoComplete="off"
                  />
                  <FieldDescription>
                    在 @BotFather 创建的 Telegram 机器人 Token。
                  </FieldDescription>
                </Field>
                <Field>
                  <FieldLabel htmlFor="chat_id">Chat ID</FieldLabel>
                  <Input
                    id="chat_id"
                    value={form.chat_id}
                    onChange={(event) =>
                      update({ chat_id: event.target.value })
                    }
                    placeholder="123456789"
                    autoComplete="off"
                  />
                  <FieldDescription>
                    接收通知的会话 ID（个人用户或群组均可）。
                  </FieldDescription>
                </Field>
              </>
            )}

            {form.notice_type === "wechat" && (
              <Field>
                <FieldLabel htmlFor="wechat_key">息知 KEY</FieldLabel>
                <Input
                  id="wechat_key"
                  value={form.wechat_key}
                  onChange={(event) =>
                    update({ wechat_key: event.target.value })
                  }
                  placeholder="xxxxxxxxxxxxxxxxxxxx"
                  autoComplete="off"
                />
                <FieldDescription>
                  微信息知（xz.qqoq.net）推送 KEY，用于向微信发送通知。
                </FieldDescription>
              </Field>
            )}

            {form.notice_type === "custom" && (
              <Field>
                <FieldLabel htmlFor="custom_url">自定义通知 URL</FieldLabel>
                <Input
                  id="custom_url"
                  value={form.custom_url}
                  onChange={(event) =>
                    update({ custom_url: event.target.value })
                  }
                  placeholder="https://example.com/webhook"
                  autoComplete="off"
                />
                <FieldDescription>
                  系统会向该 URL 发送 POST 请求，请求体中的{" "}
                  <code className="font-mono">{"{message}"}</code>{" "}
                  会被替换为实际 通知内容。出于 SSRF
                  防护，仅允许访问公网地址，内网与环回地址 将被拒绝。
                </FieldDescription>
              </Field>
            )}
          </FieldGroup>
        </CardContent>
        <CardAction>
          <Button onClick={handleSave} disabled={saving}>
            {saving ? (
              <Spinner data-icon="inline-start" />
            ) : (
              <SaveIcon data-icon="inline-start" />
            )}
            保存配置
          </Button>
        </CardAction>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>配置备份与恢复</CardTitle>
          <CardDescription>
            导出当前完整配置为 JSON 文件，或从备份文件导入恢复。
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={handleExport}>
              <DownloadIcon data-icon="inline-start" />
              导出完整配置 (JSON)
            </Button>
            <Button
              variant="outline"
              onClick={() => fileInputRef.current?.click()}
            >
              <UploadIcon data-icon="inline-start" />
              导入配置文件 (JSON)
            </Button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".json"
              className="hidden"
              onChange={handleFileChange}
            />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>长期运行存储优化与清理</CardTitle>
          <CardDescription>
            查看各缓存与数据占用情况，并安全地清理内存日志与 Cloudflare 缓存。
          </CardDescription>
          <CardAction>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setStorageLoading(true)
                void loadStorage()
              }}
              disabled={storageLoading}
            >
              {storageLoading ? (
                <Spinner data-icon="inline-start" />
              ) : (
                <RefreshCwIcon data-icon="inline-start" />
              )}
              刷新统计
            </Button>
          </CardAction>
        </CardHeader>
        <CardContent className="flex flex-col gap-5">
          {storage ? (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="flex flex-col gap-1 rounded-lg border p-3">
                  <span className="text-xs text-muted-foreground">
                    配置文件大小
                  </span>
                  <span className="font-medium">
                    {formatBytes(storage.config_bytes)}
                  </span>
                  <span className="font-mono text-xs break-all text-muted-foreground">
                    {storage.config_path}
                  </span>
                </div>

                <div className="flex flex-col gap-1 rounded-lg border p-3">
                  <span className="text-xs text-muted-foreground">
                    数据目录总占用
                  </span>
                  <span className="font-medium">
                    {formatBytes(storage.data_dir_bytes)} ·{" "}
                    {storage.data_dir_files} 个文件
                  </span>
                  <span className="font-mono text-xs break-all text-muted-foreground">
                    {storage.data_dir}
                  </span>
                </div>

                <div className="flex flex-col gap-2 rounded-lg border p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs text-muted-foreground">
                      内存日志环形缓冲占用
                    </span>
                    <span className="text-xs tabular-nums">
                      {storage.log_entries} / {storage.log_maxlen}
                    </span>
                  </div>
                  <Progress value={logPercent} />
                </div>

                <div className="flex flex-col gap-2 rounded-lg border p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs text-muted-foreground">
                      新品监控已收录商品总数
                    </span>
                    <span className="text-xs tabular-nums">
                      {storage.known_products_total} /{" "}
                      {storage.max_known_products}
                    </span>
                  </div>
                  <Progress value={knownPercent} />
                </div>

                <div className="flex flex-col gap-2 rounded-lg border p-3 sm:col-span-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs text-muted-foreground">
                      Cloudflare cf_clearance 缓存
                    </span>
                    <span className="text-xs tabular-nums">
                      {cf ? cf.entries : 0} / {cf ? cf.max_entries : 0} · TTL{" "}
                      {cf ? cf.ttl : 0}s
                    </span>
                  </div>
                  <Progress value={cfPercent} />
                  <div className="flex flex-wrap gap-1.5">
                    {cf && cf.domains.length > 0 ? (
                      cf.domains.map((domain) => (
                        <Badge key={domain} variant="outline">
                          {domain}
                        </Badge>
                      ))
                    ) : (
                      <span className="text-xs text-muted-foreground">
                        暂无已缓存域名
                      </span>
                    )}
                  </div>
                </div>
              </div>

              <Separator />

              <div className="flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  disabled={busy !== null}
                  onClick={() => runCleanup("logs", { clear_logs: true })}
                >
                  {busy === "logs" ? (
                    <Spinner data-icon="inline-start" />
                  ) : (
                    <Trash2Icon data-icon="inline-start" />
                  )}
                  清空内存日志缓冲
                </Button>
                <Button
                  variant="outline"
                  disabled={busy !== null}
                  onClick={() => runCleanup("cf", { clear_cf_cache: true })}
                >
                  {busy === "cf" ? (
                    <Spinner data-icon="inline-start" />
                  ) : (
                    <Trash2Icon data-icon="inline-start" />
                  )}
                  清空 CF Clearance 缓存
                </Button>
                <Button
                  variant="destructive"
                  disabled={busy !== null}
                  onClick={() =>
                    runCleanup("all", {
                      clear_logs: true,
                      clear_cf_cache: true,
                    })
                  }
                >
                  {busy === "all" ? (
                    <Spinner data-icon="inline-start" />
                  ) : (
                    <Trash2Icon data-icon="inline-start" />
                  )}
                  一键清理全部缓存与裁剪历史数据
                </Button>
              </div>

              <Alert>
                <ShieldCheckIcon />
                <AlertTitle>长期运行存储保护已启用</AlertTitle>
                <AlertDescription>
                  <ul className="flex list-disc flex-col gap-1 pl-4">
                    <li>
                      <code className="font-mono">last_check</code> 仅更新内存，
                      避免每轮检测重写{" "}
                      <code className="font-mono">config.json</code>。
                    </li>
                    <li>
                      <code className="font-mono">known_products</code> 自动限制
                      单项最多 500 条，防止无限膨胀。
                    </li>
                    <li>
                      <code className="font-mono">cf_clearance</code> 缓存复用已
                      通过的 Cloudflare 质询，避免每周期重复拉起 Chromium 产生
                      临时文件。
                    </li>
                    <li>
                      Docker 容器日志轮转（
                      <code className="font-mono">
                        max-size: 10m, max-file: 3
                      </code>
                      ）、Nginx{" "}
                      <code className="font-mono">access_log off</code>、
                      FlareSolverr <code className="font-mono">/tmp</code>{" "}
                      <code className="font-mono">tmpfs</code> 内存盘与{" "}
                      <code className="font-mono">init: true</code>{" "}
                      僵尸进程回收。
                    </li>
                  </ul>
                </AlertDescription>
              </Alert>
            </>
          ) : (
            <div className="flex items-center justify-center p-6">
              <Spinner className="size-5" />
            </div>
          )}
        </CardContent>
      </Card>

      <AlertDialog open={importOpen} onOpenChange={setImportOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>确认导入配置？</AlertDialogTitle>
            <AlertDialogDescription>
              导入将使用 {pendingFile?.name ?? "所选文件"} 覆盖当前配置，此操作
              不可撤销。请确认已导出并备份当前配置。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>取消</AlertDialogCancel>
            <AlertDialogAction onClick={confirmImport} disabled={importing}>
              {importing ? <Spinner data-icon="inline-start" /> : null}
              确认导入
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

/* -------------------------------------------------------------------------- */
/*                                    Logs                                    */
/* -------------------------------------------------------------------------- */

type LogCategory = "all" | "monitor" | "watch" | "proxy" | "notify" | "error"

type BadgeVariant = "default" | "secondary" | "destructive" | "outline"

const CATEGORY_TAGS: Record<Exclude<LogCategory, "all">, string[]> = {
  monitor: ["监控"],
  watch: ["新品"],
  proxy: ["代理", "FlareSolverr", "CF缓存", "Xray"],
  notify: ["通知"],
  error: ["异常", "错误", "拦截", "安全"],
}

const CATEGORY_OPTIONS: Array<{ value: LogCategory; label: string }> = [
  { value: "all", label: "全部" },
  { value: "monitor", label: "库存 [监控]" },
  { value: "watch", label: "新品 [新品]" },
  { value: "proxy", label: "代理/CF [代理]" },
  { value: "notify", label: "通知 [通知]" },
  { value: "error", label: "异常 [异常]" },
]

function parseLog(message: string): { tag: string | null; text: string } {
  const match = message.match(/^\s*\[([^\]]+)\]\s*([\s\S]*)$/)
  if (match) {
    return { tag: match[1], text: match[2] }
  }
  return { tag: null, text: message }
}

function badgeVariantForTag(tag: string): BadgeVariant {
  if (CATEGORY_TAGS.error.includes(tag)) return "destructive"
  if (tag === "监控" || tag === "通知") return "secondary"
  if (tag === "新品") return "default"
  return "outline"
}

export function LogsView() {
  const [logs, setLogs] = useState<LogEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [paused, setPaused] = useState(false)
  const [category, setCategory] = useState<LogCategory>("all")
  const [keyword, setKeyword] = useState("")
  const [autoScroll, setAutoScroll] = useState(true)
  const [clearing, setClearing] = useState(false)

  const lastIdRef = useRef(0)
  const pausedRef = useRef(false)
  const scrollContainerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    pausedRef.current = paused
  }, [paused])

  const fetchLogs = useCallback(async () => {
    if (pausedRef.current) return
    const entries = await api.getLogs(lastIdRef.current).catch((err) => {
      setError(errorMessage(err, "日志获取失败"))
      return null
    })
    setLoading(false)
    if (entries === null) return
    if (entries.length > 0) {
      const maxId = entries.reduce(
        (acc, entry) => (entry.id > acc ? entry.id : acc),
        lastIdRef.current
      )
      lastIdRef.current = maxId
      setLogs((prev) => [...prev, ...entries].slice(-2000))
    }
    setError(null)
  }, [])

  useEffect(() => {
    // Initial fetch + polling subscribe to the backend log stream.
    void Promise.resolve().then(fetchLogs)
    const timer = window.setInterval(() => {
      void fetchLogs()
    }, 2000)
    return () => window.clearInterval(timer)
  }, [fetchLogs])

  const filteredLogs = useMemo(() => {
    const allowed = category === "all" ? null : CATEGORY_TAGS[category]
    const kw = keyword.trim().toLowerCase()
    return logs.filter((entry) => {
      const { tag } = parseLog(entry.message)
      if (allowed && (!tag || !allowed.includes(tag))) return false
      if (kw && !entry.message.toLowerCase().includes(kw)) return false
      return true
    })
  }, [logs, category, keyword])

  useEffect(() => {
    if (!autoScroll) return
    const viewport = scrollContainerRef.current?.querySelector<HTMLElement>(
      '[data-slot="scroll-area-viewport"]'
    )
    if (viewport) {
      viewport.scrollTop = viewport.scrollHeight
    }
  }, [filteredLogs, autoScroll])

  const handleClear = async () => {
    setClearing(true)
    try {
      await api.clearLogs()
      setLogs([])
      lastIdRef.current = 0
      setError(null)
      toast.success("日志已清空")
    } catch (err) {
      toast.error(errorMessage(err, "清空日志失败"))
    } finally {
      setClearing(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>实时日志</CardTitle>
        <CardDescription>
          {paused
            ? "轮询已暂停，点击“继续轮询”恢复。"
            : "每 2 秒增量拉取一次后端日志。"}
          {error ? ` · ${error}` : ""}
        </CardDescription>
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <ToggleGroup
            value={[category]}
            onValueChange={(values) => {
              if (values.length > 0) {
                setCategory(values[0] as LogCategory)
              }
            }}
          >
            {CATEGORY_OPTIONS.map((option) => (
              <ToggleGroupItem key={option.value} value={option.value}>
                {option.label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>

          <div className="w-56 max-w-full">
            <Input
              placeholder="搜索日志内容..."
              value={keyword}
              onChange={(event) => setKeyword(event.target.value)}
            />
          </div>

          <label className="flex items-center gap-2 text-sm">
            <Switch
              checked={autoScroll}
              onCheckedChange={(checked) => setAutoScroll(checked)}
            />
            自动滚动
          </label>

          <Button variant="outline" onClick={() => setPaused((prev) => !prev)}>
            {paused ? (
              <PlayIcon data-icon="inline-start" />
            ) : (
              <PauseIcon data-icon="inline-start" />
            )}
            {paused ? "继续轮询" : "暂停轮询"}
          </Button>

          <Button
            variant="destructive"
            onClick={handleClear}
            disabled={clearing}
          >
            {clearing ? (
              <Spinner data-icon="inline-start" />
            ) : (
              <Trash2Icon data-icon="inline-start" />
            )}
            清空日志
          </Button>
        </div>
      </CardHeader>
      <CardContent>
        {loading && logs.length === 0 ? (
          <div className="flex items-center justify-center p-10">
            <Spinner className="size-5" />
          </div>
        ) : filteredLogs.length === 0 ? (
          <Empty className="min-h-[240px] border">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <ScrollTextIcon />
              </EmptyMedia>
              <EmptyTitle>暂无日志</EmptyTitle>
              <EmptyDescription>
                {logs.length === 0
                  ? "等待新的日志产生。"
                  : "当前筛选条件下没有匹配的日志，试试调整分类或关键词。"}
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <div
            ref={scrollContainerRef}
            className="rounded-lg border bg-muted/30"
          >
            <ScrollArea className="h-[60vh]">
              <div className="flex flex-col p-3">
                {filteredLogs.map((entry) => {
                  const { tag, text } = parseLog(entry.message)
                  return (
                    <div
                      key={entry.id}
                      className="flex items-start gap-2 border-b border-border/50 py-1.5 font-mono text-xs last:border-b-0"
                    >
                      <span className="shrink-0 text-muted-foreground">
                        {entry.time}
                      </span>
                      {tag && (
                        <Badge
                          variant={badgeVariantForTag(tag)}
                          className="shrink-0"
                        >
                          {tag}
                        </Badge>
                      )}
                      <span className="min-w-0 flex-1 break-all whitespace-pre-wrap">
                        {text}
                      </span>
                    </div>
                  )
                })}
              </div>
            </ScrollArea>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
