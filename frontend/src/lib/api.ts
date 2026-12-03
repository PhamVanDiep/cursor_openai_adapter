export type Account = {
  id: number
  name: string
  enabled: boolean
  models: string[]
  max_parallel: number
  checked_at: number | null
  check_status: "ok" | "error" | null
}

export type ClientKey = {
  id: number
  prefix: string
  created_at: number
  expires_at: number | null
  revoked_at: number | null
}

export type Client = {
  id: number
  name: string
  account_id: number
  models: string[]
  max_parallel: number
  last_used: number | null
  keys: ClientKey[]
}

export type Activity = { id: number; name: string; requests: number; errors: number }
export type HistoryEvent = { id: number; at: number; action: string; target: string; actor: string }

export type DashboardData = {
  overview: {
    requests: number
    errors: number
    latency: number | null
    tokens: number | null
    active: number
    streams: number
    hours: { hour: number; requests: number }[]
    accounts: Activity[]
    clients: Activity[]
  }
  accounts: Account[]
  clients: Client[]
  history: HistoryEvent[]
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

const errorMessages: Record<string, string> = {
  admin_unauthorized: "Mật khẩu quản trị chưa đúng hoặc phiên đã hết hạn.",
  admin_rate_limit: "Hãy đợi một phút rồi thử đăng nhập lại.",
  account_check_failed: "Không xác minh được khóa Cursor hoặc không lấy được danh sách model.",
  account_changed: "Tài khoản vừa được thay đổi. Hãy tải lại và thử lại.",
  duplicate_name: "Tên này đã được sử dụng.",
  invalid_models: "Hãy chọn model có trong tài khoản Cursor này.",
}

export async function api<T>(path: string, method = "GET", payload?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch("/admin/api" + path, {
      method,
      credentials: "same-origin",
      headers: { "X-Adapter-Admin": "1", "Content-Type": "application/json" },
      body: payload === undefined ? undefined : JSON.stringify(payload),
    })
  } catch {
    throw new ApiError(0, "Không kết nối được với adapter. Hãy thử lại.")
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    const error = data?.error
    throw new ApiError(response.status, errorMessages[error?.code] ?? error?.message ?? "Yêu cầu thất bại.")
  }
  return response.json()
}

export const formatNumber = new Intl.NumberFormat("vi-VN")
const dateFormat = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" })

export function formatDate(timestamp: number | null) {
  return timestamp === null ? "—" : dateFormat.format(timestamp * 1000)
}

export function keyStatus(key: ClientKey, now = Date.now() / 1000) {
  if (key.revoked_at !== null) return "Đã thu hồi"
  if (key.expires_at !== null && key.expires_at <= now) return "Hết hạn"
  return "Có hiệu lực"
}
