import { Activity, CircleAlert, Clock3, Radio, Sigma } from "lucide-react"
import { formatDate, formatNumber, type Activity as ActivityRow, type DashboardData, type HistoryEvent } from "@/lib/api"
import { Card, Empty } from "./ui/card"
import { Badge } from "./ui/fields"

function UsageList({ heading, rows }: { heading: string; rows: ActivityRow[] }) {
  return (
    <Card>
      <h2 className="border-b border-border px-3 py-2 text-sm font-semibold">{heading}</h2>
      {rows.length
        ? <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-muted-foreground">
                <tr><th className="px-3 py-1.5">Tên</th><th className="px-2 py-1.5 text-right">Request</th><th className="px-3 py-1.5 text-right">Lỗi</th></tr>
              </thead>
              <tbody className="divide-y divide-border">
                {rows.map((row) => (
                  <tr key={row.id}>
                    <th scope="row" className="px-3 py-1.5 font-medium break-all">{row.name}</th>
                    <td className="px-2 py-1.5 text-right tabular-nums">{formatNumber.format(row.requests)}</td>
                    <td className="px-3 py-1.5 text-right tabular-nums"><span className={row.errors ? "font-medium text-red-800" : undefined}>{formatNumber.format(row.errors)}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        : <Empty>Chưa có request trong 24 giờ qua.</Empty>}
    </Card>
  )
}

function RequestChart({ hours }: { hours: DashboardData["overview"]["hours"] }) {
  const hourNow = Math.floor(Date.now() / 3_600_000)
  const bins = new Map(hours.map(({ hour, requests }) => [hour, requests]))
  const values = Array.from({ length: 24 }, (_, index) => bins.get(hourNow - 23 + index) ?? 0)
  const max = Math.max(1, ...values)
  return (
    <Card className="p-3">
      <h2 className="text-sm font-semibold">Lưu lượng theo giờ</h2>
      <p className="mt-0.5 text-xs text-muted-foreground">Số request đã hoàn tất trong 24 giờ qua</p>
      {hours.length
        ? <figure className="mt-3">
            <div className="grid h-20 grid-cols-[repeat(24,minmax(0,1fr))] items-end gap-1 border-b border-border" aria-hidden="true">
              {values.map((value, index) => (
                <div key={index} title={value + " request"} className="min-h-0.5 rounded-t-sm bg-primary" style={{ height: value / max * 100 + "%" }} />
              ))}
            </div>
            <figcaption className="mt-1 flex justify-between text-xs text-muted-foreground">
              <span>23 giờ trước</span><span>Giờ hiện tại</span>
              <span className="sr-only">Số request từ cũ đến mới {values.join(", ")}</span>
            </figcaption>
          </figure>
        : <div className="mt-2 grid min-h-14 place-items-center rounded-md border border-dashed border-border bg-background px-2 text-center text-sm text-muted-foreground">
            Chưa có dữ liệu lưu lượng
          </div>}
    </Card>
  )
}

export function Overview({ stats }: { stats: DashboardData["overview"] }) {
  const metrics = [
    { label: "Request", value: formatNumber.format(stats.requests), icon: Activity },
    { label: "Request lỗi", value: formatNumber.format(stats.errors), icon: CircleAlert, alert: stats.errors > 0 },
    { label: "Độ trễ trung bình", value: stats.latency === null ? "—" : formatNumber.format(stats.latency) + " ms", icon: Clock3 },
    { label: "Token Cursor báo cáo", value: stats.tokens === null ? "—" : formatNumber.format(stats.tokens), icon: Sigma },
  ]
  return (
    <div className="grid gap-2.5">
      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        {metrics.map(({ label, value, icon: Icon, alert }) => <Card key={label} className="min-w-0 p-2.5">
          <div className="flex items-center justify-between gap-1.5 text-xs font-medium text-muted-foreground">
            {label}<Icon aria-hidden="true" className={alert ? "size-3.5 shrink-0 text-red-700" : "size-3.5 shrink-0"} />
          </div>
          <p className={"mt-0.5 text-xl font-semibold tracking-tight break-words tabular-nums" + (alert ? " text-red-800" : "")}>{value}</p>
        </Card>)}
      </div>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border border-border bg-card px-2.5 py-1.5 text-sm">
        <span className="inline-flex items-center gap-1.5 font-medium"><Radio className="size-3.5" /> Đang xử lý</span>
        <Badge tone={stats.active ? "info" : "neutral"}>{stats.active} request · {stats.streams} stream</Badge>
      </div>
      <RequestChart hours={stats.hours} />
      <div className="grid gap-2.5 lg:grid-cols-2">
        <UsageList heading="Theo tài khoản Cursor" rows={stats.accounts} />
        <UsageList heading="Theo agent client" rows={stats.clients} />
      </div>
    </div>
  )
}

const actions: Record<string, string> = {
  "legacy.imported": "Nhập cấu hình cũ",
  "account.created": "Thêm tài khoản",
  "account.rotated": "Xoay khóa Cursor",
  "account.updated": "Cập nhật tài khoản",
  "client.created": "Thêm client",
  "client.updated": "Cập nhật client",
  "key.issued": "Cấp khóa client",
  "key.revoked": "Thu hồi khóa client",
}

export function History({ items }: { items: HistoryEvent[] }) {
  return (
    <Card>
      {items.length ? <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-border bg-background text-xs text-muted-foreground">
            <tr>{["Thời gian", "Thao tác", "Đối tượng", "Người thực hiện"].map((title) =>
              <th key={title} scope="col" className="px-3 py-2">{title}</th>)}</tr>
          </thead>
          <tbody className="divide-y divide-border">
            {items.map((item) => <tr key={item.id}>
              <td className="px-3 py-1.5 text-muted-foreground">{formatDate(item.at)}</td>
              <th scope="row" className="px-3 py-1.5 font-medium">{actions[item.action] ?? item.action}</th>
              <td className="px-3 py-1.5 break-all">{item.target}</td>
              <td className="px-3 py-1.5">{item.actor}</td>
            </tr>)}
          </tbody>
        </table>
      </div> : <Empty>Chưa có thay đổi nào.</Empty>}
    </Card>
  )
}
