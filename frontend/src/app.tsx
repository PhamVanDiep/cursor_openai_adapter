import { History as HistoryIcon, KeyRound, LayoutDashboard, LogOut, RefreshCw, Ticket } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"
import { AccountDialog, Accounts } from "./components/accounts"
import { useAction } from "./components/actions"
import { ClientDialog, Clients } from "./components/clients"
import { Brand, Login } from "./components/login"
import { History, Overview } from "./components/overview"
import { Button } from "./components/ui/button"
import { ErrorMessage } from "./components/ui/fields"
import { api, ApiError, type DashboardData } from "./lib/api"
import { cn } from "./lib/utils"

const pages = [
  { id: "overview", title: "Tổng quan", icon: LayoutDashboard, details: "Hoạt động của adapter trong 24 giờ qua." },
  { id: "accounts", title: "Tài khoản Cursor", icon: KeyRound, details: "Quản lý khóa Cursor và model khả dụng theo tài khoản." },
  { id: "clients", title: "Agent client", icon: Ticket, details: "Cấp khóa API và cấu hình tài khoản cho từng agent client." },
  { id: "history", title: "Lịch sử", icon: HistoryIcon, details: "100 thao tác quản trị gần nhất." },
] as const

function currentPage() {
  return pages.find((page) => page.id === window.location.hash.slice(1)) ?? pages[0]
}

function Console({ onLogout }: { onLogout: () => void }) {
  const [page, setPage] = useState(currentPage)
  const [data, setData] = useState<DashboardData>()
  const [error, setError] = useState("")
  const [refreshing, setRefreshing] = useState(false)
  const loadId = useRef(0)
  const logout = useAction()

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
    <div className="min-h-dvh md:grid md:grid-cols-[224px_minmax(0,1fr)]">
      <div className="border-b border-border bg-card md:sticky md:top-0 md:flex md:h-dvh md:flex-col md:border-r md:border-b-0">
        <header className="flex min-h-16 items-center justify-between gap-2 px-4 md:min-h-19 md:px-5">
          <Brand />
          <Button
            type="button" variant="ghost" className="md:hidden" aria-label="Đăng xuất"
            disabled={logout.busy} onClick={() => void logout.run(async () => { await api("/session", "DELETE"); onLogout() })}
          ><LogOut /></Button>
        </header>
        <nav aria-label="Quản trị" className="flex flex-wrap gap-1 px-3 pb-3 md:grid md:gap-1 md:px-3">
          {pages.map(({ id, title, icon: Icon }) => (
            <a
              key={id} href={"#" + id} aria-current={page.id === id ? "page" : undefined}
              className={cn(
                "flex min-h-11 items-center gap-2 rounded-md px-3 text-sm font-medium",
                page.id === id ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            ><Icon aria-hidden="true" className="size-4 shrink-0" /> {title}</a>
          ))}
        </nav>
        <footer className="mt-auto hidden border-t border-border p-3 md:block">
          <Button
            variant="ghost" className="w-full justify-start"
            disabled={logout.busy} onClick={() => void logout.run(async () => { await api("/session", "DELETE"); onLogout() })}
          ><LogOut /> Đăng xuất</Button>
        </footer>
      </div>
      <main className="mx-auto w-full max-w-6xl p-4 sm:p-6 lg:p-8">
        <div className="mb-6 flex flex-wrap items-end justify-between gap-3 border-b border-border pb-5">
          <div>
            <h1 className="text-2xl leading-tight font-semibold tracking-tight sm:text-3xl">{page.title}</h1>
            <p className="mt-1 text-sm text-muted-foreground">{page.details}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" onClick={reload} disabled={refreshing}><RefreshCw /> Làm mới</Button>
            {data && page.id === "accounts" && <AccountDialog reload={reload} />}
            {data && page.id === "clients" && <ClientDialog accounts={data.accounts} reload={reload} />}
          </div>
        </div>
        <div className="mb-4 empty:hidden"><ErrorMessage message={error || logout.error} /></div>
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
