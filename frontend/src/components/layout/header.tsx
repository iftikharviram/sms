"use client"

import { Menu, LogOut, User, ChevronsUpDown, Check } from "lucide-react"
import { useState, useRef, useEffect } from "react"
import { useAuth } from "@/lib/auth"
import { NotificationsBell } from "@/components/layout/notifications-bell"
import type { Role } from "@/lib/types"

interface HeaderProps {
  onMenuClick: () => void
}

export function Header({ onMenuClick }: HeaderProps) {
  const { user, logout, switchRole } = useAuth()
  const isStudent = !!user && !user.is_superuser && user.role?.name === "Student"
  const [switching, setSwitching] = useState(false)
  const [open, setOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)

  // Every role this login holds (multi-role RBAC); >1 means the person can
  // pick which portal dashboard opens after login.
  const assigned: Role[] = (() => {
    const byId = new Map<number, Role>()
    for (const r of user?.roles ?? []) byId.set(r.id, r)
    if (user?.role) byId.set(user.role.id, user.role)
    return [...byId.values()]
  })()
  const multiRole = assigned.length > 1

  useEffect(() => {
    if (!open) return
    const onClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener("mousedown", onClick)
    return () => document.removeEventListener("mousedown", onClick)
  }, [open])

  const pick = async (roleId: number) => {
    setOpen(false)
    if (roleId === user?.role_id) return
    setSwitching(true)
    try {
      await switchRole(roleId)
    } finally {
      setSwitching(false)
    }
  }

  return (
    <header className="sticky top-0 z-30 bg-white border-b border-gray-200 px-4 lg:px-6 py-3 print:hidden">
      <div className="flex items-center justify-between">
        <button onClick={onMenuClick} className="p-3 sm:p-2 rounded-lg hover:bg-gray-100 lg:hidden cursor-pointer">
          <Menu className="w-5 h-5" />
        </button>

        <div className="hidden lg:block" />

        <div className="flex items-center gap-4">
          {!isStudent && <NotificationsBell />}
          <div className="flex items-center gap-2 text-sm">
            <div className="w-8 h-8 rounded-full bg-blue-100 flex items-center justify-center">
              <User className="w-4 h-4 text-blue-600" />
            </div>
            <div className="hidden sm:block">
              <p className="font-medium text-gray-900">{user?.username || "User"}</p>
              {multiRole ? (
                // Role switcher: choose which held role drives the dashboard.
                <div className="relative" ref={menuRef}>
                  <button
                    onClick={() => setOpen((v) => !v)}
                    disabled={switching}
                    className="flex items-center gap-1 text-xs text-blue-600 hover:text-blue-800 cursor-pointer disabled:opacity-60"
                    title="Switch active role"
                  >
                    {user?.role?.name || "Staff"}
                    <ChevronsUpDown className="w-3 h-3" />
                  </button>
                  {open && (
                    <div className="absolute right-0 mt-1 w-48 bg-white border border-gray-200 rounded-lg shadow-lg py-1 z-50">
                      <p className="px-3 py-1 text-[11px] uppercase text-gray-400">Switch portal</p>
                      {assigned.map((r) => (
                        <button
                          key={r.id}
                          onClick={() => pick(r.id)}
                          className="w-full flex items-center justify-between px-3 py-1.5 text-xs text-left hover:bg-gray-50 cursor-pointer"
                        >
                          <span>{r.name}</span>
                          {r.id === user?.role_id && <Check className="w-3.5 h-3.5 text-blue-600" />}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <p className="text-xs text-gray-500">{user?.role?.name || "Staff"}</p>
              )}
            </div>
          </div>
          <button
            onClick={logout}
            className="p-3 sm:p-2 text-gray-400 hover:text-gray-600 rounded-lg hover:bg-gray-100 cursor-pointer"
            title="Logout"
          >
            <LogOut className="w-5 h-5" />
          </button>
        </div>
      </div>
    </header>
  )
}
