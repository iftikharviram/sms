"use client"

import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { financialApi, fileUrl } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate } from "@/lib/utils"
import type { FinancialDocument } from "@/lib/types"
import { FolderOpen, ExternalLink, Paperclip } from "lucide-react"
import { PermissionGate } from "@/components/permission-gate"

/**
 * Financial Documents: every receipt and slip the finance team attached to an
 * expense or an income entry, in one place, filterable and openable.
 */
function FinancialDocumentsPageInner() {
  const [kind, setKind] = useState("")
  const [search, setSearch] = useState("")

  const { data: documents, isLoading } = useQuery({
    queryKey: ["financial-documents"],
    queryFn: () =>
      financialApi
        .documents({ limit: 300 })
        .then((r) => (r.data?.documents ?? r.data ?? []) as FinancialDocument[]),
  })

  const visible = (documents || []).filter((doc) => {
    if (kind && doc.kind !== kind) return false
    if (!search) return true
    const needle = search.toLowerCase()
    return (
      doc.title.toLowerCase().includes(needle) ||
      doc.file_name.toLowerCase().includes(needle) ||
      (doc.category || "").toLowerCase().includes(needle)
    )
  })

  const open = (doc: FinancialDocument) => {
    const url = fileUrl(doc.url)
    if (url) window.open(url, "_blank")
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Financial Documents</h1>
        <p className="text-sm text-gray-500 mt-1">
          Receipts and supporting slips attached to expenses and other income
        </p>
      </div>

      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 py-4">
          <Input
            label="Search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Title, file name or category..."
            className="w-full sm:w-72"
          />
          <Select
            label="Type"
            options={[
              { value: "", label: "All documents" },
              { value: "expense", label: "Expense receipts" },
              { value: "income", label: "Income slips" },
            ]}
            value={kind}
            onChange={(e) => setKind(e.target.value)}
            className="w-56"
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <FolderOpen className="w-5 h-5 text-indigo-600" />
            <h2 className="font-semibold">{visible.length} document(s)</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          {isLoading ? (
            <div className="py-10">
              <Spinner />
            </div>
          ) : (
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Date</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Type</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Title</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Category</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">File</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Added by</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Open</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {visible.length ? (
                  visible.map((doc) => (
                    <tr key={`${doc.kind}-${doc.id}`} className="hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm text-gray-500">{formatDate(doc.doc_date)}</td>
                      <td className="px-6 py-3 text-sm capitalize text-gray-500">{doc.kind}</td>
                      <td className="px-6 py-3 text-sm">{doc.title}</td>
                      <td className="px-6 py-3 text-sm text-gray-500">{doc.category || "-"}</td>
                      <td className="px-6 py-3 text-sm text-right font-medium">
                        {formatCurrency(doc.amount)}
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-500 font-mono">
                        <span className="inline-flex items-center gap-1">
                          <Paperclip className="w-3.5 h-3.5" />
                          {doc.file_name}
                        </span>
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-500">{doc.created_by || "-"}</td>
                      <td className="px-6 py-3 text-right">
                        <button
                          onClick={() => open(doc)}
                          className="inline-flex items-center gap-1 text-sm text-blue-600 hover:underline"
                        >
                          View <ExternalLink className="w-3.5 h-3.5" />
                        </button>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={8} className="px-6 py-10 text-center text-sm text-gray-500">
                      No documents yet - attach a receipt from Expense Management or Income Management
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

export default function FinancialDocumentsPage() {
  return (
    <PermissionGate codename="view_finance">
      <FinancialDocumentsPageInner />
    </PermissionGate>
  )
}
