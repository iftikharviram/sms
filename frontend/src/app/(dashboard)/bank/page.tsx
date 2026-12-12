"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { financialApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, apiErrorMessage } from "@/lib/utils"
import type { CashBook, FinancialAccount, FinancialBalances, FinancialTransfer } from "@/lib/types"
import { ArrowLeftRight, Landmark, Pencil, Plus } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const PERIODS = [
  { value: "today", label: "Today" },
  { value: "yesterday", label: "Yesterday" },
  { value: "this_week", label: "This Week" },
  { value: "this_month", label: "This Month" },
  { value: "this_year", label: "This Year" },
  { value: "custom", label: "Custom Range" },
]

const METHODS = [
  { value: "cash", label: "Cash" },
  { value: "bank_transfer", label: "Bank Transfer" },
  { value: "cheque", label: "Cheque" },
  { value: "online", label: "Online" },
  { value: "other", label: "Other" },
]

/**
 * Bank Management: every account the school holds, the bank book for the
 * chosen period, and the transfer screen used to move money between accounts.
 * A cash-to-bank deposit is recorded as a TRANSFER - it is never income.
 */
function BankPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [period, setPeriod] = useState("this_month")
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [showTransfer, setShowTransfer] = useState(false)
  const [form, setForm] = useState({
    from_account_id: "",
    to_account_id: "",
    amount: "",
    transfer_date: new Date().toISOString().split("T")[0],
    method: "bank_transfer",
    reference: "",
    notes: "",
  })
  // The bank account number a parent deposits into - edited here, printed on
  // the fee challan. Null = no modal open.
  const [editingBank, setEditingBank] = useState<FinancialAccount | null>(null)
  const [bankForm, setBankForm] = useState({ bank_name: "", account_number: "" })
  const custom = period === "custom"

  const { data: balances, isLoading: loadingBalances } = useQuery({
    queryKey: ["financial-balances"],
    queryFn: () => financialApi.balances().then((r) => r.data as FinancialBalances),
  })

  const { data: book, isLoading: loadingBook } = useQuery({
    queryKey: ["bank-book", period, fromDate, toDate],
    queryFn: () =>
      financialApi
        .bankBook({ period, from_date: custom ? fromDate : undefined, to_date: custom ? toDate : undefined })
        .then((r) => r.data as CashBook),
    enabled: !custom || (!!fromDate && !!toDate),
  })

  const { data: transfers } = useQuery({
    queryKey: ["financial-transfers"],
    queryFn: () => financialApi.transfers.list({ limit: 100 }).then((r) => r.data as FinancialTransfer[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["financial-balances"] })
    queryClient.invalidateQueries({ queryKey: ["bank-book"] })
    queryClient.invalidateQueries({ queryKey: ["cash-book"] })
    queryClient.invalidateQueries({ queryKey: ["financial-transfers"] })
    queryClient.invalidateQueries({ queryKey: ["financial-transactions"] })
    queryClient.invalidateQueries({ queryKey: ["accountant-dashboard"] })
  }

  const createTransfer = useMutation({
    mutationFn: (data: unknown) => financialApi.transfers.create(data),
    onSuccess: () => {
      invalidate()
      setShowTransfer(false)
      toast.success("Transfer recorded - both legs posted, nothing counted as income")
    },
    onError: (e) => toast.error(apiErrorMessage(e, "Transfer failed")),
  })

  const saveBankDetails = useMutation({
    mutationFn: ({ id, data }: { id: number; data: { bank_name: string | null; account_number: string | null } }) =>
      financialApi.accounts.update(id, data),
    onSuccess: () => {
      invalidate()
      setEditingBank(null)
      toast.success("Bank details saved - they now print on the fee challan")
    },
    onError: (e) => toast.error(apiErrorMessage(e, "Saving bank details failed")),
  })

  const openBankEdit = (account: FinancialAccount) => {
    setBankForm({ bank_name: account.bank_name ?? "", account_number: account.account_number ?? "" })
    setEditingBank(account)
  }

  const accounts: FinancialAccount[] = balances?.accounts || []
  const bankAccounts = accounts.filter((a) => a.account_type === "bank")
  const cashAccounts = accounts.filter((a) => a.account_type !== "bank")
  let running = book ? Number(book.opening_balance) : 0

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Bank Management</h1>
          <p className="text-sm text-gray-500 mt-1">
            Accounts, bank book and transfers between them
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <Select label="Period" options={PERIODS} value={period} onChange={(e) => setPeriod(e.target.value)} className="w-44" />
          {custom && (
            <>
              <Input label="From" type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} className="w-40" />
              <Input label="To" type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} className="w-40" />
            </>
          )}
          {can("manage_finance") && (
            <Button onClick={() => setShowTransfer(true)}>
              <Plus className="w-4 h-4 mr-2" /> New Transfer
            </Button>
          )}
        </div>
      </div>

      {loadingBalances ? (
        <div className="py-4"><Spinner /></div>
      ) : (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Cash in hand</p><p className="text-xl font-bold">{formatCurrency(balances?.cash_in_hand)}</p></CardContent></Card>
          <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Bank balance</p><p className="text-xl font-bold text-blue-700">{formatCurrency(balances?.bank_balance)}</p></CardContent></Card>
          <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Total</p><p className="text-xl font-bold">{formatCurrency(balances?.total)}</p></CardContent></Card>
          <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Accounts</p><p className="text-xl font-bold">{accounts.length}</p></CardContent></Card>
        </div>
      )}

      <div className="grid lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Landmark className="w-5 h-5 text-indigo-600" />
              <h2 className="font-semibold">Accounts</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {accounts.length ? (
              accounts.map((account) => (
                <div key={account.id} className="flex items-center justify-between rounded-lg border px-4 py-3">
                  <div>
                    <p className="text-sm font-medium">{account.name}</p>
                    <p className="text-xs text-gray-500 capitalize">
                      {account.account_type}
                      {account.bank_name ? ` · ${account.bank_name}` : ""}
                      {account.account_number ? ` · ${account.account_number}` : ""}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    {account.account_type === "bank" && can("manage_finance") && (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => openBankEdit(account)}
                        title="Bank details printed on the fee challan"
                      >
                        <Pencil className="w-4 h-4" />
                      </Button>
                    )}
                    <span className={`text-sm font-semibold ${account.account_type === "bank" ? "text-blue-700" : "text-gray-900"}`}>
                      {formatCurrency(account.balance)}
                    </span>
                  </div>
                </div>
              ))
            ) : (
              <p className="text-sm text-gray-400">No accounts yet</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <ArrowLeftRight className="w-5 h-5 text-emerald-600" />
              <h2 className="font-semibold">Recent Transfers</h2>
            </div>
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-4 py-2 text-xs font-medium text-gray-500 uppercase">Date</th>
                  <th className="text-left px-4 py-2 text-xs font-medium text-gray-500 uppercase">From → To</th>
                  <th className="text-right px-4 py-2 text-xs font-medium text-gray-500 uppercase">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {transfers?.length ? (
                  transfers.map((t) => (
                    <tr key={t.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2 text-gray-500">{formatDate(t.transfer_date)}</td>
                      <td className="px-4 py-2">
                        {accounts.find((a) => a.id === t.from_account_id)?.name || t.from_account_id} →{" "}
                        {accounts.find((a) => a.id === t.to_account_id)?.name || t.to_account_id}
                      </td>
                      <td className="px-4 py-2 text-right font-medium">{formatCurrency(t.amount)}</td>
                    </tr>
                  ))
                ) : (
                  <tr><td colSpan={3} className="px-4 py-6 text-center text-gray-500">No transfers yet</td></tr>
                )}
              </tbody>
            </table>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Landmark className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">Bank Book</h2>
            </div>
            <span className="text-sm text-gray-500">
              {book ? `${formatDate(book.from_date)} – ${formatDate(book.to_date)}` : ""}
            </span>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          {loadingBook ? (
            <div className="py-10"><Spinner /></div>
          ) : (
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Date</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Description</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Category</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">In</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Out</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Balance</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                <tr className="bg-gray-50/60">
                  <td colSpan={5} className="px-6 py-2 text-sm font-medium text-gray-600">Opening balance</td>
                  <td className="px-6 py-2 text-sm text-right font-medium">{formatCurrency(book?.opening_balance)}</td>
                </tr>
                {book?.rows.length ? (
                  book.rows.map((row) => {
                    running += row.direction === "debit" ? Number(row.amount) : -Number(row.amount)
                    return (
                      <tr key={row.id} className="hover:bg-gray-50">
                        <td className="px-6 py-3 text-sm text-gray-500">{formatDate(row.txn_date)}</td>
                        <td className="px-6 py-3 text-sm">{row.description || "-"}</td>
                        <td className="px-6 py-3 text-sm text-gray-500">{row.category || "-"}</td>
                        <td className="px-6 py-3 text-sm text-right text-green-600">
                          {row.direction === "debit" ? formatCurrency(row.amount) : "-"}
                        </td>
                        <td className="px-6 py-3 text-sm text-right text-red-600">
                          {row.direction === "credit" ? formatCurrency(row.amount) : "-"}
                        </td>
                        <td className="px-6 py-3 text-sm text-right font-medium">{formatCurrency(running)}</td>
                      </tr>
                    )
                  })
                ) : (
                  <tr>
                    <td colSpan={6} className="px-6 py-10 text-center text-sm text-gray-500">
                      No bank movement in this period
                    </td>
                  </tr>
                )}
                <tr className="bg-blue-50">
                  <td colSpan={5} className="px-6 py-3 text-sm font-semibold text-blue-900">Closing balance</td>
                  <td className="px-6 py-3 text-sm text-right font-semibold text-blue-900">{formatCurrency(book?.closing_balance)}</td>
                </tr>
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>

      <ModalTransfer
        open={showTransfer}
        onClose={() => setShowTransfer(false)}
        form={form}
        setForm={setForm}
        accounts={accounts}
        cashAccounts={cashAccounts}
        bankAccounts={bankAccounts}
        onSubmit={() => {
          createTransfer.mutate({
            from_account_id: Number(form.from_account_id),
            to_account_id: Number(form.to_account_id),
            amount: Number(form.amount),
            transfer_date: form.transfer_date,
            method: form.method,
            reference: form.reference || null,
            notes: form.notes || null,
          })
        }}
        pending={createTransfer.isPending}
      />

      <ModalBankDetails
        account={editingBank}
        form={bankForm}
        setForm={setBankForm}
        onClose={() => setEditingBank(null)}
        onSubmit={() => {
          if (!editingBank) return
          saveBankDetails.mutate({
            id: editingBank.id,
            data: {
              bank_name: bankForm.bank_name.trim() || null,
              account_number: bankForm.account_number.trim() || null,
            },
          })
        }}
        pending={saveBankDetails.isPending}
      />
    </div>
  )
}

function ModalTransfer({
  open,
  onClose,
  form,
  setForm,
  accounts,
  onSubmit,
  pending,
}: {
  open: boolean
  onClose: () => void
  form: {
    from_account_id: string
    to_account_id: string
    amount: string
    transfer_date: string
    method: string
    reference: string
    notes: string
  }
  setForm: React.Dispatch<React.SetStateAction<typeof form>>
  accounts: FinancialAccount[]
  cashAccounts: FinancialAccount[]
  bankAccounts: FinancialAccount[]
  onSubmit: () => void
  pending: boolean
}) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" onClick={onClose}>
      <div className="w-full max-w-md rounded-xl bg-white p-6 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-lg font-semibold mb-1">New Transfer</h2>
        <p className="text-sm text-gray-500 mb-4">
          A transfer moves money between accounts. Both legs post to the ledger and
          <strong> nothing here counts as income</strong>.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            onSubmit()
          }}
          className="space-y-4"
        >
          <Select
            label="From account"
            options={accounts.map((a) => ({ value: a.id, label: `${a.name} (${formatCurrency(a.balance)})` }))}
            placeholder="Select"
            value={form.from_account_id}
            onChange={(e) => setForm((p) => ({ ...p, from_account_id: e.target.value }))}
            required
          />
          <Select
            label="To account"
            options={accounts.map((a) => ({ value: a.id, label: `${a.name} (${formatCurrency(a.balance)})` }))}
            placeholder="Select"
            value={form.to_account_id}
            onChange={(e) => setForm((p) => ({ ...p, to_account_id: e.target.value }))}
            required
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input label="Amount" type="number" min="0.01" step="0.01" value={form.amount} onChange={(e) => setForm((p) => ({ ...p, amount: e.target.value }))} required />
            <Input label="Date" type="date" value={form.transfer_date} onChange={(e) => setForm((p) => ({ ...p, transfer_date: e.target.value }))} required />
          </div>
          <Select label="Method" options={METHODS} value={form.method} onChange={(e) => setForm((p) => ({ ...p, method: e.target.value }))} />
          <Input label="Reference" value={form.reference} onChange={(e) => setForm((p) => ({ ...p, reference: e.target.value }))} />
          <Input label="Notes" value={form.notes} onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={onClose}>Cancel</Button>
            <Button type="submit" loading={pending}>Record Transfer</Button>
          </div>
        </form>
      </div>
    </div>
  )
}

/**
 * Set the account number the school's fee is paid into. It prints on all
 * three copies of the fee challan as "Deposit in", so leaving it empty is a
 * real choice: the challan then carries no bank line at all, only the PSID.
 */
function ModalBankDetails({
  account,
  form,
  setForm,
  onClose,
  onSubmit,
  pending,
}: {
  account: FinancialAccount | null
  form: { bank_name: string; account_number: string }
  setForm: React.Dispatch<React.SetStateAction<typeof form>>
  onClose: () => void
  onSubmit: () => void
  pending: boolean
}) {
  if (!account) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" onClick={onClose}>
      <div className="w-full max-w-md rounded-xl bg-white p-6 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-lg font-semibold mb-1">Bank details &mdash; {account.name}</h2>
        <p className="text-sm text-gray-500 mb-4">
          Printed on all three copies of the fee challan as <strong>Deposit in</strong>.
          Leave the account number empty and the challan prints no bank line at all.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            onSubmit()
          }}
          className="space-y-4"
        >
          <Input
            label="Bank name"
            value={form.bank_name}
            onChange={(e) => setForm((p) => ({ ...p, bank_name: e.target.value }))}
            placeholder="e.g. Habib Bank Limited"
            autoComplete="off"
          />
          <Input
            label="Account number"
            value={form.account_number}
            onChange={(e) => setForm((p) => ({ ...p, account_number: e.target.value }))}
            placeholder="e.g. 1234567890123456"
            autoComplete="off"
            spellCheck={false}
          />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={onClose}>Cancel</Button>
            <Button type="submit" loading={pending}>Save</Button>
          </div>
        </form>
      </div>
    </div>
  )
}

export default function BankPage() {
  return (
    <PermissionGate codename="view_finance">
      <BankPageInner />
    </PermissionGate>
  )
}
