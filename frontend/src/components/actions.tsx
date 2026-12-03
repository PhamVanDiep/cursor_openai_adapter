import { useState, type FormEvent, type ReactNode } from "react"
import { Button } from "./ui/button"
import { ErrorMessage } from "./ui/fields"

export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError("")
    try {
      await action()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Yêu cầu thất bại.")
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, run }
}

export function ActionForm({
  children, submit, action, onClose,
}: {
  children?: ReactNode
  submit: string
  action: (body: FormData) => Promise<void>
  onClose: () => void
}) {
  const { busy, error, run } = useAction()
  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const body = new FormData(event.currentTarget)
    void run(() => action(body))
  }
  return (
    <form onSubmit={onSubmit} className="grid gap-3">
      {children && <fieldset disabled={busy} className="grid min-w-0 gap-3">{children}</fieldset>}
      <ErrorMessage message={error} />
      <div className="flex flex-wrap justify-end gap-1.5">
        <Button type="button" variant="outline" onClick={onClose}>Hủy</Button>
        <Button type="submit" disabled={busy}>{busy ? "Đang xử lý…" : submit}</Button>
      </div>
    </form>
  )
}
