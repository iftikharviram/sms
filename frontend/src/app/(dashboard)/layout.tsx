"use client"

import { useState, useEffect } from "react"
import { usePathname } from "next/navigation"
import { useAuth } from "@/lib/auth"
import { Sidebar } from "@/components/layout/sidebar"
import { Header } from "@/components/layout/header"
import { Spinner } from "@/components/ui/spinner"
import { AiAssistant } from "@/components/ai/ai-assistant"
import { hueFor, pageThemeVars } from "@/lib/theme"

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const { isAuthenticated, loading } = useAuth()
  const pathname = usePathname()

  useEffect(() => {
    if (!loading && !isAuthenticated) {
      window.location.href = "/login"
    }
  }, [loading, isAuthenticated])

  if (loading) return <Spinner />
  if (!isAuthenticated) return null

  // The hue of the clicked sidebar button, published as `--pane-*` variables
  // so the whole right-hand pane - background, cards, headings, primary
  // buttons - colours itself to match.
  const theme = pageThemeVars(hueFor(pathname))

  return (
    <div className="flex h-screen overflow-hidden">
      <Sidebar open={sidebarOpen} onClose={() => setSidebarOpen(false)} />
      <div className="flex-1 min-w-0 flex flex-col overflow-hidden">
        <Header onMenuClick={() => setSidebarOpen(true)} />
        <main
          style={theme}
          data-page-theme
          className="flex-1 min-h-0 overflow-y-auto p-4 lg:p-6 bg-[var(--pane-wash)]"
        >
          {children}
        </main>
      </div>
      <AiAssistant />
    </div>
  )
}
