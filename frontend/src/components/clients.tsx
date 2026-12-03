import { Copy, Plus, Ticket } from "lucide-react"
import { useState, type ReactNode } from "react"
import { api, formatDate, keyStatus, type Account, type Client, type ClientKey } from "@/lib/api"
import { ActionForm } from "./actions"
import { ModelPicker } from "./model-picker"
import { Button } from "./ui/button"
import { Card, Empty } from "./ui/card"
import { Dialog } from "./ui/dialog"
import { Badge, Field, Input, Select } from "./ui/fields"

const keyTones = { "Có hiệu lực": "success", "Hết hạn": "warning", "Đã thu hồi": "danger" } as const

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
      <ModelPicker key={accountId} models={models} selected={selected} onChange={setSelected} />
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
        <div className="grid gap-3">
          <Field label="Khóa client"><Input readOnly value={secret} className="font-mono" onFocus={(event) => event.target.select()} /></Field>
          <div className="flex justify-end gap-1.5">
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
    <div className="grid gap-2">
      {clients.map((client) => (
        <Card key={client.id}>
          <article className="grid min-w-0 gap-2 p-2.5 sm:p-3">
            <div className="flex flex-wrap justify-between gap-2">
              <div className="flex min-w-0 gap-2">
                <div className="grid size-8 shrink-0 place-items-center rounded-md border border-border bg-background">
                  <Ticket className="size-3.5" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold break-all">{client.name}</h3>
                  <p className="text-xs text-muted-foreground">
                    {accounts.find((account) => account.id === client.account_id)?.name} · {client.max_parallel} đồng thời
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap gap-1">
                <ClientDialog client={client} accounts={accounts} reload={reload} trigger={<Button variant="ghost">Chỉnh sửa</Button>} />
                <IssueKeyDialog client={client} reload={reload} />
              </div>
            </div>
            <div className="flex min-w-0 flex-wrap gap-x-2 text-xs text-muted-foreground">
              <span className="max-w-full truncate" title={client.models.join(", ")}>
                {client.models.join(", ") || "Toàn bộ model của tài khoản"}
              </span>
              <span>Lần gọi gần nhất {formatDate(client.last_used)}</span>
            </div>
            {!!client.keys.length && (
              <details className="rounded-md border border-border">
                <summary className="px-2 py-1.5 text-xs font-medium pointer-coarse:min-h-11">Khóa API ({client.keys.length})</summary>
                <ul className="divide-y divide-border border-t border-border">
                  {client.keys.map((item) => {
                    const status = keyStatus(item)
                    return <li key={item.id} className="flex flex-wrap items-center justify-between gap-1.5 px-2 py-0.5">
                      <div className="flex flex-wrap items-center gap-1.5 py-1">
                        <code className="text-xs">{item.prefix}…</code>
                        <Badge tone={keyTones[status]}>{status}</Badge>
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
