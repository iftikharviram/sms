import type { HTMLAttributes } from "react"
import { cn } from "@/lib/utils"

/**
 * Cards inherit the `--pane-*` variables published by the dashboard layout,
 * so their border, shadow and header follow the hue of the sidebar button
 * that opened the page. The `var()` fallbacks keep cards used outside <main>
 * looking exactly as before.
 */
export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "bg-white rounded-xl border border-[var(--pane-border,#e5e7eb)] shadow-[0_1px_3px_0_var(--pane-border,#e5e7eb),0_1px_2px_-1px_var(--pane-border,#e5e7eb)]",
        className
      )}
      {...props}
    />
  )
}

export function CardHeader({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "px-6 py-4 rounded-t-xl bg-[var(--pane-head,#f9fafb)] border-b-2 border-b-[var(--pane-accent,#2563eb)]",
        className
      )}
      {...props}
    />
  )
}

export function CardContent({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("px-6 py-4", className)} {...props} />
}
