import { Box } from "lucide-react"
import type { FormEvent } from "react"
import { api } from "@/lib/api"
import { useAction } from "./actions"
import { Button } from "./ui/button"
import { Card } from "./ui/card"
import { ErrorMessage, Field, Input } from "./ui/fields"

export function Brand({ compact = false }: { compact?: boolean }) {
  return <div className="flex min-w-0 items-center gap-2">
    <div className="grid size-8 shrink-0 place-items-center rounded-md bg-primary text-primary-foreground"><Box className="size-4" /></div>
    <span className={compact ? "sr-only" : "truncate text-sm font-semibold tracking-tight"}>Cursor Adapter</span>
  </div>
}

export function Login({ onLogin }: { onLogin: () => void }) {
  const { busy, error, run } = useAction()
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const password = new FormData(form).get("password")
    void run(async () => {
      await api("/session", "POST", { password })
      form.reset()
      onLogin()
    })
  }
  return (
    <main className="grid min-h-dvh place-items-center p-4">
      <Card className="w-full max-w-xs p-5">
        <Brand />
        <h1 className="mt-4 text-lg font-semibold tracking-tight">Đăng nhập quản trị</h1>
        <form onSubmit={submit} className="mt-3 grid gap-3">
          <Field label="Mật khẩu quản trị">
            <Input type="password" name="password" autoComplete="current-password" required disabled={busy} />
          </Field>
          <ErrorMessage message={error} />
          <Button type="submit" disabled={busy}>{busy ? "Đang đăng nhập…" : "Đăng nhập"}</Button>
        </form>
      </Card>
    </main>
  )
}
