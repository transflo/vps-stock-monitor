import * as React from "react"
import {
  ActivityIcon,
  CircleAlertIcon,
  CircleCheckIcon,
  CloudIcon,
  CpuIcon,
  DownloadIcon,
  GaugeIcon,
  GlobeIcon,
  LinkIcon,
  ListChecksIcon,
  NetworkIcon,
  PencilIcon,
  PlusIcon,
  RefreshCwIcon,
  RotateCwIcon,
  ServerIcon,
  ShieldCheckIcon,
  TerminalIcon,
  Trash2Icon,
  WandSparklesIcon,
  ZapIcon,
} from "lucide-react"
import { toast } from "sonner"

import { api } from "@/lib/api"
import { cn } from "@/lib/utils"
import type {
  NodeTestResult,
  ProxyConfig,
  ProxyMode,
  ProxyNode,
  ProxyStatusResponse,
  ProxyStrategy,
} from "@/types/api"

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
} from "@/components/ui/alert-dialog"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty"
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { Switch } from "@/components/ui/switch"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"

// ── shared helpers ───────────────────────────────────────────────────────────

type Rec = Record<string, unknown>
type BadgeVariant = React.ComponentProps<typeof Badge>["variant"]

// The credential field round-trips through the backend under this literal key
// (the flat "3x-ui manual" payload uses the raw field name for passwords).
const CREDENTIAL_KEY = "password"

interface Option {
  value: string
  label: string
}

function asRecord(value: unknown): Rec {
  return (value && typeof value === "object" ? value : {}) as Rec
}

function pickString(source: unknown, ...keys: string[]): string {
  const rec = asRecord(source)
  for (const key of keys) {
    const value = rec[key]
    if (typeof value === "string" && value) return value
  }
  return ""
}

function pickNumber(
  source: unknown,
  fallback: number,
  ...keys: string[]
): number {
  const rec = asRecord(source)
  for (const key of keys) {
    const value = rec[key]
    if (typeof value === "number" && Number.isFinite(value)) return value
    if (
      typeof value === "string" &&
      value.trim() !== "" &&
      !Number.isNaN(Number(value))
    ) {
      return Number(value)
    }
  }
  return fallback
}

function pickBool(
  source: unknown,
  fallback: boolean,
  ...keys: string[]
): boolean {
  const rec = asRecord(source)
  for (const key of keys) {
    const value = rec[key]
    if (typeof value === "boolean") return value
  }
  return fallback
}

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback
}

const PROTOCOL_OPTIONS: Option[] = [
  { value: "vless", label: "VLESS" },
  { value: "vmess", label: "VMess" },
  { value: "trojan", label: "Trojan" },
  { value: "shadowsocks", label: "Shadowsocks" },
  { value: "socks", label: "SOCKS" },
  { value: "http", label: "HTTP" },
  { value: "hysteria2", label: "Hysteria2" },
]

const MODE_OPTIONS: Option[] = [
  { value: "direct_first", label: "直连优先 · 异常切换代理" },
  { value: "failover", label: "代理优先 · 多IP故障转移" },
  { value: "proxy_only", label: "强制仅走代理池" },
  { value: "direct_only", label: "仅直连" },
]

const STRATEGY_OPTIONS: Option[] = [
  { value: "failover", label: "顺序故障转移 (failover)" },
  { value: "priority", label: "按优先级排序 (priority)" },
  { value: "least_latency", label: "最低延迟优先 (least_latency)" },
  { value: "round_robin", label: "轮询负载均衡 (round_robin)" },
  { value: "random", label: "随机负载均衡 (random)" },
]

const NETWORK_OPTIONS: Option[] = [
  { value: "tcp", label: "TCP" },
  { value: "ws", label: "WebSocket" },
  { value: "grpc", label: "gRPC" },
  { value: "httpupgrade", label: "HTTPUpgrade" },
  { value: "xhttp", label: "XHTTP / SplitHTTP" },
  { value: "kcp", label: "mKCP" },
  { value: "http", label: "HTTP/2" },
]

const SECURITY_OPTIONS: Option[] = [
  { value: "none", label: "无 (none)" },
  { value: "tls", label: "TLS" },
  { value: "reality", label: "REALITY" },
]

const FLOW_OPTIONS: Option[] = [
  { value: "", label: "无 (none)" },
  { value: "xtls-rprx-vision", label: "xtls-rprx-vision" },
  { value: "xtls-rprx-vision-udp443", label: "xtls-rprx-vision-udp443" },
]

const VMESS_SCY_OPTIONS: Option[] = [
  { value: "auto", label: "auto" },
  { value: "aes-128-gcm", label: "aes-128-gcm" },
  { value: "chacha20-poly1305", label: "chacha20-poly1305" },
  { value: "none", label: "none" },
  { value: "zero", label: "zero" },
]

const SS_METHOD_OPTIONS: Option[] = [
  { value: "2022-blake3-aes-128-gcm", label: "2022-blake3-aes-128-gcm" },
  { value: "2022-blake3-aes-256-gcm", label: "2022-blake3-aes-256-gcm" },
  {
    value: "2022-blake3-chacha20-poly1305",
    label: "2022-blake3-chacha20-poly1305",
  },
  { value: "aes-256-gcm", label: "aes-256-gcm" },
  { value: "aes-128-gcm", label: "aes-128-gcm" },
  { value: "chacha20-ietf-poly1305", label: "chacha20-ietf-poly1305" },
  { value: "xchacha20-ietf-poly1305", label: "xchacha20-ietf-poly1305" },
  { value: "none", label: "none" },
]

const FINGERPRINT_OPTIONS: Option[] = [
  { value: "chrome", label: "chrome" },
  { value: "firefox", label: "firefox" },
  { value: "safari", label: "safari" },
  { value: "ios", label: "ios" },
  { value: "edge", label: "edge" },
  { value: "random", label: "random" },
  { value: "randomized", label: "randomized" },
]

const XHTTP_MODE_OPTIONS: Option[] = [
  { value: "auto", label: "auto" },
  { value: "packet-up", label: "packet-up" },
  { value: "stream-up", label: "stream-up" },
  { value: "stream-one", label: "stream-one" },
]

const GRPC_MODE_OPTIONS: Option[] = [
  { value: "gun", label: "gun" },
  { value: "multi", label: "multi" },
]

const KCP_HEADER_OPTIONS: Option[] = [
  { value: "none", label: "none" },
  { value: "srtp", label: "srtp" },
  { value: "utp", label: "utp" },
  { value: "wechat-video", label: "wechat-video" },
  { value: "dtls", label: "dtls" },
  { value: "wireguard", label: "wireguard" },
]

const OBFS_OPTIONS: Option[] = [
  { value: "", label: "无 (none)" },
  { value: "salamander", label: "salamander" },
]

const PROTOCOL_LABELS: Record<string, string> = {
  vless: "VLESS",
  vmess: "VMess",
  trojan: "Trojan",
  shadowsocks: "Shadowsocks",
  socks: "SOCKS",
  http: "HTTP",
  hysteria2: "Hysteria2",
}

function protocolLabel(protocol: string): string {
  return PROTOCOL_LABELS[protocol] ?? protocol.toUpperCase()
}

function nodeStatusMeta(node: ProxyNode): {
  label: string
  variant: BadgeVariant
} {
  switch (node.status) {
    case "healthy":
      return { label: "正常", variant: "secondary" }
    case "degraded":
      return { label: "降级", variant: "outline" }
    case "down":
      return { label: "熔断冷却中", variant: "destructive" }
    default:
      return { label: "未测试", variant: "outline" }
  }
}

// ── reusable select field ────────────────────────────────────────────────────

function SelectField({
  id,
  value,
  items,
  onChange,
  disabled,
}: {
  id?: string
  value: string
  items: Option[]
  onChange: (value: string) => void
  disabled?: boolean
}) {
  return (
    <Select
      items={items}
      value={value}
      disabled={disabled}
      onValueChange={(next) => {
        if (next != null) onChange(String(next))
      }}
    >
      <SelectTrigger id={id} className="w-full">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectGroup>
          {items.map((item) => (
            <SelectItem key={item.value || "__none__"} value={item.value}>
              {item.label}
            </SelectItem>
          ))}
        </SelectGroup>
      </SelectContent>
    </Select>
  )
}

// ── outbound (3x-ui) form model ──────────────────────────────────────────────

interface OutboundForm {
  name: string
  protocol: string
  priority: number
  enabled: boolean
  address: string
  port: string
  uuid: string
  credential: string
  username: string
  flow: string
  alterId: number
  scy: string
  encryption: string
  method: string
  transportTls: boolean
  obfs: string
  obfsPassword: string
  network: string
  host: string
  path: string
  mode: string
  serviceName: string
  headerType: string
  security: string
  sni: string
  fingerprint: string
  alpn: string
  allowInsecure: boolean
  publicKey: string
  shortId: string
  spiderX: string
  muxEnabled: boolean
  muxConcurrency: number
}

const EMPTY_FORM: OutboundForm = {
  name: "",
  protocol: "vless",
  priority: 0,
  enabled: true,
  address: "",
  port: "443",
  uuid: "",
  credential: "",
  username: "",
  flow: "",
  alterId: 0,
  scy: "auto",
  encryption: "none",
  method: "aes-256-gcm",
  transportTls: false,
  obfs: "",
  obfsPassword: "",
  network: "tcp",
  host: "",
  path: "/",
  mode: "",
  serviceName: "",
  headerType: "none",
  security: "none",
  sni: "",
  fingerprint: "chrome",
  alpn: "",
  allowInsecure: false,
  publicKey: "",
  shortId: "",
  spiderX: "",
  muxEnabled: false,
  muxConcurrency: 8,
}

function formFromNode(node: ProxyNode): OutboundForm {
  const rec = node as unknown as Rec
  const alpnValue = rec["alpn"]
  const alpn = Array.isArray(alpnValue)
    ? alpnValue.map((v) => String(v)).join(",")
    : typeof alpnValue === "string"
      ? alpnValue
      : ""
  const rawPort = rec["port"]
  return {
    name: pickString(rec, "name"),
    protocol: pickString(rec, "protocol") || "vless",
    priority: pickNumber(rec, 0, "priority"),
    enabled: pickBool(rec, true, "enabled"),
    address: pickString(rec, "address"),
    port:
      rawPort === null || rawPort === undefined || rawPort === ""
        ? ""
        : String(rawPort),
    uuid: pickString(rec, "uuid"),
    credential: pickString(rec, CREDENTIAL_KEY, "passwd", "pass"),
    username: pickString(rec, "username", "user"),
    flow: pickString(rec, "flow"),
    alterId: pickNumber(rec, 0, "alterId", "alter_id"),
    scy: pickString(rec, "scy", "vmess_security") || "auto",
    encryption: pickString(rec, "encryption") || "none",
    method: pickString(rec, "method") || "aes-256-gcm",
    transportTls: pickBool(rec, false, "transport_tls", "transportTls"),
    obfs: pickString(rec, "obfs"),
    obfsPassword: pickString(rec, "obfsPassword", "obfs_password"),
    network: pickString(rec, "network") || "tcp",
    host: pickString(rec, "host"),
    path: pickString(rec, "path"),
    mode: pickString(rec, "mode"),
    serviceName: pickString(rec, "serviceName", "service_name"),
    headerType: pickString(rec, "headerType", "header_type") || "none",
    security: pickString(rec, "security") || "none",
    sni: pickString(rec, "sni"),
    fingerprint: pickString(rec, "fingerprint") || "chrome",
    alpn,
    allowInsecure: pickBool(rec, false, "allowInsecure", "allow_insecure"),
    publicKey: pickString(rec, "publicKey", "public_key"),
    shortId: pickString(rec, "shortId", "short_id"),
    spiderX: pickString(rec, "spiderX", "spider_x"),
    muxEnabled: pickBool(rec, false, "muxEnabled", "mux_enabled"),
    muxConcurrency: pickNumber(rec, 8, "muxConcurrency", "mux_concurrency"),
  }
}

function formToPayload(form: OutboundForm): Record<string, unknown> {
  const payload: Record<string, unknown> = {
    name: form.name.trim(),
    protocol: form.protocol,
    enabled: form.enabled,
    priority: Number.isFinite(form.priority) ? form.priority : 0,
    address: form.address.trim(),
    port: form.port.trim() === "" ? null : Number(form.port),
    source: "manual",
  }

  switch (form.protocol) {
    case "vless":
      payload.uuid = form.uuid.trim()
      payload.flow = form.flow
      payload.encryption = form.encryption || "none"
      break
    case "vmess":
      payload.uuid = form.uuid.trim()
      payload.alterId = form.alterId
      payload.scy = form.scy || "auto"
      break
    case "trojan":
      payload[CREDENTIAL_KEY] = form.credential
      if (form.flow) payload.flow = form.flow
      break
    case "shadowsocks":
      payload.method = form.method
      payload[CREDENTIAL_KEY] = form.credential
      break
    case "socks":
    case "http":
      payload.username = form.username
      payload[CREDENTIAL_KEY] = form.credential
      payload.transport_tls = form.transportTls
      break
    case "hysteria2":
      payload[CREDENTIAL_KEY] = form.credential
      payload.obfs = form.obfs
      payload.obfsPassword = form.obfsPassword
      break
    default:
      break
  }

  if (["vless", "vmess", "trojan", "shadowsocks"].includes(form.protocol)) {
    payload.network = form.network
    payload.security = form.security
    if (["ws", "httpupgrade", "xhttp", "http"].includes(form.network)) {
      payload.host = form.host
      payload.path = form.path
    }
    if (form.network === "xhttp" && form.mode) {
      payload.mode = form.mode
    }
    if (form.network === "grpc") {
      payload.serviceName = form.serviceName
      if (form.mode) payload.mode = form.mode
    }
    if (form.network === "kcp") {
      payload.headerType = form.headerType
    }
    if (form.security === "tls") {
      payload.sni = form.sni
      payload.fingerprint = form.fingerprint
      payload.alpn = form.alpn
        .split(",")
        .map((part) => part.trim())
        .filter(Boolean)
      payload.allowInsecure = form.allowInsecure
    } else if (form.security === "reality") {
      payload.sni = form.sni
      payload.fingerprint = form.fingerprint || "chrome"
      payload.publicKey = form.publicKey
      payload.shortId = form.shortId
      payload.spiderX = form.spiderX
    }
  }

  payload.muxEnabled = form.muxEnabled
  payload.muxConcurrency = form.muxConcurrency
  return payload
}

// ── 3x-ui outbound add/edit dialog ───────────────────────────────────────────

function OutboundDialog({
  open,
  onOpenChange,
  editing,
  onSaved,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  editing: ProxyNode | null
  onSaved: () => void
}) {
  const [form, setForm] = React.useState<OutboundForm>(EMPTY_FORM)
  const [tab, setTab] = React.useState("basic")
  const [quickLink, setQuickLink] = React.useState("")
  const [parsing, setParsing] = React.useState(false)
  const [submitting, setSubmitting] = React.useState(false)

  React.useEffect(() => {
    if (!open) return
    void Promise.resolve().then(() => {
      setForm(editing ? formFromNode(editing) : { ...EMPTY_FORM })
      setQuickLink("")
      setTab("basic")
    })
  }, [open, editing])

  const update = React.useCallback(
    <K extends keyof OutboundForm>(key: K, value: OutboundForm[K]) => {
      setForm((prev) => ({ ...prev, [key]: value }))
    },
    []
  )

  const handleQuickParse = async () => {
    const text = quickLink.trim()
    if (!text) {
      toast.error("请先粘贴节点链接")
      return
    }
    setParsing(true)
    try {
      const res = await api.parseProxyLinks(text)
      const node = res.nodes?.[0]
      if (!node) {
        toast.error("未能从链接解析出节点")
        return
      }
      setForm(formFromNode(node))
      toast.success("已解析链接并填充表单")
    } catch (err) {
      toast.error(errorMessage(err, "解析链接失败"))
    } finally {
      setParsing(false)
    }
  }

  const handleSubmit = async () => {
    if (!form.address.trim()) {
      toast.error("请填写服务器地址")
      setTab("basic")
      return
    }
    if (form.port.trim() !== "" && Number.isNaN(Number(form.port))) {
      toast.error("端口必须为数字")
      setTab("basic")
      return
    }
    setSubmitting(true)
    try {
      const payload = formToPayload(form)
      if (editing) {
        await api.updateProxyNode(editing.id, payload)
        toast.success("出站节点已更新")
      } else {
        await api.addProxyNode(payload)
        toast.success("出站节点已添加")
      }
      onOpenChange(false)
      onSaved()
    } catch (err) {
      toast.error(errorMessage(err, "保存节点失败"))
    } finally {
      setSubmitting(false)
    }
  }

  const isProxyProtocol = form.protocol === "socks" || form.protocol === "http"
  const showStream = ["vless", "vmess", "trojan", "shadowsocks"].includes(
    form.protocol
  )
  const showHostPath = ["ws", "httpupgrade", "xhttp", "http"].includes(
    form.network
  )

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[88vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>
            {editing ? "编辑出站节点" : "添加出站节点 (3x-ui)"}
          </DialogTitle>
          <DialogDescription>
            参考 3x-ui <code className="font-mono">panel/outbound</code>{" "}
            弹窗设计，支持手动填写或从分享链接一键解析填充。
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-col gap-2 rounded-lg border bg-muted/40 p-3">
          <Field orientation="horizontal">
            <FieldContent>
              <FieldLabel htmlFor="outbound-quick-link">
                从节点链接一键解析填充
              </FieldLabel>
              <FieldDescription>
                支持 vless / vmess / trojan / ss / socks5 / http / hy2
                链接，解析后自动填充下方全部字段。
              </FieldDescription>
            </FieldContent>
            <div className="flex w-full max-w-md items-center gap-2">
              <Input
                id="outbound-quick-link"
                value={quickLink}
                placeholder="vless://... 或 vmess://..."
                onChange={(e) => setQuickLink(e.target.value)}
              />
              <Button
                variant="secondary"
                disabled={parsing}
                onClick={handleQuickParse}
              >
                {parsing ? (
                  <Spinner data-icon="inline-start" />
                ) : (
                  <WandSparklesIcon data-icon="inline-start" />
                )}
                解析填充
              </Button>
            </div>
          </Field>
        </div>

        <Tabs
          value={tab}
          onValueChange={(next) => {
            if (typeof next === "string") setTab(next)
          }}
        >
          <TabsList>
            <TabsTrigger value="basic">基础与认证</TabsTrigger>
            {showStream ? (
              <TabsTrigger value="stream">传输配置 (Stream)</TabsTrigger>
            ) : null}
            {showStream ? (
              <TabsTrigger value="security">TLS / Reality 安全</TabsTrigger>
            ) : null}
            <TabsTrigger value="mux">Mux 多路复用</TabsTrigger>
          </TabsList>

          <TabsContent value="basic">
            <FieldGroup className="pt-2">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field className="sm:col-span-2">
                  <FieldLabel htmlFor="outbound-name">备注 / 名称</FieldLabel>
                  <Input
                    id="outbound-name"
                    value={form.name}
                    placeholder="例如：香港-01"
                    onChange={(e) => update("name", e.target.value)}
                  />
                </Field>

                <Field>
                  <FieldLabel htmlFor="outbound-protocol">协议</FieldLabel>
                  <SelectField
                    id="outbound-protocol"
                    value={form.protocol}
                    items={PROTOCOL_OPTIONS}
                    onChange={(v) => {
                      update("protocol", v)
                      if (v === "socks" || v === "http" || v === "hysteria2")
                        setTab("basic")
                    }}
                  />
                </Field>

                <Field>
                  <FieldLabel htmlFor="outbound-priority">优先级</FieldLabel>
                  <Input
                    id="outbound-priority"
                    type="number"
                    value={form.priority}
                    onChange={(e) =>
                      update("priority", Number(e.target.value) || 0)
                    }
                  />
                  <FieldDescription>
                    数值越小越优先，用于 priority 策略排序。
                  </FieldDescription>
                </Field>

                <Field className="sm:col-span-2" orientation="horizontal">
                  <FieldContent>
                    <FieldLabel htmlFor="outbound-enabled">
                      启用该节点
                    </FieldLabel>
                    <FieldDescription>
                      停用后不参与路由与故障转移。
                    </FieldDescription>
                  </FieldContent>
                  <Switch
                    id="outbound-enabled"
                    checked={form.enabled}
                    onCheckedChange={(checked) => update("enabled", checked)}
                  />
                </Field>

                <Field>
                  <FieldLabel htmlFor="outbound-address">
                    服务器地址 (IP / 域名)
                  </FieldLabel>
                  <Input
                    id="outbound-address"
                    value={form.address}
                    placeholder="1.2.3.4 或 example.com"
                    onChange={(e) => update("address", e.target.value)}
                  />
                </Field>

                <Field>
                  <FieldLabel htmlFor="outbound-port">端口</FieldLabel>
                  <Input
                    id="outbound-port"
                    type="number"
                    value={form.port}
                    placeholder="443"
                    onChange={(e) => update("port", e.target.value)}
                  />
                </Field>

                {form.protocol === "vless" ? (
                  <>
                    <Field>
                      <FieldLabel htmlFor="outbound-uuid">UUID / ID</FieldLabel>
                      <Input
                        id="outbound-uuid"
                        value={form.uuid}
                        onChange={(e) => update("uuid", e.target.value)}
                      />
                    </Field>
                    <Field>
                      <FieldLabel htmlFor="outbound-flow">Flow</FieldLabel>
                      <SelectField
                        id="outbound-flow"
                        value={form.flow}
                        items={FLOW_OPTIONS}
                        onChange={(v) => update("flow", v)}
                      />
                    </Field>
                    <Field className="sm:col-span-2">
                      <FieldLabel htmlFor="outbound-encryption">
                        加密 (encryption)
                      </FieldLabel>
                      <Input
                        id="outbound-encryption"
                        value={form.encryption}
                        readOnly
                      />
                      <FieldDescription>VLESS 固定使用 none。</FieldDescription>
                    </Field>
                  </>
                ) : null}

                {form.protocol === "vmess" ? (
                  <>
                    <Field>
                      <FieldLabel htmlFor="outbound-uuid">UUID / ID</FieldLabel>
                      <Input
                        id="outbound-uuid"
                        value={form.uuid}
                        onChange={(e) => update("uuid", e.target.value)}
                      />
                    </Field>
                    <Field>
                      <FieldLabel htmlFor="outbound-alterid">
                        额外 ID (alterId)
                      </FieldLabel>
                      <Input
                        id="outbound-alterid"
                        type="number"
                        value={form.alterId}
                        onChange={(e) =>
                          update("alterId", Number(e.target.value) || 0)
                        }
                      />
                    </Field>
                    <Field className="sm:col-span-2">
                      <FieldLabel htmlFor="outbound-scy">
                        加密方式 (scy)
                      </FieldLabel>
                      <SelectField
                        id="outbound-scy"
                        value={form.scy}
                        items={VMESS_SCY_OPTIONS}
                        onChange={(v) => update("scy", v)}
                      />
                    </Field>
                  </>
                ) : null}

                {form.protocol === "trojan" ? (
                  <>
                    <Field>
                      <FieldLabel htmlFor="outbound-credential">
                        密码
                      </FieldLabel>
                      <Input
                        id="outbound-credential"
                        value={form.credential}
                        onChange={(e) => update("credential", e.target.value)}
                      />
                    </Field>
                    <Field>
                      <FieldLabel htmlFor="outbound-flow">
                        Flow (可选)
                      </FieldLabel>
                      <SelectField
                        id="outbound-flow"
                        value={form.flow}
                        items={FLOW_OPTIONS}
                        onChange={(v) => update("flow", v)}
                      />
                    </Field>
                  </>
                ) : null}

                {form.protocol === "shadowsocks" ? (
                  <>
                    <Field>
                      <FieldLabel htmlFor="outbound-method">
                        加密方式 (method)
                      </FieldLabel>
                      <SelectField
                        id="outbound-method"
                        value={form.method}
                        items={SS_METHOD_OPTIONS}
                        onChange={(v) => update("method", v)}
                      />
                    </Field>
                    <Field>
                      <FieldLabel htmlFor="outbound-credential">
                        密码
                      </FieldLabel>
                      <Input
                        id="outbound-credential"
                        value={form.credential}
                        onChange={(e) => update("credential", e.target.value)}
                      />
                    </Field>
                  </>
                ) : null}

                {isProxyProtocol ? (
                  <>
                    <Field>
                      <FieldLabel htmlFor="outbound-username">
                        用户名 (可选)
                      </FieldLabel>
                      <Input
                        id="outbound-username"
                        value={form.username}
                        onChange={(e) => update("username", e.target.value)}
                      />
                    </Field>
                    <Field>
                      <FieldLabel htmlFor="outbound-credential">
                        密码 (可选)
                      </FieldLabel>
                      <Input
                        id="outbound-credential"
                        value={form.credential}
                        onChange={(e) => update("credential", e.target.value)}
                      />
                    </Field>
                    <Field className="sm:col-span-2" orientation="horizontal">
                      <FieldContent>
                        <FieldLabel htmlFor="outbound-transport-tls">
                          启用 HTTPS 代理 TLS
                        </FieldLabel>
                        <FieldDescription>
                          当上游为 https:// 代理时开启，Xray 将以 TLS
                          连接该代理。
                        </FieldDescription>
                      </FieldContent>
                      <Switch
                        id="outbound-transport-tls"
                        checked={form.transportTls}
                        onCheckedChange={(checked) =>
                          update("transportTls", checked)
                        }
                      />
                    </Field>
                  </>
                ) : null}

                {form.protocol === "hysteria2" ? (
                  <>
                    <Field>
                      <FieldLabel htmlFor="outbound-credential">
                        认证密码
                      </FieldLabel>
                      <Input
                        id="outbound-credential"
                        value={form.credential}
                        onChange={(e) => update("credential", e.target.value)}
                      />
                    </Field>
                    <Field>
                      <FieldLabel htmlFor="outbound-obfs">
                        混淆 (obfs)
                      </FieldLabel>
                      <SelectField
                        id="outbound-obfs"
                        value={form.obfs}
                        items={OBFS_OPTIONS}
                        onChange={(v) => update("obfs", v)}
                      />
                    </Field>
                    <Field className="sm:col-span-2">
                      <FieldLabel htmlFor="outbound-obfs-password">
                        混淆密码
                      </FieldLabel>
                      <Input
                        id="outbound-obfs-password"
                        value={form.obfsPassword}
                        onChange={(e) => update("obfsPassword", e.target.value)}
                      />
                    </Field>
                    <div className="sm:col-span-2">
                      <Alert>
                        <CircleAlertIcon />
                        <AlertTitle>hysteria2 仅保存配置</AlertTitle>
                        <AlertDescription>
                          内置 Xray-core 不支持 hysteria2
                          协议，无法通过本引擎执行该节点。配置会被完整保存以兼容订阅，
                          请使用 sing-box / hysteria 客户端运行。
                        </AlertDescription>
                      </Alert>
                    </div>
                  </>
                ) : null}
              </div>
            </FieldGroup>
          </TabsContent>

          {showStream ? (
            <TabsContent value="stream">
              <FieldGroup className="pt-2">
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field>
                    <FieldLabel htmlFor="outbound-network">
                      传输协议 (network)
                    </FieldLabel>
                    <SelectField
                      id="outbound-network"
                      value={form.network}
                      items={NETWORK_OPTIONS}
                      onChange={(v) => update("network", v)}
                    />
                  </Field>

                  {showHostPath ? (
                    <>
                      <Field>
                        <FieldLabel htmlFor="outbound-host">
                          Host 请求头
                        </FieldLabel>
                        <Input
                          id="outbound-host"
                          value={form.host}
                          placeholder="example.com"
                          onChange={(e) => update("host", e.target.value)}
                        />
                      </Field>
                      <Field>
                        <FieldLabel htmlFor="outbound-path">
                          路径 (path)
                        </FieldLabel>
                        <Input
                          id="outbound-path"
                          value={form.path}
                          placeholder="/"
                          onChange={(e) => update("path", e.target.value)}
                        />
                      </Field>
                    </>
                  ) : null}

                  {form.network === "xhttp" ? (
                    <Field className="sm:col-span-2">
                      <FieldLabel htmlFor="outbound-xhttp-mode">
                        xhttp mode
                      </FieldLabel>
                      <SelectField
                        id="outbound-xhttp-mode"
                        value={form.mode || "auto"}
                        items={XHTTP_MODE_OPTIONS}
                        onChange={(v) => update("mode", v)}
                      />
                    </Field>
                  ) : null}

                  {form.network === "grpc" ? (
                    <>
                      <Field>
                        <FieldLabel htmlFor="outbound-service-name">
                          gRPC ServiceName
                        </FieldLabel>
                        <Input
                          id="outbound-service-name"
                          value={form.serviceName}
                          onChange={(e) =>
                            update("serviceName", e.target.value)
                          }
                        />
                      </Field>
                      <Field>
                        <FieldLabel htmlFor="outbound-grpc-mode">
                          gRPC mode
                        </FieldLabel>
                        <SelectField
                          id="outbound-grpc-mode"
                          value={form.mode || "gun"}
                          items={GRPC_MODE_OPTIONS}
                          onChange={(v) => update("mode", v)}
                        />
                      </Field>
                    </>
                  ) : null}

                  {form.network === "kcp" ? (
                    <Field className="sm:col-span-2">
                      <FieldLabel htmlFor="outbound-header-type">
                        mKCP headerType
                      </FieldLabel>
                      <SelectField
                        id="outbound-header-type"
                        value={form.headerType}
                        items={KCP_HEADER_OPTIONS}
                        onChange={(v) => update("headerType", v)}
                      />
                    </Field>
                  ) : null}
                </div>
              </FieldGroup>
            </TabsContent>
          ) : null}

          {showStream ? (
            <TabsContent value="security">
              <FieldGroup className="pt-2">
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field className="sm:col-span-2">
                    <FieldLabel htmlFor="outbound-security">
                      传输安全 (security)
                    </FieldLabel>
                    <SelectField
                      id="outbound-security"
                      value={form.security}
                      items={SECURITY_OPTIONS}
                      onChange={(v) => update("security", v)}
                    />
                  </Field>

                  {form.security === "tls" ? (
                    <>
                      <Field>
                        <FieldLabel htmlFor="outbound-sni">
                          SNI 服务器名称
                        </FieldLabel>
                        <Input
                          id="outbound-sni"
                          value={form.sni}
                          placeholder="example.com"
                          onChange={(e) => update("sni", e.target.value)}
                        />
                      </Field>
                      <Field>
                        <FieldLabel htmlFor="outbound-fingerprint">
                          uTLS 指纹
                        </FieldLabel>
                        <SelectField
                          id="outbound-fingerprint"
                          value={form.fingerprint}
                          items={FINGERPRINT_OPTIONS}
                          onChange={(v) => update("fingerprint", v)}
                        />
                      </Field>
                      <Field>
                        <FieldLabel htmlFor="outbound-alpn">
                          ALPN (逗号分隔)
                        </FieldLabel>
                        <Input
                          id="outbound-alpn"
                          value={form.alpn}
                          placeholder="h2,http/1.1"
                          onChange={(e) => update("alpn", e.target.value)}
                        />
                      </Field>
                      <Field orientation="horizontal">
                        <FieldContent>
                          <FieldLabel htmlFor="outbound-allow-insecure">
                            允许不安全证书
                          </FieldLabel>
                          <FieldDescription>
                            跳过证书校验 (allowInsecure)。
                          </FieldDescription>
                        </FieldContent>
                        <Switch
                          id="outbound-allow-insecure"
                          checked={form.allowInsecure}
                          onCheckedChange={(checked) =>
                            update("allowInsecure", checked)
                          }
                        />
                      </Field>
                    </>
                  ) : null}

                  {form.security === "reality" ? (
                    <>
                      <Field>
                        <FieldLabel htmlFor="outbound-sni">
                          ServerName / SNI
                        </FieldLabel>
                        <Input
                          id="outbound-sni"
                          value={form.sni}
                          placeholder="www.microsoft.com"
                          onChange={(e) => update("sni", e.target.value)}
                        />
                      </Field>
                      <Field>
                        <FieldLabel htmlFor="outbound-fingerprint">
                          uTLS 指纹
                        </FieldLabel>
                        <SelectField
                          id="outbound-fingerprint"
                          value={form.fingerprint}
                          items={FINGERPRINT_OPTIONS}
                          onChange={(v) => update("fingerprint", v)}
                        />
                      </Field>
                      <Field>
                        <FieldLabel htmlFor="outbound-public-key">
                          PublicKey (pbk)
                        </FieldLabel>
                        <Input
                          id="outbound-public-key"
                          value={form.publicKey}
                          onChange={(e) => update("publicKey", e.target.value)}
                        />
                      </Field>
                      <Field>
                        <FieldLabel htmlFor="outbound-short-id">
                          ShortId (sid)
                        </FieldLabel>
                        <Input
                          id="outbound-short-id"
                          value={form.shortId}
                          onChange={(e) => update("shortId", e.target.value)}
                        />
                      </Field>
                      <Field className="sm:col-span-2">
                        <FieldLabel htmlFor="outbound-spider-x">
                          SpiderX (spx)
                        </FieldLabel>
                        <Input
                          id="outbound-spider-x"
                          value={form.spiderX}
                          placeholder="/"
                          onChange={(e) => update("spiderX", e.target.value)}
                        />
                      </Field>
                    </>
                  ) : null}
                </div>
              </FieldGroup>
            </TabsContent>
          ) : null}

          <TabsContent value="mux">
            <FieldGroup className="pt-2">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field className="sm:col-span-2" orientation="horizontal">
                  <FieldContent>
                    <FieldLabel htmlFor="outbound-mux-enabled">
                      启用 Mux 多路复用
                    </FieldLabel>
                    <FieldDescription>
                      复用底层连接，降低握手开销。
                    </FieldDescription>
                  </FieldContent>
                  <Switch
                    id="outbound-mux-enabled"
                    checked={form.muxEnabled}
                    onCheckedChange={(checked) => update("muxEnabled", checked)}
                  />
                </Field>
                <Field className="sm:col-span-2">
                  <FieldLabel htmlFor="outbound-mux-concurrency">
                    Mux 并发数 (concurrency)
                  </FieldLabel>
                  <Input
                    id="outbound-mux-concurrency"
                    type="number"
                    value={form.muxConcurrency}
                    disabled={!form.muxEnabled}
                    onChange={(e) =>
                      update("muxConcurrency", Number(e.target.value) || 8)
                    }
                  />
                  <FieldDescription>默认 8。</FieldDescription>
                </Field>
              </div>
            </FieldGroup>
          </TabsContent>
        </Tabs>

        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>取消</DialogClose>
          <Button disabled={submitting} onClick={handleSubmit}>
            {submitting ? <Spinner data-icon="inline-start" /> : null}
            {editing ? "保存修改" : "添加节点"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ── batch import dialog ──────────────────────────────────────────────────────

function ImportDialog({
  open,
  onOpenChange,
  onImported,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onImported: () => void
}) {
  const [text, setText] = React.useState("")
  const [preview, setPreview] = React.useState<ProxyNode[]>([])
  const [parsing, setParsing] = React.useState(false)
  const [importing, setImporting] = React.useState(false)

  React.useEffect(() => {
    if (!open) return
    void Promise.resolve().then(() => {
      setText("")
      setPreview([])
    })
  }, [open])

  const handlePreview = async () => {
    const value = text.trim()
    if (!value) {
      toast.error("请先粘贴链接或订阅内容")
      return
    }
    setParsing(true)
    try {
      const res = await api.parseProxyLinks(value)
      setPreview(res.nodes ?? [])
      toast.success(`已解析出 ${res.count ?? res.nodes?.length ?? 0} 个节点`)
    } catch (err) {
      toast.error(errorMessage(err, "解析失败"))
    } finally {
      setParsing(false)
    }
  }

  const handleImport = async () => {
    const value = text.trim()
    if (!value) {
      toast.error("请先粘贴链接或订阅内容")
      return
    }
    setImporting(true)
    try {
      const res = await api.importProxyLinks(value)
      toast.success(res.message || `已导入 ${res.count} 个节点`)
      onOpenChange(false)
      onImported()
    } catch (err) {
      toast.error(errorMessage(err, "导入失败"))
    } finally {
      setImporting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[88vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>一键导入链接 / 订阅</DialogTitle>
          <DialogDescription>
            支持 <code className="font-mono">vless://</code>、
            <code className="font-mono">vmess://</code>、
            <code className="font-mono">trojan://</code>、
            <code className="font-mono">ss://</code>、
            <code className="font-mono">socks5://</code>、
            <code className="font-mono">http://</code>、
            <code className="font-mono">hy2://</code> 以及 Base64
            订阅文本，每行一条。
          </DialogDescription>
        </DialogHeader>

        <FieldGroup>
          <Field>
            <FieldLabel htmlFor="import-text">链接 / 订阅内容</FieldLabel>
            <Textarea
              id="import-text"
              value={text}
              rows={8}
              placeholder={
                "vless://...\nvmess://...\ntrojan://...\n或整段 Base64 订阅"
              }
              onChange={(e) => setText(e.target.value)}
            />
            <FieldDescription>
              可先点击“预览解析”确认结果，再执行导入。
            </FieldDescription>
          </Field>
        </FieldGroup>

        {preview.length > 0 ? (
          <div className="flex flex-col gap-2 rounded-lg border bg-muted/40 p-3">
            <div className="flex items-center gap-2 text-sm font-medium">
              <ListChecksIcon className="size-4" />
              预览（{preview.length} 个节点）
            </div>
            <div className="flex flex-wrap gap-1.5">
              {preview.slice(0, 24).map((node, index) => (
                <Badge
                  key={`${node.address}-${node.port}-${index}`}
                  variant="outline"
                >
                  {protocolLabel(node.protocol)}
                  <span className="text-muted-foreground">
                    {node.name || `${node.address}:${node.port ?? ""}`}
                  </span>
                </Badge>
              ))}
              {preview.length > 24 ? (
                <Badge variant="secondary">+{preview.length - 24} 更多</Badge>
              ) : null}
            </div>
          </div>
        ) : null}

        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>取消</DialogClose>
          <Button
            variant="secondary"
            disabled={parsing}
            onClick={handlePreview}
          >
            {parsing ? (
              <Spinner data-icon="inline-start" />
            ) : (
              <ListChecksIcon data-icon="inline-start" />
            )}
            预览解析
          </Button>
          <Button disabled={importing} onClick={handleImport}>
            {importing ? (
              <Spinner data-icon="inline-start" />
            ) : (
              <DownloadIcon data-icon="inline-start" />
            )}
            导入
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ── proxy pool policy form ───────────────────────────────────────────────────

interface ProxyConfigForm {
  enabled: boolean
  mode: string
  strategy: string
  failure_threshold: number
  cooldown_seconds: number
  allow_direct_fallback: boolean
  flaresolverr_url: string
  flaresolverr_use_proxy: boolean
}

const DEFAULT_CONFIG_FORM: ProxyConfigForm = {
  enabled: true,
  mode: "direct_first",
  strategy: "failover",
  failure_threshold: 3,
  cooldown_seconds: 300,
  allow_direct_fallback: true,
  flaresolverr_url: "",
  flaresolverr_use_proxy: false,
}

function configFromStatus(res: ProxyStatusResponse): ProxyConfigForm {
  const cfg = (res.config ?? {}) as Partial<ProxyConfig>
  return {
    enabled: cfg.enabled ?? DEFAULT_CONFIG_FORM.enabled,
    mode: cfg.mode ?? DEFAULT_CONFIG_FORM.mode,
    strategy: cfg.strategy ?? DEFAULT_CONFIG_FORM.strategy,
    failure_threshold:
      cfg.failure_threshold ?? DEFAULT_CONFIG_FORM.failure_threshold,
    cooldown_seconds:
      cfg.cooldown_seconds ?? DEFAULT_CONFIG_FORM.cooldown_seconds,
    allow_direct_fallback:
      cfg.allow_direct_fallback ?? DEFAULT_CONFIG_FORM.allow_direct_fallback,
    flaresolverr_url:
      cfg.flaresolverr_url ?? DEFAULT_CONFIG_FORM.flaresolverr_url,
    flaresolverr_use_proxy:
      cfg.flaresolverr_use_proxy ?? DEFAULT_CONFIG_FORM.flaresolverr_use_proxy,
  }
}

// ── main view ────────────────────────────────────────────────────────────────

export function ProxyOutboundView() {
  const [status, setStatus] = React.useState<ProxyStatusResponse | null>(null)
  const [nodes, setNodes] = React.useState<ProxyNode[]>([])
  const [loading, setLoading] = React.useState(true)
  const [refreshing, setRefreshing] = React.useState(false)
  const [testingAll, setTestingAll] = React.useState(false)
  const [testingIds, setTestingIds] = React.useState<Record<string, boolean>>(
    {}
  )
  const [restartingXray, setRestartingXray] = React.useState(false)
  const [savingConfig, setSavingConfig] = React.useState(false)
  const [configForm, setConfigForm] =
    React.useState<ProxyConfigForm>(DEFAULT_CONFIG_FORM)
  const [dialogOpen, setDialogOpen] = React.useState(false)
  const [editingNode, setEditingNode] = React.useState<ProxyNode | null>(null)
  const [importOpen, setImportOpen] = React.useState(false)
  const [deleteTarget, setDeleteTarget] = React.useState<ProxyNode | null>(null)
  const [deleting, setDeleting] = React.useState(false)
  const [stderrOpen, setStderrOpen] = React.useState(false)

  const configLoadedRef = React.useRef(false)

  const applyStatus = React.useCallback(
    (res: ProxyStatusResponse, nodeList: ProxyNode[], forceConfig: boolean) => {
      setStatus(res)
      setNodes(nodeList)
      if (forceConfig || !configLoadedRef.current) {
        setConfigForm(configFromStatus(res))
        configLoadedRef.current = true
      }
    },
    []
  )

  const loadStatus = React.useCallback(
    async (showSpinner: boolean, forceConfig = false) => {
      if (showSpinner) setLoading(true)
      else setRefreshing(true)
      try {
        const [statusRes, nodeList] = await Promise.all([
          api.getProxyStatus(),
          api.getProxyNodes().catch(() => [] as ProxyNode[]),
        ])
        const list =
          nodeList.length > 0 ? nodeList : (statusRes.pool?.nodes ?? [])
        applyStatus(statusRes, list, forceConfig)
      } catch (err) {
        toast.error(errorMessage(err, "加载代理池状态失败"))
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [applyStatus]
  )

  React.useEffect(() => {
    void Promise.resolve().then(() => loadStatus(true))
  }, [loadStatus])

  React.useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void loadStatus(false)
    }, 15000)
    return () => window.clearInterval(timer)
  }, [loadStatus])

  const xray = status?.pool?.xray ?? null
  const fetcher = status?.fetcher ?? null
  const cfCache = fetcher?.cf_cache ?? null
  const counts = status?.pool?.counts ?? {
    total: status?.node_count ?? nodes.length,
    enabled: nodes.filter((n) => n.enabled).length,
    healthy: nodes.filter((n) => n.status === "healthy").length,
  }
  const boundPorts = xray?.ports ? Object.keys(xray.ports).length : 0
  const stderrTail = xray?.stderr_tail ?? []

  const handleSaveConfig = async () => {
    setSavingConfig(true)
    try {
      const payload: Partial<ProxyConfig> = {
        enabled: configForm.enabled,
        mode: configForm.mode as ProxyMode,
        strategy: configForm.strategy as ProxyStrategy,
        failure_threshold: Math.max(
          1,
          Number(configForm.failure_threshold) || 1
        ),
        cooldown_seconds: Math.max(0, Number(configForm.cooldown_seconds) || 0),
        allow_direct_fallback: configForm.allow_direct_fallback,
        flaresolverr_url: configForm.flaresolverr_url.trim(),
        flaresolverr_use_proxy: configForm.flaresolverr_use_proxy,
      }
      const res = await api.updateProxyConfig(payload)
      toast.success(res.message || "代理配置已更新")
      await loadStatus(false, true)
    } catch (err) {
      toast.error(errorMessage(err, "保存代理配置失败"))
    } finally {
      setSavingConfig(false)
    }
  }

  const handleRestartXray = async () => {
    setRestartingXray(true)
    try {
      const res = await api.restartXray()
      toast.success(res.message || "Xray 已重启")
      await loadStatus(false)
    } catch (err) {
      toast.error(errorMessage(err, "重启 Xray 失败"))
    } finally {
      setRestartingXray(false)
    }
  }

  const handleToggleNode = async (node: ProxyNode, enabled: boolean) => {
    setNodes((prev) =>
      prev.map((n) => (n.id === node.id ? { ...n, enabled } : n))
    )
    try {
      await api.updateProxyNode(node.id, { enabled })
      toast.success(enabled ? "节点已启用" : "节点已停用")
    } catch (err) {
      setNodes((prev) =>
        prev.map((n) => (n.id === node.id ? { ...n, enabled: !enabled } : n))
      )
      toast.error(errorMessage(err, "更新节点状态失败"))
    }
  }

  const handleTestNode = async (node: ProxyNode) => {
    setTestingIds((prev) => ({ ...prev, [node.id]: true }))
    try {
      const res = await api.testProxyNode(node.id)
      const result: NodeTestResult = res.result
      if (result?.ok) {
        toast.success(
          `${node.name || node.address} 正常 · ${Math.round(result.latency_ms ?? 0)}ms${
            result.exit_ip ? ` · ${result.exit_ip}` : ""
          }`
        )
      } else {
        toast.error(
          `${node.name || node.address} 测试失败：${result?.error ?? "未知错误"}`
        )
      }
      await loadStatus(false)
    } catch (err) {
      toast.error(errorMessage(err, "测速失败"))
    } finally {
      setTestingIds((prev) => {
        const next = { ...prev }
        delete next[node.id]
        return next
      })
    }
  }

  const handleTestAll = async () => {
    setTestingAll(true)
    try {
      const res = await api.testAllProxyNodes()
      const results = res.results ?? []
      const ok = results.filter((r) => r.ok).length
      toast.success(`批量测速完成：${ok}/${results.length} 个节点可用`)
      await loadStatus(false)
    } catch (err) {
      toast.error(errorMessage(err, "批量测速失败"))
    } finally {
      setTestingAll(false)
    }
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await api.deleteProxyNode(deleteTarget.id)
      toast.success("节点已删除")
      setDeleteTarget(null)
      await loadStatus(false)
    } catch (err) {
      toast.error(errorMessage(err, "删除节点失败"))
    } finally {
      setDeleting(false)
    }
  }

  const openCreate = () => {
    setEditingNode(null)
    setDialogOpen(true)
  }

  const openEdit = (node: ProxyNode) => {
    setEditingNode(node)
    setDialogOpen(true)
  }

  return (
    <div className="flex flex-col gap-6">
      {/* Overview cards */}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <NetworkIcon className="size-4" />
              出站节点总览
            </CardTitle>
            <CardDescription>Multi-IP Proxy Pool 实时健康态势</CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-3 gap-3">
            <div className="flex flex-col gap-1 rounded-lg border bg-muted/40 p-3">
              <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <ServerIcon className="size-3.5" />
                总数
              </span>
              <span className="text-2xl font-semibold">{counts.total}</span>
            </div>
            <div className="flex flex-col gap-1 rounded-lg border bg-muted/40 p-3">
              <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <CircleCheckIcon className="size-3.5" />
                已启用
              </span>
              <span className="text-2xl font-semibold">{counts.enabled}</span>
            </div>
            <div className="flex flex-col gap-1 rounded-lg border bg-muted/40 p-3">
              <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <ActivityIcon className="size-3.5" />
                健康
              </span>
              <span className="text-2xl font-semibold">{counts.healthy}</span>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <CpuIcon className="size-4" />
              Xray-core 引擎
            </CardTitle>
            <CardDescription>本地入站端口与出站执行能力</CardDescription>
            <CardAction>
              <Badge variant={xray?.running ? "secondary" : "outline"}>
                {xray?.running
                  ? "运行中"
                  : xray?.available
                    ? "未运行"
                    : "不可用"}
              </Badge>
            </CardAction>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 text-sm">
            <div className="grid grid-cols-2 gap-3">
              <div className="flex flex-col gap-0.5">
                <span className="text-xs text-muted-foreground">PID</span>
                <span className="font-mono text-xs">{xray?.pid ?? "—"}</span>
              </div>
              <div className="flex flex-col gap-0.5">
                <span className="text-xs text-muted-foreground">可用性</span>
                <span className="font-mono text-xs">
                  {xray
                    ? xray.available
                      ? "available"
                      : "missing binary"
                    : "—"}
                </span>
              </div>
              <div className="flex flex-col gap-0.5">
                <span className="text-xs text-muted-foreground">
                  本地端口映射
                </span>
                <span className="font-mono text-xs">{boundPorts} 个</span>
              </div>
              <div className="flex flex-col gap-0.5">
                <span className="text-xs text-muted-foreground">二进制</span>
                <span
                  className="truncate font-mono text-xs"
                  title={xray?.binary ?? ""}
                >
                  {xray?.binary ?? "—"}
                </span>
              </div>
            </div>
            <p className="text-xs text-muted-foreground">
              {xray?.message ?? "尚未获取到引擎状态"}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={restartingXray}
                onClick={handleRestartXray}
              >
                {restartingXray ? (
                  <Spinner data-icon="inline-start" />
                ) : (
                  <RotateCwIcon data-icon="inline-start" />
                )}
                重启 Xray
              </Button>
              <Button
                variant="ghost"
                size="sm"
                disabled={stderrTail.length === 0}
                onClick={() => setStderrOpen(true)}
              >
                <TerminalIcon data-icon="inline-start" />
                查看错误输出
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <CloudIcon className="size-4" />
              FlareSolverr & CF Clearance
            </CardTitle>
            <CardDescription>
              Cloudflare 过盾与 cf_clearance 缓存
            </CardDescription>
            <CardAction>
              <Badge
                variant={
                  fetcher?.flaresolverr_use_proxy ? "secondary" : "outline"
                }
              >
                {fetcher?.flaresolverr_use_proxy ? "代理过盾" : "直连过盾"}
              </Badge>
            </CardAction>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 text-sm">
            <div className="flex flex-col gap-0.5">
              <span className="text-xs text-muted-foreground">
                FlareSolverr 服务地址
              </span>
              <span
                className="truncate font-mono text-xs"
                title={fetcher?.flaresolverr_url ?? ""}
              >
                {fetcher?.flaresolverr_url || "未配置"}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="flex flex-col gap-0.5">
                <span className="text-xs text-muted-foreground">缓存条目</span>
                <span className="font-mono text-xs">
                  {cfCache
                    ? `${cfCache.entries} / ${cfCache.max_entries}`
                    : "—"}
                </span>
              </div>
              <div className="flex flex-col gap-0.5">
                <span className="text-xs text-muted-foreground">TTL</span>
                <span className="font-mono text-xs">
                  {cfCache ? `${cfCache.ttl}s` : "—"}
                </span>
              </div>
            </div>
            <div className="flex flex-col gap-1">
              <span className="text-xs text-muted-foreground">已缓存域名</span>
              {cfCache && cfCache.domains.length > 0 ? (
                <div className="flex flex-wrap gap-1">
                  {cfCache.domains.map((domain) => (
                    <Badge key={domain} variant="outline">
                      <GlobeIcon data-icon="inline-start" />
                      {domain}
                    </Badge>
                  ))}
                </div>
              ) : (
                <span className="text-xs text-muted-foreground">暂无缓存</span>
              )}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Architecture coordination alert */}
      <Alert>
        <ShieldCheckIcon />
        <AlertTitle>多IP代理池与 FlareSolverr 协同工作方式</AlertTitle>
        <AlertDescription>
          <p>
            常规请求按所选路由模式（
            <code className="font-mono">direct_first</code> /{" "}
            <code className="font-mono">failover</code> /{" "}
            <code className="font-mono">proxy_only</code> /{" "}
            <code className="font-mono">direct_only</code>）与策略（
            <code className="font-mono">failover</code> /{" "}
            <code className="font-mono">priority</code> /{" "}
            <code className="font-mono">least_latency</code> /{" "}
            <code className="font-mono">round_robin</code> /{" "}
            <code className="font-mono">random</code>）执行，遇到超时、 429 或
            5xx 时自动切换到下一个健康 IP
            节点，并在连续失败达到熔断阈值（failure_threshold）后触发单节点熔断冷却。
          </p>
          <p>
            当检测到 Cloudflare 5s / WAF 挑战（HTTP 403/503）时，抓取器会升级到
            FlareSolverr：若启用了
            flaresolverr_use_proxy，则携带当前活动代理节点过盾（失败自动回退直连），并将解出的{" "}
            <code className="font-mono">cf_clearance</code> Cookie 与 User-Agent
            按域名缓存，后续 requests 周期直接复用， 无需每次都启动 Chromium。
          </p>
        </AlertDescription>
      </Alert>

      {/* Policy configuration */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <ShieldCheckIcon className="size-4" />
            代理池 & FlareSolverr 策略配置
          </CardTitle>
          <CardDescription>路由模式、故障转移策略与过盾参数</CardDescription>
          <CardAction>
            <Badge variant={configForm.enabled ? "secondary" : "outline"}>
              {configForm.enabled ? "代理池已启用" : "代理池已停用"}
            </Badge>
          </CardAction>
        </CardHeader>
        <CardContent>
          <FieldGroup>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field className="sm:col-span-2" orientation="horizontal">
                <FieldContent>
                  <FieldLabel htmlFor="cfg-enabled">启用代理池</FieldLabel>
                  <FieldDescription>
                    关闭后所有请求均按直连处理，忽略出站节点。
                  </FieldDescription>
                </FieldContent>
                <Switch
                  id="cfg-enabled"
                  checked={configForm.enabled}
                  onCheckedChange={(checked) =>
                    setConfigForm((prev) => ({ ...prev, enabled: checked }))
                  }
                />
              </Field>

              <Field>
                <FieldLabel htmlFor="cfg-mode">路由模式 (mode)</FieldLabel>
                <SelectField
                  id="cfg-mode"
                  value={configForm.mode}
                  items={MODE_OPTIONS}
                  onChange={(v) =>
                    setConfigForm((prev) => ({ ...prev, mode: v }))
                  }
                />
                <FieldDescription>决定直连与代理的优先关系。</FieldDescription>
              </Field>

              <Field>
                <FieldLabel htmlFor="cfg-strategy">
                  节点选择策略 (strategy)
                </FieldLabel>
                <SelectField
                  id="cfg-strategy"
                  value={configForm.strategy}
                  items={STRATEGY_OPTIONS}
                  onChange={(v) =>
                    setConfigForm((prev) => ({ ...prev, strategy: v }))
                  }
                />
                <FieldDescription>多节点时的调度与排序方式。</FieldDescription>
              </Field>

              <Field>
                <FieldLabel htmlFor="cfg-failure-threshold">
                  连续失败熔断阈值
                </FieldLabel>
                <Input
                  id="cfg-failure-threshold"
                  type="number"
                  min={1}
                  value={configForm.failure_threshold}
                  onChange={(e) =>
                    setConfigForm((prev) => ({
                      ...prev,
                      failure_threshold: Number(e.target.value) || 0,
                    }))
                  }
                />
                <FieldDescription>
                  同一节点连续失败次数，默认 3。
                </FieldDescription>
              </Field>

              <Field>
                <FieldLabel htmlFor="cfg-cooldown">
                  熔断冷却恢复时间 (秒)
                </FieldLabel>
                <Input
                  id="cfg-cooldown"
                  type="number"
                  min={0}
                  value={configForm.cooldown_seconds}
                  onChange={(e) =>
                    setConfigForm((prev) => ({
                      ...prev,
                      cooldown_seconds: Number(e.target.value) || 0,
                    }))
                  }
                />
                <FieldDescription>
                  熔断后多久重新纳入调度，默认 300。
                </FieldDescription>
              </Field>

              <Field className="sm:col-span-2" orientation="horizontal">
                <FieldContent>
                  <FieldLabel htmlFor="cfg-direct-fallback">
                    所有代理不可用时回退直连
                  </FieldLabel>
                  <FieldDescription>
                    允许在代理池全部熔断时直接访问目标站点。
                  </FieldDescription>
                </FieldContent>
                <Switch
                  id="cfg-direct-fallback"
                  checked={configForm.allow_direct_fallback}
                  onCheckedChange={(checked) =>
                    setConfigForm((prev) => ({
                      ...prev,
                      allow_direct_fallback: checked,
                    }))
                  }
                />
              </Field>

              <Field>
                <FieldLabel htmlFor="cfg-flaresolverr-url">
                  FlareSolverr 服务地址
                </FieldLabel>
                <Input
                  id="cfg-flaresolverr-url"
                  value={configForm.flaresolverr_url}
                  placeholder="http://flaresolverr:8191"
                  onChange={(e) =>
                    setConfigForm((prev) => ({
                      ...prev,
                      flaresolverr_url: e.target.value,
                    }))
                  }
                />
                <FieldDescription>
                  例如 http://flaresolverr:8191。
                </FieldDescription>
              </Field>

              <Field orientation="horizontal">
                <FieldContent>
                  <FieldLabel htmlFor="cfg-flaresolverr-proxy">
                    FlareSolverr 优先通过代理节点过盾
                  </FieldLabel>
                  <FieldDescription>失败时自动回退直连。</FieldDescription>
                </FieldContent>
                <Switch
                  id="cfg-flaresolverr-proxy"
                  checked={configForm.flaresolverr_use_proxy}
                  onCheckedChange={(checked) =>
                    setConfigForm((prev) => ({
                      ...prev,
                      flaresolverr_use_proxy: checked,
                    }))
                  }
                />
              </Field>
            </div>
          </FieldGroup>
        </CardContent>
        <CardFooter className="justify-end">
          <Button disabled={savingConfig} onClick={handleSaveConfig}>
            {savingConfig ? <Spinner data-icon="inline-start" /> : null}
            保存配置
          </Button>
        </CardFooter>
      </Card>

      {/* Outbound nodes table */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <ServerIcon className="size-4" />
            出站节点列表
            <Badge variant="outline">3x-ui 风格</Badge>
          </CardTitle>
          <CardDescription>
            手动维护或从分享链接批量导入的 Xray 出站节点
          </CardDescription>
          <CardAction>
            <Button
              variant="ghost"
              size="sm"
              disabled={refreshing}
              onClick={() => void loadStatus(false)}
            >
              {refreshing ? (
                <Spinner data-icon="inline-start" />
              ) : (
                <RefreshCwIcon data-icon="inline-start" />
              )}
              刷新状态
            </Button>
          </CardAction>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={openCreate}>
              <PlusIcon data-icon="inline-start" />
              添加出站节点 (3x-ui)
            </Button>
            <Button variant="secondary" onClick={() => setImportOpen(true)}>
              <LinkIcon data-icon="inline-start" />
              一键导入链接 / 订阅
            </Button>
            <Button
              variant="outline"
              disabled={testingAll}
              onClick={handleTestAll}
            >
              {testingAll ? (
                <Spinner data-icon="inline-start" />
              ) : (
                <ZapIcon data-icon="inline-start" />
              )}
              批量测速全部节点
            </Button>
          </div>

          {loading && nodes.length === 0 ? (
            <div className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground">
              <Spinner />
              正在加载出站节点…
            </div>
          ) : nodes.length === 0 ? (
            <Empty className="border">
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <NetworkIcon />
                </EmptyMedia>
                <EmptyTitle>尚未配置出站节点</EmptyTitle>
                <EmptyDescription>
                  添加 3x-ui 手动出站节点，或粘贴 vless / vmess / trojan / ss
                  等分享链接一键导入。
                </EmptyDescription>
              </EmptyHeader>
              <EmptyContent>
                <div className="flex flex-wrap justify-center gap-2">
                  <Button onClick={openCreate}>
                    <PlusIcon data-icon="inline-start" />
                    添加出站节点
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() => setImportOpen(true)}
                  >
                    <LinkIcon data-icon="inline-start" />
                    一键导入链接
                  </Button>
                </div>
              </EmptyContent>
            </Empty>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>启用</TableHead>
                  <TableHead>备注 / 名称</TableHead>
                  <TableHead>协议</TableHead>
                  <TableHead>目标地址</TableHead>
                  <TableHead>传输 / 安全</TableHead>
                  <TableHead>状态</TableHead>
                  <TableHead>延迟 / 出口 IP</TableHead>
                  <TableHead className="text-right">操作</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {nodes.map((node) => {
                  const meta = nodeStatusMeta(node)
                  const testing = Boolean(testingIds[node.id])
                  const localPort = xray?.ports?.[node.id]
                  const executableReason = pickString(
                    node,
                    "executable_reason",
                    "executableReason"
                  )
                  return (
                    <TableRow key={node.id}>
                      <TableCell>
                        <Switch
                          checked={node.enabled}
                          onCheckedChange={(checked) =>
                            void handleToggleNode(node, checked)
                          }
                        />
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-1.5">
                          <span className="font-medium">
                            {node.name || `${node.protocol}-${node.address}`}
                          </span>
                          <Badge variant="outline">P{node.priority}</Badge>
                        </div>
                      </TableCell>
                      <TableCell>
                        <Badge variant="outline">
                          {protocolLabel(node.protocol)}
                        </Badge>
                      </TableCell>
                      <TableCell>
                        <div className="flex flex-col">
                          <span className="font-mono text-xs">
                            {node.address}
                            {node.port ? `:${node.port}` : ""}
                          </span>
                          {localPort ? (
                            <span className="text-xs text-muted-foreground">
                              本地入站 :{localPort}
                            </span>
                          ) : null}
                        </div>
                      </TableCell>
                      <TableCell>
                        <span className="font-mono text-xs">
                          {node.network || "tcp"} + {node.security || "none"}
                        </span>
                      </TableCell>
                      <TableCell>
                        <div className="flex flex-col items-start gap-1">
                          <Badge variant={meta.variant}>{meta.label}</Badge>
                          {node.executable === false ? (
                            <Badge
                              variant="outline"
                              className={cn(
                                "max-w-40 gap-1 truncate text-amber-600 dark:text-amber-400"
                              )}
                              title={
                                executableReason ||
                                "该协议无法由 Xray-core 执行"
                              }
                            >
                              <CircleAlertIcon data-icon="inline-start" />
                              不可执行
                            </Badge>
                          ) : null}
                        </div>
                      </TableCell>
                      <TableCell>
                        {node.last_error && node.latency_ms == null ? (
                          <span
                            className="block max-w-40 truncate text-xs text-destructive"
                            title={node.last_error}
                          >
                            {node.last_error}
                          </span>
                        ) : (
                          <div className="flex flex-col">
                            <span className="flex items-center gap-1 text-xs">
                              <GaugeIcon className="size-3 text-muted-foreground" />
                              {typeof node.latency_ms === "number"
                                ? `${Math.round(node.latency_ms)} ms`
                                : "—"}
                            </span>
                            <span className="flex items-center gap-1 text-xs text-muted-foreground">
                              <GlobeIcon className="size-3" />
                              {node.exit_ip || "—"}
                            </span>
                          </div>
                        )}
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center justify-end gap-1">
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={testing}
                            onClick={() => void handleTestNode(node)}
                          >
                            {testing ? (
                              <Spinner data-icon="inline-start" />
                            ) : (
                              <ZapIcon data-icon="inline-start" />
                            )}
                            测速
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => openEdit(node)}
                          >
                            <PencilIcon data-icon="inline-start" />
                            编辑
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setDeleteTarget(node)}
                          >
                            <Trash2Icon data-icon="inline-start" />
                            删除
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Dialogs */}
      <OutboundDialog
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        editing={editingNode}
        onSaved={() => void loadStatus(false)}
      />

      <ImportDialog
        open={importOpen}
        onOpenChange={setImportOpen}
        onImported={() => void loadStatus(false)}
      />

      <AlertDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null)
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogMedia>
              <Trash2Icon />
            </AlertDialogMedia>
            <AlertDialogTitle>删除出站节点？</AlertDialogTitle>
            <AlertDialogDescription>
              将删除节点「{deleteTarget?.name || deleteTarget?.address}
              」，该操作不可撤销。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>取消</AlertDialogCancel>
            <AlertDialogAction
              className="bg-destructive/10 text-destructive hover:bg-destructive/20"
              disabled={deleting}
              onClick={() => void handleDelete()}
            >
              {deleting ? <Spinner data-icon="inline-start" /> : null}
              删除
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <Dialog open={stderrOpen} onOpenChange={setStderrOpen}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <TerminalIcon className="size-4" />
              Xray stderr 输出
            </DialogTitle>
            <DialogDescription>
              最近 20 行引擎错误输出，用于排查启动失败。
            </DialogDescription>
          </DialogHeader>
          <pre className="max-h-80 overflow-auto rounded-lg border bg-muted/40 p-3 font-mono text-xs whitespace-pre-wrap">
            {stderrTail.length > 0 ? stderrTail.join("\n") : "暂无错误输出"}
          </pre>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>
              关闭
            </DialogClose>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
