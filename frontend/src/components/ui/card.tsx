import type { ComponentProps } from "react"
import { cn } from "@/lib/utils"

export function Card({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("rounded-xl border border-border bg-card shadow-xs", className)} {...props} />
}

export function Empty({ children }: ComponentProps<"p">) {
  return <p className="p-5 text-sm text-muted-foreground">{children}</p>
}
