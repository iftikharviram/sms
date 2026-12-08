"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useMemo, useState } from "react"
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  Legend,
} from "recharts"
import { financeApi, expensesApi, expenseCategoriesApi, type FinanceQuery, type FinancePeriod } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, apiErrorMessage } from "@/lib/utils"
import type { Expense, ExpenseCategory, FinanceSummary, FinanceTrend, FinanceBreakdownRow } from "@/lib/types"
import { TrendingUp, TrendingDown, Wallet, Plus, Search, Undo2, Trash2, CalendarRange, Layers } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

type Tab = "overview" | "expenses" | "categories"

const PERIOD_OPTIONS: { value: FinancePeriod; label: string }[] = [
  { value: "today", label: "Today" },
  { value: "yesterday", label: "Yesterday" },
  { value: "this_week", label: "This Week" },
  { value: "last_week", label: "Last Week" },
  { value: "this_month", label: "This Month" },
  { value: "last_month", label: "Last Month" },
  { value: "this_quarter", label: "This Quarter" },
  { value: "this_year", label: "This Year" },
  { value: "last_year", label: "Last Year" },
  { value: "custom", label: "Custom Range" },
]

const METHOD_OPTIONS = [
  { value: "", label: "All Accounts" },
  { value: "cash", label: "Cash" },
  { value: "bank", label: "Bank" },
  { value: "card", label: "Card" },
  { value: "mobile", label: "Mobile Wallet" },
  { value: "other", label: "Other" },
]

function usePeriodState() {
  const [period, setPeriod] = useState<FinancePeriod>("this_month")
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [method, setMethod] = useState("")

  const query: FinanceQuery = useMemo(() => {
    const base: FinanceQuery = { period }
    if (period === "custom") {
      if (fromDate) base.from_date = fromDate
      if (toDate) base.to_date = toDate
    }
    if (method) base.payment_method = method
    return base
  }, [period, fromDate, toDate, method])

  return { period, setPeriod, fromDate, setFromDate, toDate, setToDate, method, setMethod, query }
}

function PeriodBar({
  period, setPeriod, fromDate, setFromDate, toDate, setToDate, method, setMethod,
}: ReturnType<typeof usePeriodState>) {
  return (
    <Card>
      <CardContent className="py-4 flex flex-wrap items-end gap-3">
        <div className="w-44">
          <Select label="Period" options={PERIOD_OPTIONS} value={period} onChange={(e) => setPeriod(e.target.value as FinancePeriod)} />
        </div>
        {period === "custom" && (
          <>
            <div className="w-44"><Input label="From" type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} /></div>
            <div className="w-44"><Input label="To" type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} /></div>
          </>
        )}
        <div className="w-44">
          <Select label="Payment Account" options={METHOD_OPTIONS} value={method} onChange={(e) => setMethod(e.target.value)} />
        </div>
      </CardContent>
    </Card>
  )
}

function FinancePageInner() {
  const [tab, setTab] = useState<Tab>("overview")

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Income &amp; Expenses</h1>
        <p className="text-sm text-gray-500 mt-1">Fee collections, daily expenses and payroll — daily, weekly, monthly and yearly</p>
      </div>

      <div className="flex gap-1 border-b overflow-x-auto">
        {([
          { key: "overview", label: "Overview", icon: Wallet },
          { key: "expenses", label: "Expenses", icon: TrendingDown },
          { key: "categories", label: "Categories", icon: Layers },
        ] as const).map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={`flex items-center gap-2 px-4 py-2.5 text-sm font-medium border-b-2 transition-colors whitespace-nowrap cursor-pointer ${
              tab === key ? "border-blue-600 text-blue-600" : "border-transparent text-gray-500 hover:text-gray-700"
            }`}
          >
            <Icon className="w-4 h-4" />
            {label}
          </button>
        ))}
      </div>

      {tab === "overview" && <OverviewTab />}
      {tab === "expenses" && <ExpensesTab />}
      {tab === "categories" && <CategoriesTab />}
    </div>
  )
}

function PeriodNotice({ query }: { query: FinanceQuery }) {
  if (query.period !== "custom" || (query.from_date && query.to_date)) return null
  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
      Select both From and To dates to run the custom range report.
    </div>
  )
}

function OverviewTab() {
  const periodState = usePeriodState()
  const { query } = periodState
  const ready = query.period !== "custom" || (!!query.from_date && !!query.to_date)

  const summary = useQuery({
    queryKey: ["finance-summary", query],
    queryFn: () => financeApi.summary(query).then((r) => r.data as FinanceSummary),
    enabled: ready,
  })

  const trend = useQuery({
    queryKey: ["finance-trend", query],
    queryFn: () => financeApi.trend(query).then((r) => r.data as FinanceTrend),
    enabled: ready,
  })

  const incomeBreakdown = useQuery({
    queryKey: ["finance-income", query],
    queryFn: () => financeApi.incomeBreakdown(query).then((r) => r.data as FinanceBreakdownRow[]),
    enabled: ready,
  })

  const expenseBreakdown = useQuery({
    queryKey: ["finance-expense-breakdown", query],
    queryFn: () => financeApi.expenseBreakdown(query).then((r) => r.data as FinanceBreakdownRow[]),
    enabled: ready,
  })

  const s = summary.data
  const net = s?.net ?? 0

  if (!ready || !s) {
    return (
      <div className="space-y-6">
        <PeriodBar {...periodState} />
        <PeriodNotice query={query} />
        {!ready && <Spinner />}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <PeriodBar {...periodState} />
      <PeriodNotice query={query} />

      <div className="flex items-center gap-2 text-sm text-gray-500">
        <CalendarRange className="w-4 h-4" />
        <span>{s.period.label}</span>
        {s.payment_method && <Badge variant="info">{s.payment_method}</Badge>}
      </div>

      <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
        <Card>
          <CardContent className="py-5">
            <div className="flex items-center justify-between">
              <p className="text-sm text-gray-500">Income (All Sources)</p>
              <TrendingUp className="w-5 h-5 text-green-600" />
            </div>
            <p className="text-xl sm:text-3xl font-bold text-green-600 mt-2">{formatCurrency(s?.income.total_income ?? s?.income.fee_collected)}</p>
            <p className="text-xs text-gray-500 mt-1">
              {s?.income.payment_count ?? 0} fee payment(s)
              {(s?.income.store_sale_count ?? 0) > 0 ? ` · ${s.income.store_sale_count} store sale(s)` : ""}
              {(s?.income.penalty_count ?? 0) > 0 ? ` · ${s.income.penalty_count} fine(s)` : ""}
            </p>
            {((s?.income.store_sales ?? 0) > 0 || (s?.income.penalty_income ?? 0) > 0) && (
              <p className="text-xs text-green-700 mt-0.5">
                Fees {formatCurrency(s?.income.fee_collected ?? 0)}
                {(s?.income.store_sales ?? 0) > 0 ? ` · Store ${formatCurrency(s.income.store_sales)}` : ""}
                {(s?.income.penalty_income ?? 0) > 0 ? ` · Fines ${formatCurrency(s.income.penalty_income)}` : ""}
              </p>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardContent className="py-5">
            <div className="flex items-center justify-between">
              <p className="text-sm text-gray-500">Expenses</p>
              <TrendingDown className="w-5 h-5 text-red-600" />
            </div>
            <p className="text-xl sm:text-3xl font-bold text-red-600 mt-2">{formatCurrency(s?.expenses.total)}</p>
            <p className="text-xs text-gray-500 mt-1">
              {formatCurrency(s?.expenses.operational)} operational + {formatCurrency(s?.expenses.payroll)} payroll
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="py-5">
            <div className="flex items-center justify-between">
              <p className="text-sm text-gray-500">Net Result</p>
              <Wallet className={`w-5 h-5 ${net >= 0 ? "text-green-600" : "text-red-600"}`} />
            </div>
            <p className={`text-xl sm:text-3xl font-bold mt-2 ${net >= 0 ? "text-green-600" : "text-red-600"}`}>{formatCurrency(net)}</p>
            <p className="text-xs text-gray-500 mt-1">Income − Expenses</p>
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
        <Card>
          <CardContent className="py-5">
            <p className="text-sm text-gray-500">Fees Invoiced (period)</p>
            <p className="text-xl font-bold mt-1">{formatCurrency(s?.income.fees_invoiced)}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="py-5">
            <p className="text-sm text-gray-500">Outstanding Fees (all time)</p>
            <p className="text-xl font-bold text-amber-600 mt-1">{formatCurrency(s?.income.outstanding_fees)}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="py-5">
            <p className="text-sm text-gray-500">Collection Rate</p>
            <p className="text-xl font-bold mt-1">
              {s && s.income.fees_invoiced > 0
                ? `${Math.round((s.income.fee_collected / s.income.fees_invoiced) * 100)}%`
                : "—"}
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex items-center justify-between gap-3 flex-wrap">
          <h2 className="font-semibold">Monthly Trend</h2>
          <span className="text-xs text-gray-500">Income vs Expenses</span>
        </CardHeader>
        <CardContent className="pt-4">
          {trend.isLoading ? (
            <Spinner />
          ) : (
            <div style={{ height: 320 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={trend.data?.rows || []} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => formatCurrency(v)} width={90} />
                  <Tooltip formatter={(value) => formatCurrency(Number(value))} />
                  <Legend />
                  <Bar dataKey="income" name="Income" fill="#16a34a" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="expense" name="Expenses" fill="#dc2626" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <h2 className="font-semibold text-green-700">Income Breakdown</h2>
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Source</th>
                  <th className="text-center px-4 py-3 text-xs font-medium text-gray-500 uppercase">Payments</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(incomeBreakdown.data || []).map((row) => (
                  <tr key={row.key} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm">{row.label}</td>
                    <td className="px-4 py-3 text-sm text-center text-gray-500">{row.count}</td>
                    <td className="px-6 py-3 text-sm text-right font-medium text-green-700">{formatCurrency(row.amount)}</td>
                  </tr>
                ))}
                {incomeBreakdown.data?.length === 0 && (
                  <tr><td colSpan={3} className="px-6 py-6 text-center text-sm text-gray-500">No income recorded for this period</td></tr>
                )}
              </tbody>
              <tfoot className="bg-gray-50 border-t font-semibold">
                <tr>
                  <td className="px-6 py-3 text-sm">Total</td>
                  <td />
                  <td className="px-6 py-3 text-sm text-right text-green-700">{formatCurrency(s?.income.total_income ?? s?.income.fee_collected)}</td>
                </tr>
              </tfoot>
            </table>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="font-semibold text-red-700">Expense Breakdown</h2>
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Category</th>
                  <th className="text-center px-4 py-3 text-xs font-medium text-gray-500 uppercase">Entries</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(expenseBreakdown.data || []).map((row) => (
                  <tr key={row.key + row.label} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm">{row.label}</td>
                    <td className="px-4 py-3 text-sm text-center text-gray-500">{row.count}</td>
                    <td className="px-6 py-3 text-sm text-right font-medium text-red-700">{formatCurrency(row.amount)}</td>
                  </tr>
                ))}
                {expenseBreakdown.data?.length === 0 && (
                  <tr><td colSpan={3} className="px-6 py-6 text-center text-sm text-gray-500">No expenses for this period</td></tr>
                )}
              </tbody>
              <tfoot className="bg-gray-50 border-t font-semibold">
                <tr>
                  <td className="px-6 py-3 text-sm">Total</td>
                  <td />
                  <td className="px-6 py-3 text-sm text-right text-red-700">{formatCurrency(s?.expenses.total)}</td>
                </tr>
              </tfoot>
            </table>
          </CardContent>
        </Card>
      </div>

      <p className="text-xs text-gray-400">
        Income is recorded automatically: fee payments, cash store sales (Inventory) and collected penalty fines — no manual entry needed.
        Credit store sales join later, when the parent pays the challan. Expenses = manual entries + finalized salaries + auto stock purchases (restock).
        Reversed expenses are excluded. Use the payment account filter to split cash vs bank.
      </p>
    </div>
  )
}

const EMPTY_EXPENSE_FORM = {
  expense_date: new Date().toISOString().split("T")[0],
  expense_category_id: "",
  description: "",
  amount: "",
  payment_method: "cash",
  vendor_name: "",
  reference: "",
  notes: "",
}

type ExpenseForm = typeof EMPTY_EXPENSE_FORM

function ExpenseFormModal({
  open, onClose, editId, form, setForm, categoryOptions, onSubmit, pending,
}: {
  open: boolean
  onClose: () => void
  editId: number | null
  form: ExpenseForm
  setForm: React.Dispatch<React.SetStateAction<ExpenseForm>>
  categoryOptions: { value: number; label: string }[]
  onSubmit: (e: React.FormEvent) => void
  pending: boolean
}) {
  return (
    <Modal open={open} onClose={onClose} title={editId ? "Edit Expense" : "Add Expense"}>
      <form onSubmit={onSubmit} className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <Input label="Date" type="date" value={form.expense_date} onChange={(e) => setForm((p) => ({ ...p, expense_date: e.target.value }))} required />
          <Select
            label="Category"
            options={categoryOptions}
            placeholder="Select category"
            value={form.expense_category_id}
            onChange={(e) => setForm((p) => ({ ...p, expense_category_id: e.target.value }))}
            required
          />
        </div>
        <Input label="Description" value={form.description} onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))} placeholder="e.g. Pencils and registers" required />
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <Input label="Amount" type="number" min="0.01" step="0.01" value={form.amount} onChange={(e) => setForm((p) => ({ ...p, amount: e.target.value }))} required />
          <Select
            label="Paid From"
            options={METHOD_OPTIONS.filter((m) => m.value !== "").map((m) => ({ value: m.value, label: m.label }))}
            value={form.payment_method}
            onChange={(e) => setForm((p) => ({ ...p, payment_method: e.target.value }))}
          />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <Input label="Vendor" value={form.vendor_name} onChange={(e) => setForm((p) => ({ ...p, vendor_name: e.target.value }))} placeholder="Optional" />
          <Input label="Reference / Bill #" value={form.reference} onChange={(e) => setForm((p) => ({ ...p, reference: e.target.value }))} placeholder="Optional" />
        </div>
        <Input label="Notes" value={form.notes} onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))} placeholder="Optional" />
        <div className="flex justify-end gap-3 pt-2">
          <Button variant="secondary" type="button" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={pending}>
            {editId ? "Save Changes" : "Save Expense"}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

function ExpensesTab() {
  const queryClient = useQueryClient()
  const periodState = usePeriodState()
  const { query } = periodState
  const [search, setSearch] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState(EMPTY_EXPENSE_FORM)

  const { data: categories } = useQuery({
    queryKey: ["expense-categories"],
    queryFn: () => expenseCategoriesApi.list().then((r) => r.data as ExpenseCategory[]),
  })

  const ready = query.period !== "custom" || (!!query.from_date && !!query.to_date)

  // The summary resolves period presets (this_month, last_week, ...) into real dates
  const { data: summary } = useQuery({
    queryKey: ["finance-summary", query],
    queryFn: () => financeApi.summary(query).then((r) => r.data as FinanceSummary),
    enabled: ready,
  })

  const range = useMemo(() => (summary ? { from_date: summary.period.from_date, to_date: summary.period.to_date } : {}), [summary])

  const { data: expenses, isLoading } = useQuery({
    queryKey: ["expenses", query, range],
    queryFn: () => expensesApi.list({
      from_date: range.from_date,
      to_date: range.to_date,
      payment_method: query.payment_method,
      limit: 500,
    }).then((r) => r.data as Expense[]),
    enabled: ready && !!summary,
  })

  const createMutation = useMutation({
    mutationFn: (data: unknown) => expensesApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["expenses"] })
      queryClient.invalidateQueries({ queryKey: ["finance-summary"] })
      queryClient.invalidateQueries({ queryKey: ["finance-expense-breakdown"] })
      setShowModal(false)
      setForm(EMPTY_EXPENSE_FORM)
      toast.success("Expense recorded")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save expense")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => expensesApi.update(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["expenses"] })
      queryClient.invalidateQueries({ queryKey: ["finance-summary"] })
      queryClient.invalidateQueries({ queryKey: ["finance-expense-breakdown"] })
      setShowModal(false)
      setEditId(null)
      toast.success("Expense updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update expense")),
  })

  const reverseMutation = useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) => expensesApi.reverse(id, reason),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["expenses"] })
      queryClient.invalidateQueries({ queryKey: ["finance-summary"] })
      queryClient.invalidateQueries({ queryKey: ["finance-expense-breakdown"] })
      toast.success("Expense reversed")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to reverse expense")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => expensesApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["expenses"] })
      queryClient.invalidateQueries({ queryKey: ["finance-summary"] })
      queryClient.invalidateQueries({ queryKey: ["finance-expense-breakdown"] })
      toast.success("Expense deleted")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete expense")),
  })

  const categoryOptions = (categories || []).map((c) => ({ value: c.id, label: c.name }))

  const openEdit = (expense: Expense) => {
    setEditId(expense.id)
    setForm({
      expense_date: expense.expense_date,
      expense_category_id: String(expense.expense_category_id),
      description: expense.description,
      amount: String(expense.amount),
      payment_method: expense.payment_method,
      vendor_name: expense.vendor_name || "",
      reference: expense.reference || "",
      notes: expense.notes || "",
    })
    setShowModal(true)
  }

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    const payload = {
      expense_date: form.expense_date,
      expense_category_id: Number(form.expense_category_id),
      description: form.description,
      amount: Number(form.amount),
      payment_method: form.payment_method,
      vendor_name: form.vendor_name || null,
      reference: form.reference || null,
      notes: form.notes || null,
    }
    if (editId) updateMutation.mutate({ id: editId, data: payload })
    else createMutation.mutate(payload)
  }

  const filtered = (expenses || []).filter((e) =>
    !search ||
    e.description.toLowerCase().includes(search.toLowerCase()) ||
    (e.category_name || "").toLowerCase().includes(search.toLowerCase()) ||
    (e.vendor_name || "").toLowerCase().includes(search.toLowerCase())
  )

  const activeTotal = filtered.filter((e) => e.status === "active").reduce((sum, e) => sum + e.amount, 0)

  if (!ready) {
    return (
      <div className="space-y-6">
        <PeriodBar {...periodState} />
        <PeriodNotice query={query} />
        <div className="flex justify-end">
          <Button onClick={() => { setEditId(null); setForm(EMPTY_EXPENSE_FORM); setShowModal(true) }}>
            <Plus className="w-4 h-4 mr-2" /> Add Expense
          </Button>
        </div>
        <ExpenseFormModal
          open={showModal}
          onClose={() => setShowModal(false)}
          editId={editId}
          form={form}
          setForm={setForm}
          categoryOptions={(categories || []).map((c) => ({ value: c.id, label: c.name }))}
          onSubmit={submit}
          pending={createMutation.isPending || updateMutation.isPending}
        />
      </div>
    )
  }

  if (isLoading || !summary) return <Spinner />

  return (
    <div className="space-y-6">
      <PeriodBar {...periodState} />
      <PeriodNotice query={query} />

      <div className="flex flex-wrap gap-4 items-center justify-between">
        <div className="relative flex-1 max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search description, category, vendor..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <span className="text-sm text-gray-500">
            Active total: <span className="font-semibold text-red-700">{formatCurrency(activeTotal)}</span>
          </span>
          <Button onClick={() => { setEditId(null); setForm(EMPTY_EXPENSE_FORM); setShowModal(true) }}>
            <Plus className="w-4 h-4 mr-2" /> Add Expense
          </Button>
        </div>
      </div>

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Date</th>
                <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Category</th>
                <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Description</th>
                <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Vendor</th>
                <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Method</th>
                <th className="text-right px-4 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {filtered.map((expense) => (
                <tr key={expense.id} className={`hover:bg-gray-50 ${expense.status === "reversed" ? "opacity-50" : ""}`}>
                  <td className="px-6 py-3 text-sm whitespace-nowrap">{formatDate(expense.expense_date)}</td>
                  <td className="px-4 py-3 text-sm">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: expense.category_color || "#9ca3af" }} />
                      {expense.category_name}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-sm">{expense.description}</td>
                  <td className="px-4 py-3 text-sm text-gray-500">{expense.vendor_name || "—"}</td>
                  <td className="px-4 py-3 text-sm capitalize">{expense.payment_method}</td>
                  <td className="px-4 py-3 text-sm text-right font-medium">{formatCurrency(expense.amount)}</td>
                  <td className="px-4 py-3">
                    <Badge variant={expense.status === "active" ? "success" : "danger"}>{expense.status}</Badge>
                  </td>
                  <td className="px-6 py-3 text-right">
                    <div className="flex justify-end gap-2">
                      <Button variant="ghost" size="sm" onClick={() => openEdit(expense)} disabled={expense.status !== "active"} title="Edit">
                        ✎
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        title="Reverse"
                        disabled={expense.status !== "active"}
                        onClick={() => {
                          const reason = prompt("Reversal reason?")
                          if (reason && reason.trim()) reverseMutation.mutate({ id: expense.id, reason: reason.trim() })
                        }}
                      >
                        <Undo2 className="w-4 h-4 text-amber-600" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        title="Delete"
                        onClick={() => {
                          if (confirm("Delete this expense permanently? Prefer reversing for audit trail.")) deleteMutation.mutate(expense.id)
                        }}
                      >
                        <Trash2 className="w-4 h-4 text-red-500" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
              {filtered.length === 0 && (
                <tr><td colSpan={8} className="px-6 py-8 text-center text-sm text-gray-500">No expenses found for this filter</td></tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <ExpenseFormModal
        open={showModal}
        onClose={() => setShowModal(false)}
        editId={editId}
        form={form}
        setForm={setForm}
        categoryOptions={categoryOptions}
        onSubmit={submit}
        pending={createMutation.isPending || updateMutation.isPending}
      />
    </div>
  )
}

function CategoriesTab() {
  const queryClient = useQueryClient()
  const [name, setName] = useState("")
  const [color, setColor] = useState("#3b82f6")
  const [editId, setEditId] = useState<number | null>(null)

  const { data: categories, isLoading } = useQuery({
    queryKey: ["expense-categories"],
    queryFn: () => expenseCategoriesApi.list({ include_inactive: true }).then((r) => r.data as ExpenseCategory[]),
  })

  const createMutation = useMutation({
    mutationFn: (data: unknown) => expenseCategoriesApi.create(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["expense-categories"] }); setName(""); toast.success("Category created") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to create category")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => expenseCategoriesApi.update(id, data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["expense-categories"] }); setEditId(null); setName(""); toast.success("Category updated") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update category")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => expenseCategoriesApi.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["expense-categories"] }); toast.success("Category deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Cannot delete a category that has expenses")),
  })

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader><h2 className="font-semibold">{editId ? "Rename Category" : "New Category"}</h2></CardHeader>
        <CardContent className="pt-4">
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(e) => {
              e.preventDefault()
              if (!name.trim()) return
              if (editId) updateMutation.mutate({ id: editId, data: { name: name.trim(), color } })
              else createMutation.mutate({ name: name.trim(), color })
            }}
          >
            <div className="flex-1 min-w-52"><Input label="Category Name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Generator Fuel" required /></div>
            <div className="w-28">
              <label className="block text-sm font-medium text-gray-700 mb-1">Color</label>
              <input type="color" value={color} onChange={(e) => setColor(e.target.value)} className="h-9 w-full rounded-lg border border-gray-300 cursor-pointer" />
            </div>
            <Button type="submit" loading={createMutation.isPending || updateMutation.isPending}>{editId ? "Save" : "Add"}</Button>
            {editId && <Button variant="secondary" type="button" onClick={() => { setEditId(null); setName("") }}>Cancel</Button>}
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Category</th>
                <th className="text-center px-4 py-3 text-xs font-medium text-gray-500 uppercase">Expenses</th>
                <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Type</th>
                <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {(categories || []).map((cat) => (
                <tr key={cat.id} className="hover:bg-gray-50">
                  <td className="px-6 py-3 text-sm">
                    <span className="inline-flex items-center gap-2">
                      <span className="w-3 h-3 rounded-full" style={{ backgroundColor: cat.color || "#9ca3af" }} />
                      {cat.name}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-sm text-center">{cat.expense_count}</td>
                  <td className="px-4 py-3 text-sm">{cat.is_default ? "Default" : "Custom"}</td>
                  <td className="px-4 py-3"><Badge variant={cat.is_active ? "success" : "neutral"}>{cat.is_active ? "Active" : "Inactive"}</Badge></td>
                  <td className="px-6 py-3 text-right">
                    <div className="flex justify-end gap-2">
                      <Button variant="ghost" size="sm" onClick={() => { setEditId(cat.id); setName(cat.name); setColor(cat.color || "#3b82f6") }}>✎</Button>
                      <Button variant="ghost" size="sm" onClick={() => updateMutation.mutate({ id: cat.id, data: { is_active: !cat.is_active } })}>
                        {cat.is_active ? "Disable" : "Enable"}
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => { if (confirm(`Delete category "${cat.name}"?`)) deleteMutation.mutate(cat.id) }}>
                        <Trash2 className="w-4 h-4 text-red-500" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  )
}

export default function FinancePage() {
  return (
    <PermissionGate codename="view_finance">
      <FinancePageInner />
    </PermissionGate>
  )
}
