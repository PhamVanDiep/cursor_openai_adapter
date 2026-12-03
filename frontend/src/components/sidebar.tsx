import {
  History, KeyRound, LayoutDashboard, LogOut, PanelLeftClose, PanelLeftOpen, Ticket,
} from "lucide-react"
import { Brand } from "./login"
import { Button } from "./ui/button"
import { cn } from "@/lib/utils"

export const pages = [
  { id: "overview", title: "Tổng quan", icon: LayoutDashboard, details: "Hoạt động của adapter trong 24 giờ qua." },
  { id: "accounts", title: "Tài khoản Cursor", icon: KeyRound, details: "Quản lý khóa Cursor và model khả dụng theo tài khoản." },
  { id: "clients", title: "Agent client", icon: Ticket, details: "Cấp khóa API và cấu hình tài khoản cho từng agent client." },
  { id: "history", title: "Lịch sử", icon: History, details: "100 thao tác quản trị gần nhất." },
] as const

export function Sidebar({
  activePage, collapsed, onToggle, onLogout, loggingOut,
}: {
  activePage: (typeof pages)[number]["id"]
  collapsed: boolean
  onToggle: () => void
  onLogout: () => void
  loggingOut: boolean
}) {
  const toggleLabel = collapsed ? "Mở rộng menu" : "Thu gọn menu"
  return (
    <aside className="border-b border-border bg-card md:sticky md:top-0 md:flex md:h-dvh md:flex-col md:border-r md:border-b-0">
      <header className={cn(
        "flex min-h-12 items-center justify-between gap-1.5 px-2.5",
        collapsed && "md:flex-col md:gap-2 md:px-1 md:py-2",
      )}>
        <Brand compact={collapsed} />
        <div className="flex items-center gap-1">
          <Button
            variant="ghost" className="w-8 px-0 pointer-coarse:w-11"
            aria-label={toggleLabel} aria-expanded={!collapsed} aria-controls="admin-navigation" title={toggleLabel}
            onClick={onToggle}
          >{collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}</Button>
          <Button
            variant="ghost" className="w-8 px-0 pointer-coarse:w-11 md:hidden" aria-label="Đăng xuất"
            disabled={loggingOut} onClick={onLogout}
          ><LogOut /></Button>
        </div>
      </header>
      <nav
        id="admin-navigation" aria-label="Quản trị"
        className={cn("flex flex-wrap gap-1 px-2 pb-2 md:grid", collapsed && "md:justify-items-center md:px-1")}
      >
        {pages.map(({ id, title, icon: Icon }) => (
          <a
            key={id} href={"#" + id} title={collapsed ? title : undefined} aria-current={activePage === id ? "page" : undefined}
            className={cn(
              "flex min-h-8 items-center gap-2 rounded-md px-2 text-sm font-medium pointer-coarse:min-h-11",
              collapsed && "w-8 justify-center px-0 pointer-coarse:w-11",
              activePage === id ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
            )}
          >
            <Icon aria-hidden="true" className="size-4 shrink-0" />
            <span className={collapsed ? "sr-only" : undefined}>{title}</span>
          </a>
        ))}
      </nav>
      <footer className={cn("mt-auto hidden border-t border-border p-2 md:block", collapsed && "md:px-1.5")}>
        <Button
          variant="ghost" className={cn("w-full justify-start", collapsed && "justify-center px-0")}
          title={collapsed ? "Đăng xuất" : undefined}
          disabled={loggingOut} onClick={onLogout}
        ><LogOut /> <span className={collapsed ? "sr-only" : undefined}>Đăng xuất</span></Button>
      </footer>
    </aside>
  )
}
