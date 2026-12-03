import type { ComponentProps, ReactNode } from "react"
import { cn } from "@/lib/utils"

const control = "min-h-11 w-full rounded-md border border-input bg-card px-3 py-2 text-sm"

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(control, className)} {...props} />
}

export function Select({ className, ...props }: ComponentProps<"select">) {
  return <select className={cn(control, className)} {...props} />
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="grid gap-1.5 text-sm font-medium">
      {label}
      {children}
    </label>
  )
}

export function ErrorMessage({ message }: { message: string }) {
  return message ? (
    <p role="alert" className="rounded-md border border-neutral-400 bg-muted px-3 py-2 text-sm">{message}</p>
  ) : null
}

export function Badge({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center rounded-md border border-border bg-muted px-2 py-1 text-xs font-medium">
      {children}
    </span>
  )
}
