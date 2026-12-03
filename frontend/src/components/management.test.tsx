import { render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { AccountDialog } from "./accounts"
import { ClientDialog } from "./clients"
import { Login } from "./login"
import type { Account } from "@/lib/api"

function response(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status })
}

afterEach(() => vi.unstubAllGlobals())

describe("management forms", () => {
  it("shows a failed login and submits the corrected password", async () => {
    const send = vi.fn().mockResolvedValueOnce(response({ error: { code: "admin_unauthorized" } }, 401))
      .mockResolvedValueOnce(response({ user: "admin" }))
    vi.stubGlobal("fetch", send)
    const onLogin = vi.fn()
    const user = userEvent.setup()
    render(<Login onLogin={onLogin} />)
    const password = screen.getByLabelText("Mật khẩu quản trị")
    await user.type(password, "invalid")
    await user.click(screen.getByRole("button", { name: "Đăng nhập" }))
    expect(await screen.findByRole("alert")).toHaveTextContent("Mật khẩu")
    expect(onLogin).not.toHaveBeenCalled()
    await user.clear(password)
    await user.type(password, "test-password")
    await user.click(screen.getByRole("button", { name: "Đăng nhập" }))
    expect(onLogin).toHaveBeenCalledOnce()
    expect(send.mock.calls[1][1]).toMatchObject({
      method: "POST", body: JSON.stringify({ password: "test-password" }),
    })
  })

  it("leaves the current credential in place when only account settings change", async () => {
    const send = vi.fn().mockResolvedValue(response({ id: 1 }))
    vi.stubGlobal("fetch", send)
    const reload = vi.fn()
    const user = userEvent.setup()
    render(<AccountDialog account={account(1, "Dev", ["alpha"])} reload={reload} />)
    await user.click(screen.getByRole("button", { name: "Chỉnh sửa" }))
    const dialog = within(screen.getByRole("dialog"))
    expect(dialog.getByLabelText("Khóa Cursor")).toHaveValue("")
    await user.click(dialog.getByLabelText("Bật tài khoản"))
    await user.click(dialog.getByRole("button", { name: "Lưu tài khoản" }))
    expect(send).toHaveBeenCalledWith("/admin/api/accounts/1", expect.objectContaining({
      method: "PUT", body: JSON.stringify({ name: "Dev", enabled: false, max_parallel: 2, key: null }),
    }))
    expect(reload).toHaveBeenCalledOnce()
  })

  it("clears the previous account's model selection on reassignment", async () => {
    const send = vi.fn().mockResolvedValue(response({ id: 1 }))
    vi.stubGlobal("fetch", send)
    const user = userEvent.setup()
    render(<ClientDialog accounts={[account(1, "Dev", ["alpha"]), account(2, "Prod", ["omega"])]} reload={vi.fn()} />)
    await user.click(screen.getByRole("button", { name: "Thêm client" }))
    const dialog = within(screen.getByRole("dialog"))
    await user.type(dialog.getByLabelText("Tên client"), "Agent")
    await user.click(dialog.getByLabelText("alpha"))
    await user.selectOptions(dialog.getByLabelText("Tài khoản Cursor"), "2")
    expect(dialog.queryByLabelText("alpha")).not.toBeInTheDocument()
    await user.click(dialog.getByLabelText("omega"))
    await user.click(dialog.getByRole("button", { name: "Lưu client" }))
    expect(send).toHaveBeenCalledWith("/admin/api/clients", expect.objectContaining({
      body: JSON.stringify({ name: "Agent", account_id: 2, max_parallel: 1, models: ["omega"] }),
    }))
  })
})

function account(id: number, name: string, models: string[]): Account {
  return { id, name, models, enabled: true, max_parallel: 2, checked_at: null, check_status: null }
}
