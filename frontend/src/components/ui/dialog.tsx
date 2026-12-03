import * as DialogPrimitive from "@radix-ui/react-dialog"
import { X } from "lucide-react"
import type { ReactNode } from "react"

export function Dialog({
  title, description, trigger, open, onOpenChange, children,
}: {
  title: string
  description?: string
  trigger: ReactNode
  open: boolean
  onOpenChange: (open: boolean) => void
  children: ReactNode
}) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Trigger asChild>{trigger}</DialogPrimitive.Trigger>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-40 bg-black/40" />
        <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-50 max-h-[90dvh] w-[calc(100%-1.5rem)] max-w-md -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-lg border border-border bg-card p-4 shadow-xl">
          <DialogPrimitive.Title className="pr-9 text-base font-semibold">{title}</DialogPrimitive.Title>
          <DialogPrimitive.Description className={description ? "mt-1 pr-8 text-sm text-muted-foreground" : "sr-only"}>
            {description ?? title}
          </DialogPrimitive.Description>
          <DialogPrimitive.Close
            aria-label="Đóng"
            className="absolute top-2 right-2 inline-flex size-8 items-center justify-center rounded-md hover:bg-muted pointer-coarse:size-11"
          >
            <X className="size-4" />
          </DialogPrimitive.Close>
          <div className="mt-3">{children}</div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  )
}
