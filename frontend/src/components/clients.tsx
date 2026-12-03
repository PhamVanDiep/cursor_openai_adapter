import { Copy, Plus, Ticket } from "lucide-react"
import { useState, type ReactNode } from "react"
import { api, formatDate, keyStatus, type Account, type Client, type ClientKey } from "@/lib/api"
import { ActionForm } from "./actions"
import { Button } from "./ui/button"
import { Card, Empty } from "./ui/card"
import { Dialog } from "./ui/dialog"
import { Badge, Field, Input, Select } from "./ui/fields"

export function ClientDialog({
  client, accounts, reload, trigger,
}: { client?: Client; accounts: Account[]; reload: () => void; trigger?: ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog
      open={open} onOpenChange={setOpen}
      title={client ? "Cập nhật client" : "Thêm agent client"}
      trigger={trigger ?? <Button disabled={!accounts.length}><Plus /> Thêm client</Button>}
    >
      <ClientForm client={client} accounts={accounts} reload={reload} close={() => setOpen(false)} />
    </Dialog>
  )
}

function ClientForm({
  client, accounts, reload, close,
}: { client?: Client; accounts: Account[]; reload: () => void; close: () => void }) {
  const [accountId, setAccountId] = useState(client?.account_id ?? accounts[0]?.id)
  const [selected, setSelected] = useState(client?.models ?? [])
  const models = accounts.find((account) => account.id === accountId)?.models ?? []
  return (
    <ActionForm
      submit="Lưu client" onClose={close}
      action={async (body) => {
        await api(client ? "/clients/" + client.id : "/clients", client ? "PUT" : "POST", {
          name: body.get("name"),
          account_id: accountId,
          max_parallel: Number(body.get("limit")),
          models: selected,
        })
        reload()
        close()
      }}
    >
      <Field label="Tên client"><Input name="name" required maxLength={80} defaultValue={client?.name} /></Field>
      <Field label="Tài khoản Cursor">
        <Select required value={accountId ?? ""} onChange={(event) => {
          setAccountId(Number(event.target.value)); setSelected([])
        }}>
          {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}{account.enabled ? "" : " (đã tắt)"}</option>)}
        </Select>
      </Field>
      <Field label="Giới hạn đồng thời">
        <Input name="limit" type="number" required min={1} max={1000} defaultValue={client?.max_parallel ?? 1} />
      </Field>
      <fieldset className="min-w-0">
        <legend className="text-sm font-medium">Model được phép</legend>
        <p className="mt-1 text-xs text-muted-foreground">Chọn model cụ thể hoặc để trống để dùng toàn bộ model của tài khoản.</p>
        {models.length > 0 && <div className="mt-2 max-h-44 overflow-auto rounded-md border border-border px-2">
          {[...new Set([...models, ...selected])].map((model) => (
            <label key={model} className="flex min-h-11 items-center gap-2 text-sm break-all">
              <input
                type="checkbox" checked={selected.includes(model)} className="size-4 shrink-0 accent-primary"
                onChange={(event) => setSelected(event.target.checked ? [...selected, model] : selected.filter((item) => item !== model))}
              />
              {model}
            </label>
          ))}
        </div>}
      </fieldset>
    </ActionForm>
  )
}

function IssueKeyDialog({ client, reload }: { client: Client; reload: () => void }) {
  const [open, setOpen] = useState(false)
  const [secret, setSecret] = useState("")
  const [copied, setCopied] = useState(false)
  function change(next: boolean) {
    setOpen(next)
    if (!next) { setSecret(""); setCopied(false) }
  }
  return (
    <Dialog
      open={open} onOpenChange={change} title={secret ? "Khóa client mới" : "Cấp khóa cho " + client.name}
      description={secret ? "Lưu khóa ngay. Khóa chỉ hiển thị một lần." : undefined}
      trigger={<Button variant="outline"><Plus /> Cấp khóa</Button>}
    >
      {secret ? (
        <div className="grid gap-4">
          <Field label="Khóa client"><Input readOnly value={secret} className="font-mono" onFocus={(event) => event.target.select()} /></Field>
          <div className="flex justify-end gap-2">
            {navigator.clipboard && <Button variant="outline" onClick={async () => {
              try { await navigator.clipboard.writeText(secret); setCopied(true) }
              catch { setCopied(false) }
            }}><Copy /> {copied ? "Đã sao chép" : "Sao chép"}</Button>}
            <Button onClick={() => change(false)}>Xong</Button>
          </div>
        </div>
      ) : (
        <ActionForm submit="Cấp khóa" onClose={() => change(false)} action={async (body) => {
          const days = Number(body.get("days"))
          const result = await api<{ key: string }>("/clients/" + client.id + "/keys", "POST", {
            expires_in_days: days || null,
          })
          setSecret(result.key)
          reload()
        }}>
          <Field label="Hạn sử dụng">
            <Select name="days" defaultValue="30">
              <option value="7">7 ngày</option>
              <option value="30">30 ngày</option>
              <option value="90">90 ngày</option>
              <option value="0">Không đặt hạn</option>
            </Select>
          </Field>
        </ActionForm>
      )}
    </Dialog>
  )
}

function RevokeKeyDialog({ item, client, reload }: { item: ClientKey; client: Client; reload: () => void }) {
  const [open, setOpen] = useState(false)
  const close = () => setOpen(false)
  return (
    <Dialog
      open={open} onOpenChange={setOpen} title="Thu hồi khóa"
      description={"Khóa " + item.prefix + "… sẽ mất hiệu lực ngay với request mới."}
      trigger={<Button variant="ghost">Thu hồi</Button>}
    >
      <ActionForm submit="Xác nhận thu hồi" onClose={close} action={async () => {
        await api("/clients/" + client.id + "/keys/" + item.id, "DELETE")
        reload()
        close()
      }} />
    </Dialog>
  )
}

export function Clients({
  clients, accounts, reload,
}: { clients: Client[]; accounts: Account[]; reload: () => void }) {
  if (!clients.length) return <Card><Empty>Chưa có agent client. Tạo client để cấp khóa gọi API.</Empty></Card>
  return (
    <div className="grid gap-3">
      {clients.map((client) => (
        <Card key={client.id}>
          <article className="grid gap-3 p-4 sm:p-5">
            <div className="flex flex-wrap justify-between gap-3">
              <div className="flex gap-3">
                <div className="grid size-10 shrink-0 place-items-center rounded-lg border border-border bg-background">
                  <Ticket className="size-4" />
                </div>
                <div>
                  <h3 className="font-medium break-all">{client.name}</h3>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {accounts.find((account) => account.id === client.account_id)?.name} · {client.max_parallel} đồng thời
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                <ClientDialog client={client} accounts={accounts} reload={reload} trigger={<Button variant="ghost">Chỉnh sửa</Button>} />
                <IssueKeyDialog client={client} reload={reload} />
              </div>
            </div>
            <p className="text-sm break-words text-muted-foreground">
              {client.models.join(", ") || "Toàn bộ model của tài khoản"} · Lần gọi gần nhất {formatDate(client.last_used)}
            </p>
            {!!client.keys.length && (
              <details className="rounded-md border border-border">
                <summary className="px-3 py-3 text-sm font-medium">Khóa API ({client.keys.length})</summary>
                <ul className="divide-y divide-border border-t border-border">
                  {client.keys.map((item) => {
                    const status = keyStatus(item)
                    return <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-1">
                      <div className="flex flex-wrap items-center gap-2 py-1.5">
                        <code className="text-xs">{item.prefix}…</code>
                        <Badge>{status}</Badge>
                        <span className="text-xs text-muted-foreground">{item.expires_at ? "Hạn " + formatDate(item.expires_at) : "Không đặt hạn"}</span>
                      </div>
                      {status === "Có hiệu lực" && <RevokeKeyDialog item={item} client={client} reload={reload} />}
                    </li>
                  })}
                </ul>
              </details>
            )}
          </article>
        </Card>
      ))}
    </div>
  )
}
