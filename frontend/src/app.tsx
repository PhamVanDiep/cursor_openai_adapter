import { RefreshCw } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"
import { AccountDialog, Accounts } from "./components/accounts"
import { useAction } from "./components/actions"
import { ClientDialog, Clients } from "./components/clients"
import { Login } from "./components/login"
import { History, Overview } from "./components/overview"
import { pages, Sidebar } from "./components/sidebar"
import { Button } from "./components/ui/button"
import { ErrorMessage } from "./components/ui/fields"
import { api, ApiError, type DashboardData } from "./lib/api"
import { cn } from "./lib/utils"

const menuPreference = "cursor-adapter-menu-collapsed"

function currentPage() {
  return pages.find((page) => page.id === window.location.hash.slice(1)) ?? pages[0]
}

function Console({ onLogout }: { onLogout: () => void }) {
  const [page, setPage] = useState(currentPage)
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(menuPreference) === "true")
  const [data, setData] = useState<DashboardData>()
  const [error, setError] = useState("")
  const [refreshing, setRefreshing] = useState(false)
  const loadId = useRef(0)
  const logout = useAction()

  useEffect(() => {
    localStorage.setItem(menuPreference, String(collapsed))
  }, [collapsed])

  const reload = useCallback(() => {
    const id = ++loadId.current
    setRefreshing(true)
    void api<DashboardData>("/dashboard").then((result) => {
      if (id !== loadId.current) return
      setData(result)
      setError("")
    }).catch((err) => {
      if (id !== loadId.current) return
      if (err instanceof ApiError && err.status === 401) onLogout()
      else setError(err.message)
    }).finally(() => {
      if (id === loadId.current) setRefreshing(false)
    })
  }, [onLogout])

  useEffect(() => {
    const update = () => setPage(currentPage())
    window.addEventListener("hashchange", update)
    reload()
    const timer = window.setInterval(reload, 15_000)
    return () => {
      loadId.current++
      window.clearInterval(timer)
      window.removeEventListener("hashchange", update)
    }
  }, [reload])

  return (
    <div className={cn("min-h-dvh md:grid", collapsed ? "md:grid-cols-[56px_minmax(0,1fr)]" : "md:grid-cols-[188px_minmax(0,1fr)]")}>
      <Sidebar
        activePage={page.id} collapsed={collapsed} onToggle={() => setCollapsed((value) => !value)}
        loggingOut={logout.busy} onLogout={() => void logout.run(async () => { await api("/session", "DELETE"); onLogout() })}
      />
      <main className="mx-auto w-full max-w-6xl p-3 sm:p-4 lg:p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
          <div>
            <h1 className="text-xl leading-tight font-semibold tracking-tight sm:text-2xl">{page.title}</h1>
            <p className="mt-0.5 text-sm text-muted-foreground">{page.details}</p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <Button variant="outline" onClick={reload} disabled={refreshing}><RefreshCw /> Làm mới</Button>
            {data && page.id === "accounts" && <AccountDialog reload={reload} />}
            {data && page.id === "clients" && <ClientDialog accounts={data.accounts} reload={reload} />}
          </div>
        </div>
        <div className="mb-2 empty:hidden"><ErrorMessage message={error || logout.error} /></div>
        {!data && refreshing && <p role="status" className="text-sm text-muted-foreground">Đang tải dữ liệu…</p>}
        {data && page.id === "overview" && <Overview stats={data.overview} />}
        {data && page.id === "accounts" && <Accounts accounts={data.accounts} reload={reload} />}
        {data && page.id === "clients" && <Clients clients={data.clients} accounts={data.accounts} reload={reload} />}
        {data && page.id === "history" && <History items={data.history} />}
      </main>
    </div>
  )
}

export function App() {
  const [authenticated, setAuthenticated] = useState<boolean | null>(null)
  const onLogin = useCallback(() => setAuthenticated(true), [])
  const onLogout = useCallback(() => setAuthenticated(false), [])
  useEffect(() => {
    let cancelled = false
    void api("/session").then(() => { if (!cancelled) onLogin() })
      .catch(() => { if (!cancelled) onLogout() })
    return () => { cancelled = true }
  }, [onLogin, onLogout])
  if (authenticated === null) return <main className="grid min-h-dvh place-items-center"><p role="status">Đang kiểm tra phiên…</p></main>
  return authenticated ? <Console onLogout={onLogout} /> : <Login onLogin={onLogin} />
}
