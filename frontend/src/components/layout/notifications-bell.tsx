"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState, useRef, useEffect } from "react"
import { useRouter } from "next/navigation"
import { Bell, CheckCheck, BookOpenCheck } from "lucide-react"
import { notificationsApi } from "@/lib/api"
import { formatDate } from "@/lib/utils"
import type { NotificationList } from "@/lib/types"

export function NotificationsBell() {
  const router = useRouter()
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  const query = useQuery({
    queryKey: ["notifications"],
    queryFn: () => notificationsApi.list(30).then((r) => r.data as NotificationList),
    refetchInterval: 60000,
  })

  const readAllMutation = useMutation({
    mutationFn: () => notificationsApi.markAllRead(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications"] }),
  })

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener("mousedown", handleClick)
    return () => document.removeEventListener("mousedown", handleClick)
  }, [])

  const unread = query.data?.unread_count || 0
  const items = query.data?.items || []

  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => setOpen((p) => !p)}
        className="relative p-3 sm:p-2 text-gray-400 hover:text-gray-600 rounded-lg hover:bg-gray-100 cursor-pointer"
        title="Notifications"
      >
        <Bell className="w-5 h-5" />
        {unread > 0 && (
          <span className="absolute top-1 right-1 min-w-4 h-4 px-1 rounded-full bg-red-500 text-white text-[10px] flex items-center justify-center">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 mt-2 w-80 bg-white rounded-xl shadow-lg border border-gray-200 z-50 overflow-hidden">
          <div className="flex items-center justify-between px-4 py-3 border-b">
            <p className="font-semibold text-sm">Notifications</p>
            {unread > 0 && (
              <button
                onClick={() => readAllMutation.mutate()}
                className="text-xs text-blue-600 hover:underline flex items-center gap-1 cursor-pointer"
              >
                <CheckCheck className="w-3.5 h-3.5" /> Mark all read
              </button>
            )}
          </div>
          <div className="max-h-80 overflow-y-auto">
            {items.length ? (
              items.map((n) => (
                <button
                  key={n.id}
                  onClick={() => {
                    if (n.homework_id) {
                      setOpen(false)
                      router.push("/homework")
                    }
                  }}
                  className={`w-full text-left px-4 py-3 border-b last:border-0 hover:bg-gray-50 cursor-pointer ${n.is_read ? "" : "bg-blue-50/60"}`}
                >
                  <div className="flex items-start gap-2">
                    <span className={`mt-0.5 rounded-full p-1 ${n.is_read ? "bg-gray-100 text-gray-400" : "bg-blue-100 text-blue-600"}`}>
                      <BookOpenCheck className="w-3.5 h-3.5" />
                    </span>
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-gray-900">{n.title}</p>
                      {n.message && <p className="text-xs text-gray-500 mt-0.5 truncate">{n.message}</p>}
                      <p className="text-[11px] text-gray-400 mt-1">{formatDate(n.created_at)}</p>
                    </div>
                    {!n.is_read && <span className="ml-auto mt-1.5 w-2 h-2 rounded-full bg-blue-500 shrink-0" />}
                  </div>
                </button>
              ))
            ) : (
              <p className="text-sm text-gray-400 text-center py-6">No notifications</p>
            )}
          </div>
        </div>
      )}
    </div>
  )
}