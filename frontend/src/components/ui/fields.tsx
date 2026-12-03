import type { ComponentProps, ReactNode } from "react"
import { cn } from "@/lib/utils"

const control = "min-h-8 w-full rounded-md border border-input bg-card px-2.5 py-1 text-sm pointer-coarse:min-h-11 pointer-coarse:text-base"

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(control, className)} {...props} />
}

export function Select({ className, ...props }: ComponentProps<"select">) {
  return <select className={cn(control, className)} {...props} />
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="grid gap-1 text-sm font-medium">
      {label}
      {children}
    </label>
  )
}

export function ErrorMessage({ message }: { message: string }) {
  return message ? (
    <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-2.5 py-1.5 text-sm text-red-800">{message}</p>
  ) : null
}

const badgeTones = {
  neutral: "border-border bg-muted text-muted-foreground",
  success: "border-emerald-200 bg-emerald-50 text-emerald-800",
  warning: "border-amber-200 bg-amber-50 text-amber-900",
  danger: "border-red-200 bg-red-50 text-red-800",
  info: "border-sky-200 bg-sky-50 text-sky-800",
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: keyof typeof badgeTones }) {
  return (
    <span className={cn("inline-flex w-fit items-center gap-1 rounded-md border px-1.5 py-0.5 text-xs font-medium", badgeTones[tone])}>
      <span aria-hidden="true" className="size-1.5 shrink-0 rounded-full bg-current" />
      {children}
    </span>
  )
}
