import { CircleCheck, KeyRound, Plus, RefreshCw } from "lucide-react"
import { useState, type ReactNode } from "react"
import { api, formatDate, type Account } from "@/lib/api"
import { ActionForm, useAction } from "./actions"
import { Button } from "./ui/button"
import { Card, Empty } from "./ui/card"
import { Dialog } from "./ui/dialog"
import { Badge, ErrorMessage, Field, Input } from "./ui/fields"

export function AccountDialog({
  account, reload, trigger,
}: { account?: Account; reload: () => void; trigger?: ReactNode }) {
  const [open, setOpen] = useState(false)
  const close = () => setOpen(false)
  return (
    <Dialog
      open={open} onOpenChange={setOpen}
      title={account ? "Cập nhật tài khoản" : "Thêm tài khoản Cursor"}
      description={account ? "Nhập khóa mới để xoay khóa sau khi xác minh." : "Adapter xác minh khóa và lấy model khi lưu."}
      trigger={trigger ?? (account ? <Button variant="outline">Chỉnh sửa</Button> : <Button><Plus /> Thêm tài khoản</Button>)}
    >
      <ActionForm
        submit={account ? "Lưu tài khoản" : "Xác minh và thêm"}
        onClose={close}
        action={async (body) => {
          const key = String(body.get("key") ?? "").trim()
          await api(account ? "/accounts/" + account.id : "/accounts", account ? "PUT" : "POST", {
            name: body.get("name"),
            enabled: body.has("enabled"),
            max_parallel: Number(body.get("limit")),
            key: key || null,
          })
          reload()
          close()
        }}
      >
        <Field label="Tên tài khoản"><Input name="name" required maxLength={80} defaultValue={account?.name} /></Field>
        <Field label="Khóa Cursor">
          <Input name="key" type="password" required={!account} maxLength={2048} autoComplete="new-password" />
        </Field>
        <Field label="Giới hạn đồng thời">
          <Input name="limit" type="number" required min={1} max={1000} defaultValue={account?.max_parallel ?? 2} />
        </Field>
        <label className="flex min-h-7 items-center gap-2 text-sm pointer-coarse:min-h-11">
          <input name="enabled" type="checkbox" defaultChecked={account?.enabled ?? true} className="size-4 accent-primary" />
          Bật tài khoản
        </label>
      </ActionForm>
    </Dialog>
  )
}

function AccountRow({ account, reload }: { account: Account; reload: () => void }) {
  const { busy, error, run } = useAction()
  const [checked, setChecked] = useState(false)
  const status = account.check_status === "ok" ? "Đã xác minh" : account.check_status === "error" ? "Lỗi xác minh" : "Chưa kiểm tra"
  const tone = account.check_status === "ok" ? "success" : account.check_status === "error" ? "danger" : "warning"
  return (
    <article className="grid min-w-0 gap-2 p-2.5 sm:p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex min-w-0 items-start gap-2">
          <div className="grid size-8 shrink-0 place-items-center rounded-md border border-border bg-background">
            <KeyRound className="size-3.5" />
          </div>
          <div className="min-w-0">
            <h3 className="text-sm font-semibold break-all">{account.name}</h3>
            <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
              <Badge tone={account.enabled ? "success" : "neutral"}>{account.enabled ? "Đang bật" : "Đã tắt"}</Badge>
              <Badge tone={tone}>{status}</Badge>
              {account.checked_at && <span>{formatDate(account.checked_at)}</span>}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          <AccountDialog account={account} reload={reload} />
          <Button
            variant="ghost" disabled={busy}
            onClick={() => void run(async () => {
              setChecked(false)
              try { await api("/accounts/" + account.id + "/check", "POST"); setChecked(true) }
              finally { reload() }
            })}
          >
            <RefreshCw /> {busy ? "Đang kiểm tra…" : "Kiểm tra khóa"}
          </Button>
          {checked && <span role="status" className="inline-flex items-center gap-1 text-xs text-emerald-800"><CircleCheck className="size-3.5" /> Đã kiểm tra</span>}
        </div>
      </div>
      <div className="flex min-w-0 flex-wrap gap-x-2 text-xs text-muted-foreground">
        <span>{account.max_parallel} đồng thời</span>
        {account.models.length ? (
          <details className="min-w-0 max-w-full">
            <summary className="font-medium">{account.models.length} model</summary>
            <p className="mt-1 max-h-32 overflow-auto break-all">{account.models.join(", ")}</p>
          </details>
        ) : <span>Chưa có danh sách model</span>}
      </div>
      <ErrorMessage message={error} />
    </article>
  )
}

export function Accounts({ accounts, reload }: { accounts: Account[]; reload: () => void }) {
  return (
    <Card className="divide-y divide-border">
      {accounts.length ? accounts.map((account) => <AccountRow key={account.id} account={account} reload={reload} />)
        : <Empty>Chưa có tài khoản. Hãy thêm khóa Cursor để cấp quyền cho client.</Empty>}
    </Card>
  )
}
