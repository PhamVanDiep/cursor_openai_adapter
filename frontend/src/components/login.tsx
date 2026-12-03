import { Box } from "lucide-react"
import type { FormEvent } from "react"
import { api } from "@/lib/api"
import { useAction } from "./actions"
import { Button } from "./ui/button"
import { Card } from "./ui/card"
import { ErrorMessage, Field, Input } from "./ui/fields"

export function Brand() {
  return <div className="flex items-center gap-3">
    <div className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground"><Box className="size-5" /></div>
    <span className="text-[15px] font-semibold tracking-tight">Cursor Adapter</span>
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
      <Card className="w-full max-w-sm p-6 sm:p-8">
        <Brand />
        <h1 className="mt-6 text-xl font-semibold tracking-tight">Đăng nhập quản trị</h1>
        <form onSubmit={submit} className="mt-5 grid gap-4">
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
