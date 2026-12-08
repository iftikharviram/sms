"use client"

import { createContext, useContext, useEffect, useState, useCallback } from "react"
import { useRouter } from "next/navigation"
import { authApi } from "./api"
import type { User } from "./types"

interface AuthContextType {
  user: User | null
  loading: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => void
  isAuthenticated: boolean
  /** Make one of MY assigned roles the active one (dashboard/sidebar switch). */
  switchRole: (roleId: number) => Promise<void>
}

const AuthContext = createContext<AuthContextType>({
  user: null,
  loading: true,
  login: async () => {},
  logout: async () => {},
  isAuthenticated: false,
  switchRole: async () => {},
})

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const router = useRouter()

  const fetchUser = useCallback(async () => {
    const res = await authApi.me()
    setUser(res.data)
    return res.data
  }, [])

  useEffect(() => {
    let cancelled = false
    Promise.resolve(localStorage.getItem("access_token"))
      .then(token => {
        if (!token) return
        return authApi.me()
          .then(res => {
            if (!cancelled) setUser(res.data)
          })
          .catch(() => {
            localStorage.removeItem("access_token")
            localStorage.removeItem("refresh_token")
          })
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => { cancelled = true }
  }, [])

  const login = async (username: string, password: string) => {
    const res = await authApi.login({ username, password })
    localStorage.setItem("access_token", res.data.access_token)
    localStorage.setItem("refresh_token", res.data.refresh_token)
    const me = await fetchUser()
    // Students have no dashboard - drop them straight on their own profile.
    const isStudent = !!me && !me.is_superuser && me.role?.name === "Student"
    router.push(isStudent ? "/profile" : "/dashboard")
  }

  const logout = () => {
    localStorage.removeItem("access_token")
    localStorage.removeItem("refresh_token")
    setUser(null)
    router.push("/login")
  }

  // Role switching after login: the backend only activates a role the login
  // already holds, so this never widens what the person can do - it just
  // moves the dashboard/sidebar to the other portal.
  const switchRole = async (roleId: number) => {
    const res = await authApi.switchRole(roleId)
    setUser(res.data)
    router.push("/dashboard")
  }

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, isAuthenticated: !!user, switchRole }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)

/** Roles that run the school rather than consume their own records. */
const STAFF_ROLES = [
  "Admin",
  "Teacher",
  "Accountant",
  "Principal",
  "Registrar",
  "Examiner",
  "Receptionist",
  "Transport Manager",
  "Librarian",
]

/** Role/permission helpers shared by dashboard pages. */
export function usePermission() {
  const { user } = useAuth()
  // The ACTIVE role picks the dashboard/sidebar (role-switching after login).
  const roleName = user?.role?.name ?? ""
  // Every role the login holds: permissions UNION across this set, and any
  // portal-role check below may consult it via hasRole().
  const roleNames = user ? [...new Set([...(user.roles ?? []).map(r => r.name), ...(user.role ? [user.role.name] : [])])] : []
  const isSuper = !!user?.is_superuser
  // Platform (school-less) superadmin: the only account that may see the
  // Schools module. A school-scoped superuser (is_superuser but a school_id)
  // is just that school's admin and must not manage schools.
  const isPlatformSuper = isSuper && !user?.school_id
  // Students, parents and families only ever see their own records. The
  // Accountant and Principal are staff too - they get the finance workspace.
  const isSelfService = !!user && !isSuper && !STAFF_ROLES.includes(roleName)
  const allPermissions = user
    ? [...new Set((user.roles ?? []).flatMap(r => r.permissions.map(p => p.codename)).concat(user.role?.permissions.map(p => p.codename) ?? []))]
    : []
  return {
    user,
    roleName,
    /** Names of every assigned role (multi-role RBAC). */
    roleNames,
    isSuper,
    isPlatformSuper,
    isSelfService,
    isStudent: roleName === "Student",
    isParent: roleName === "Parent",
    /** Runs the money workspace (writes what their permissions allow). */
    isAccountant: roleName === "Accountant",
    /** Read-only financial overview + approvals by default. */
    isPrincipal: roleName === "Principal",
    /** Runs the admission lifecycle: inquiries, admissions, records, exits. */
    isRegistrar: roleName === "Registrar",
    /** Runs the examination desk: date sheets, marks, results, report cards. */
    isExaminer: roleName === "Examiner",
    /** Runs the front desk: visitors, calls, appointments, parent inquiries. */
    isReceptionist: roleName === "Receptionist",
    /** Runs the fleet: routes, vehicles, drivers, allocations, maintenance, bus attendance. */
    isTransportManager: roleName === "Transport Manager",
    /** Runs the library: catalog and categories, issuing and returns, overdue, fines. */
    isLibrarian: roleName === "Librarian",
    /** Either half of the finance workspace. */
    isFinanceRole: roleName === "Accountant" || roleName === "Principal",
    isStaff: !isSelfService,
    /** True when the login holds ANY of the named roles. */
    hasRole: (...names: string[]) => names.some(n => roleNames.includes(n)),
    /** Permission granted by ANY assigned role (the union rule). */
    can: (codename: string) => isSuper || allPermissions.includes(codename),
  }
}
