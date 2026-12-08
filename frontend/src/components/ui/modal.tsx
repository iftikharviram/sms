"use client"

import { useEffect, type ReactNode } from "react"
import { X } from "lucide-react"

interface ModalProps {
  open: boolean
  onClose: () => void
  title: string
  children: ReactNode
  size?: "sm" | "md" | "lg" | "xl" | "full"
}

const sizeStyles: Record<string, string> = {
  sm: "max-w-sm",
  md: "max-w-lg",
  lg: "max-w-3xl",
  xl: "max-w-5xl",
  full: "max-w-full max-h-full w-screen h-screen m-0 rounded-none",
}

export function Modal({ open, onClose, title, children, size = "md" }: ModalProps) {
  useEffect(() => {
    if (open) document.body.style.overflow = "hidden"
    else document.body.style.overflow = ""
    return () => { document.body.style.overflow = "" }
  }, [open])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div className="fixed inset-0 bg-gradient-to-br from-gray-900/70 to-gray-800/50 print:hidden" onClick={onClose} />
      <div className={`relative z-50 w-full mx-4 bg-white shadow-2xl overflow-y-auto ${sizeStyles[size]}`}
        style={size === "full" ? { maxHeight: "100dvh" } : { maxHeight: "85vh" }}>
        <div className={`sticky top-0 z-10 flex items-center justify-between px-6 py-4 print:hidden ${size === "full" ? "bg-gradient-to-r from-emerald-600 to-teal-600 text-white" : "border-b border-[var(--pane-border,#e5e7eb)] bg-[var(--pane-head,#f9fafb)]"}`}>
          <h2 className={`text-lg font-bold flex items-center gap-2 ${size === "full" ? "" : "text-[var(--pane-title,#111827)]"}`}>{title}</h2>
          <button onClick={onClose} className={`p-1.5 rounded-lg cursor-pointer transition-colors ${size === "full" ? "hover:bg-white/20 text-white/80 hover:text-white" : "hover:bg-gray-100"}`}>
            <X className="w-5 h-5" />
          </button>
        </div>
        <div className={size === "full" ? "p-6" : "px-6 py-4"}>{children}</div>
      </div>
    </div>
  )
}
