import { describe, expect, it } from "vitest"
import { keyStatus, type ClientKey } from "./api"

describe("client key status", () => {
  const active: ClientKey = { id: 1, prefix: "adp_test", created_at: 1, expires_at: null, revoked_at: null }

  it("reports unlimited and unexpired keys as active", () => {
    expect(keyStatus(active, 3)).toBe("Có hiệu lực")
    expect(keyStatus({ ...active, expires_at: 4 }, 3)).toBe("Có hiệu lực")
  })

  it("expires at the boundary and gives revocation priority", () => {
    expect(keyStatus({ ...active, expires_at: 3 }, 3)).toBe("Hết hạn")
    expect(keyStatus({ ...active, expires_at: 3, revoked_at: 2 }, 3)).toBe("Đã thu hồi")
  })
})
