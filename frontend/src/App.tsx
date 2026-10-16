import * as React from "react"
import {
  ActivityIcon,
  BellPlusIcon,
  BoxesIcon,
  LayoutDashboardIcon,
  LockIcon,
  MenuIcon,
  MoonIcon,
  NetworkIcon,
  PlayIcon,
  ScrollTextIcon,
  ServerIcon,
  SettingsIcon,
  ShieldAlertIcon,
  ShieldCheckIcon,
  SunIcon,
} from "lucide-react"
import { toast } from "sonner"

import { api } from "@/lib/api"
import type { SecurityStatus } from "@/types/api"
import { useTheme } from "@/components/theme-provider"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Separator } from "@/components/ui/separator"
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet"
import { Spinner } from "@/components/ui/spinner"
import { DashboardView, StocksView, WatchView } from "@/views/MonitorViews"
import { ProxyOutboundView } from "@/views/ProxyOutboundView"
import { LogsView, SettingsView } from "@/views/SystemViews"

type NavTab = "dashboard" | "stock" | "watch" | "proxy" | "settings" | "logs"

interface NavItem {
  id: NavTab
  label: string
  description: string
  icon: React.ComponentType<{ className?: string }>
}

const NAV_ITEMS: NavItem[] = [
  {
    id: "dashboard",
    label: "监控总览",
    description: "库存、新品、多IP代理与存储空间实时态势",
    icon: LayoutDashboardIcon,
  },
  {
    id: "stock",
    label: "库存监控",
    description: "监控指定商品购买链接库存变动并即时推送通知",
    icon: BoxesIcon,
  },
  {
    id: "watch",
    label: "新品监控",
    description: "扫描 WHMCS 分类列表页，新商品上架自动告警",
    icon: BellPlusIcon,
  },
  {
    id: "proxy",
    label: "多IP出站代理",
    description: "3x-ui 风格出站节点管理、故障转移与 FlareSolverr 协同",
    icon: NetworkIcon,
  },
  {
    id: "settings",
    label: "通知与存储",
    description: "消息推送渠道、配置备份与长期运行存储空间优化",
    icon: SettingsIcon,
  },
  {
    id: "logs",
    label: "实时日志",
    description: "查看监控引擎、代理池故障转移与 FlareSolverr 实时日志",
    icon: ScrollTextIcon,
  },
]

function resolveTabFromPath(pathname: string): NavTab {
  const clean = pathname.replace(/^\/+|\/+$/g, "").toLowerCase()
  if (
    clean === "stock" ||
    clean === "watch" ||
    clean === "proxy" ||
    clean === "settings" ||
    clean === "logs"
  ) {
    return clean
  }
  return "dashboard"
}

export function App() {
  const [activeTab, setActiveTab] = React.useState<NavTab>(() =>
    resolveTabFromPath(window.location.pathname)
  )
  const [mobileOpen, setMobileOpen] = React.useState(false)
  const [security, setSecurity] = React.useState<SecurityStatus | null>(null)
  const [triggering, setTriggering] = React.useState(false)
  const { theme, setTheme } = useTheme()

  const navigate = React.useCallback((tab: string) => {
    const next = (
      ["dashboard", "stock", "watch", "proxy", "settings", "logs"].includes(tab)
        ? tab
        : "dashboard"
    ) as NavTab
    setActiveTab(next)
    setMobileOpen(false)
    const targetPath = next === "dashboard" ? "/" : `/${next}`
    if (window.location.pathname !== targetPath) {
      window.history.pushState({}, "", targetPath)
    }
  }, [])

  React.useEffect(() => {
    const onPopState = () => {
      setActiveTab(resolveTabFromPath(window.location.pathname))
    }
    window.addEventListener("popstate", onPopState)
    return () => window.removeEventListener("popstate", onPopState)
  }, [])

  React.useEffect(() => {
    let active = true
    let timer: ReturnType<typeof setInterval> | null = null

    const pollSecurity = async () => {
      try {
        const data = await api.getSecurityStatus()
        if (!active) return
        setSecurity(data)
        if ((data.locked || data.disabled) && timer) {
          clearInterval(timer)
          timer = null
        }
      } catch {
        // ignore transient network errors
      }
    }

    void pollSecurity()
    timer = setInterval(pollSecurity, 2000)
    return () => {
      active = false
      if (timer) clearInterval(timer)
    }
  }, [])

  const handleTriggerCheckNow = async () => {
    setTriggering(true)
    try {
      const res = await api.triggerMonitorCycle()
      toast.success(res.message || "已触发新一轮检测")
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "触发失败")
    } finally {
      setTriggering(false)
    }
  }

  const toggleTheme = () => {
    setTheme(theme === "dark" ? "light" : "dark")
  }

  const activeNav = NAV_ITEMS.find((i) => i.id === activeTab) || NAV_ITEMS[0]

  const renderNavButtons = () => (
    <div className="flex flex-col gap-1">
      {NAV_ITEMS.map((item) => {
        const Icon = item.icon
        const isActive = activeTab === item.id
        return (
          <Button
            key={item.id}
            variant={isActive ? "secondary" : "ghost"}
            className="w-full justify-start"
            onClick={() => navigate(item.id)}
          >
            <Icon data-icon="inline-start" />
            <span>{item.label}</span>
          </Button>
        )
      })}
    </div>
  )

  return (
    <div className="flex min-h-svh bg-background text-foreground">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r bg-card/50 md:flex">
        <div className="flex h-14 items-center gap-2.5 border-b px-4">
          <div className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <ServerIcon className="size-4" />
          </div>
          <div className="flex flex-col">
            <span className="text-sm font-semibold tracking-tight">
              VPS Stock Monitor
            </span>
            <span className="text-xs text-muted-foreground">
              Multi-IP · Xray · FlareSolverr
            </span>
          </div>
        </div>

        <div className="flex flex-1 flex-col justify-between p-3">
          {renderNavButtons()}

          <div className="flex flex-col gap-2 rounded-lg border bg-muted/40 p-3 text-xs text-muted-foreground">
            <div className="flex items-center justify-between font-medium text-foreground">
              <span className="flex items-center gap-1.5">
                <ActivityIcon className="size-3.5" />
                安全绑定策略
              </span>
              <Badge variant="outline">127.0.0.1</Badge>
            </div>
            <p className="leading-relaxed">
              默认仅绑定本地回环地址，防止公网扫描暴露；支持 Xray 出站节点故障转移与 CF Clearance 缓存。
            </p>
          </div>
        </div>
      </aside>

      {/* Main Content Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Header */}
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b bg-background/80 px-4 backdrop-blur-sm sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
              <SheetTrigger
                render={
                  <Button
                    variant="outline"
                    size="icon-sm"
                    className="md:hidden"
                  />
                }
              >
                <MenuIcon />
                <span className="sr-only">打开导航菜单</span>
              </SheetTrigger>
              <SheetContent side="left" className="w-64 p-4">
                <SheetHeader className="pb-4">
                  <SheetTitle className="flex items-center gap-2">
                    <ServerIcon className="size-4" />
                    VPS Stock Monitor
                  </SheetTitle>
                </SheetHeader>
                {renderNavButtons()}
              </SheetContent>
            </Sheet>

            <div className="flex min-w-0 flex-col">
              <h1 className="truncate text-sm font-semibold sm:text-base">
                {activeNav.label}
              </h1>
              <p className="hidden truncate text-xs text-muted-foreground sm:block">
                {activeNav.description}
              </p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {security && (
              <>
                {security.disabled ? (
                  <Badge variant="outline">
                    <ShieldAlertIcon data-icon="inline-start" />
                    公网限制已禁用
                  </Badge>
                ) : security.locked ? (
                  <Badge variant="secondary">
                    <LockIcon data-icon="inline-start" />
                    仅本地/内网访问
                  </Badge>
                ) : (
                  <Badge variant="destructive">
                    <ShieldCheckIcon data-icon="inline-start" />
                    {Math.ceil(security.remaining)}s 后锁定内网
                  </Badge>
                )}
              </>
            )}

            <Separator orientation="vertical" className="h-5" />

            <Button
              variant="outline"
              size="sm"
              disabled={triggering}
              onClick={handleTriggerCheckNow}
            >
              {triggering ? (
                <Spinner data-icon="inline-start" />
              ) : (
                <PlayIcon data-icon="inline-start" />
              )}
              立即检测
            </Button>

            <Button
              variant="ghost"
              size="icon-sm"
              onClick={toggleTheme}
              title="切换深浅色主题 (快捷键 D)"
            >
              {theme === "dark" ? <SunIcon /> : <MoonIcon />}
              <span className="sr-only">切换主题</span>
            </Button>
          </div>
        </header>

        {/* Page Body */}
        <main className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-6 p-4 sm:p-6">
          {activeTab === "dashboard" && <DashboardView onNavigate={navigate} />}
          {activeTab === "stock" && <StocksView />}
          {activeTab === "watch" && <WatchView />}
          {activeTab === "proxy" && <ProxyOutboundView />}
          {activeTab === "settings" && <SettingsView />}
          {activeTab === "logs" && <LogsView />}
        </main>
      </div>
    </div>
  )
}

export default App
