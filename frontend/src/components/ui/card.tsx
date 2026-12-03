import type { ComponentProps } from "react"
import { cn } from "@/lib/utils"

export function Card({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("rounded-lg border border-border bg-card", className)} {...props} />
}

export function Empty({ children }: ComponentProps<"p">) {
  return <p className="p-3 text-sm text-muted-foreground">{children}</p>
}
