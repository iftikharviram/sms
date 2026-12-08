"use client"

import type { ReactNode } from "react"
import Link from "next/link"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import { ShieldAlert } from "lucide-react"

interface PermissionGateProps {
  /** Permission codename required for staff roles. */
  codename?: string
  /** Only the platform superadmin (the account with no school) may open the page. */
  superOnly?: boolean
  /** Students/parents get their own branch of this page instead of the staff UI. */
  allowSelfService?: boolean
  /** Role names allowed in addition to holders of `codename`. */
  roles?: string[]
  children: ReactNode
}

/** Blocks roles that cannot use a page so they never see a wall of 403s. */
export function PermissionGate({
  codename,
  superOnly,
  allowSelfService,
  roles,
  children,
}: PermissionGateProps) {
  const { isPlatformSuper, isSelfService, roleName, can } = usePermission()

  if (allowSelfService && isSelfService) return <>{children}</>
  if (isSelfService) return <AccessDenied />
  if (superOnly && !isPlatformSuper) return <AccessDenied />
  if (roles && roles.includes(roleName)) return <>{children}</>
  if (codename && !can(codename)) return <AccessDenied />
  return <>{children}</>
}

export function AccessDenied() {
  return (
    <Card>
      <CardContent className="py-14 text-center">
        <ShieldAlert className="w-10 h-10 mx-auto text-gray-300" />
        <h1 className="text-xl font-semibold mt-4">You don&apos;t have access to this page</h1>
        <p className="text-sm text-gray-500 mt-2">
          Your role doesn&apos;t include the permission required here.
        </p>
        <Link href="/dashboard">
          <Button variant="secondary" className="mt-5">Back to Dashboard</Button>
        </Link>
      </CardContent>
    </Card>
  )
}
