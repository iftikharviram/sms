import { forwardRef, type ButtonHTMLAttributes } from "react"
import { cn } from "@/lib/utils"

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "danger" | "ghost" | "outline"
  size?: "sm" | "md" | "lg"
  loading?: boolean
}

const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "primary", size = "md", loading, disabled, children, ...props }, ref) => {
    return (
      <button
        ref={ref}
        disabled={disabled || loading}
        className={cn(
          "inline-flex items-center justify-center rounded-lg font-medium transition-colors focus:outline-none focus:ring-2 focus:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer",
          {
            // Primary actions take the page hue (the `--pane-*` variables
            // published by the dashboard layout). White on *-700 clears AA
            // for every hue; the literal blue below is the fallback for
            // buttons rendered outside <main>.
            "bg-[var(--pane-accent,#2563eb)] text-white hover:bg-[var(--pane-accent-dark,#1d4ed8)] focus:ring-[var(--pane-accent,#2563eb)]": variant === "primary",
            "bg-gray-100 text-gray-900 hover:bg-gray-200 focus:ring-gray-400": variant === "secondary",
            "bg-red-600 text-white hover:bg-red-700 focus:ring-red-500": variant === "danger",
            "bg-transparent text-gray-600 hover:bg-gray-100 focus:ring-gray-400": variant === "ghost",
            "border border-gray-300 bg-white text-gray-700 hover:bg-gray-50 focus:ring-blue-500": variant === "outline",
          },
          {
            // Mobile-first: below `sm` the compact sizes get a full 44px
            // tap target (12px padding + 20px line-height) because a
            // 28px `py-1.5 text-xs` button is too small to hit reliably on
            // a phone. From 640px up the original compact metrics return,
            // so desktop density is unchanged.
            "px-3 py-3 text-sm sm:px-2.5 sm:py-1.5 sm:text-xs": size === "sm",
            "px-4 py-3 text-sm sm:py-2": size === "md",
            "px-6 py-3 text-base": size === "lg",
          },
          className
        )}
        {...props}
      >
        {loading && (
          <svg className="animate-spin -ml-1 mr-2 h-4 w-4" fill="none" viewBox="0 0 24 24">
            <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
            <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
          </svg>
        )}
        {children}
      </button>
    )
  }
)
Button.displayName = "Button"

export default Button
