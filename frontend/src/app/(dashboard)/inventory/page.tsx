"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useMemo, useRef, useState } from "react"
import { inventoryApi, studentsApi } from "@/lib/api"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage, formatCurrency, formatDate } from "@/lib/utils"
import { PermissionGate } from "@/components/permission-gate"
import { SearchableSelect } from "@/components/ui/searchable-select"
import { usePermission } from "@/lib/auth"
import type { InventoryCategory, InventoryItem, InventorySale, Student } from "@/lib/types"
import {
  AlertTriangle,
  Boxes,
  Coins,
  Eye,
  Package,
  PackagePlus,
  Pencil,
  Plus,
  Search,
  ShoppingCart,
  Trash2,
  TrendingUp,
  Wallet,
  X,
} from "lucide-react"
import { toast } from "sonner"

const CATEGORY_OPTIONS: { value: InventoryCategory; label: string }[] = [
  { value: "uniform", label: "Uniform" },
  { value: "book", label: "Book" },
  { value: "notebook", label: "Notebook" },
  { value: "stationery", label: "Stationery" },
  { value: "other", label: "Other" },
]

const categoryLabel = (value: string) =>
  CATEGORY_OPTIONS.find((c) => c.value === value)?.label ?? value.charAt(0).toUpperCase() + value.slice(1)

const categoryVariant = (value: string): "info" | "success" | "warning" | "neutral" => {
  if (value === "uniform") return "info"
  if (value === "book") return "success"
  if (value === "notebook") return "warning"
  return "neutral"
}

const invoiceVariant = (status?: string | null): "success" | "warning" | "danger" | "info" | "neutral" => {
  if (status === "paid") return "success"
  if (status === "partially_paid") return "info"
  if (status === "overdue") return "danger"
  if (status === "pending") return "warning"
  return "neutral"
}

const PAYMENT_METHOD_OPTIONS = [
  { value: "cash", label: "Cash" },
  { value: "bank", label: "Bank" },
  { value: "card", label: "Card" },
  { value: "mobile", label: "Mobile Wallet" },
  { value: "other", label: "Other" },
]

const methodLabel = (value: string) =>
  PAYMENT_METHOD_OPTIONS.find((m) => m.value === value)?.label ?? value.charAt(0).toUpperCase() + value.slice(1)

const today = () => new Date().toISOString().slice(0, 10)

/** Quantities are whole numbers in practice; show decimals only when present. */
const fmtQty = (n: number) =>
  Number.isInteger(n) ? String(n) : n.toLocaleString("en-IN", { maximumFractionDigits: 2 })

interface SaleLine {
  key: number
  item_id: string
  qty: string
  price: string
}

function StatCard({
  icon,
  label,
  value,
  hint,
  tone = "blue",
}: {
  icon: React.ReactNode
  label: string
  value: string
  hint?: string
  tone?: "blue" | "emerald" | "amber" | "violet"
}) {
  const tones = {
    blue: "bg-blue-50 text-blue-600",
    emerald: "bg-emerald-50 text-emerald-600",
    amber: "bg-amber-50 text-amber-600",
    violet: "bg-violet-50 text-violet-600",
  }
  return (
    <Card>
      {/* Phone: icon on top so the figure gets the card's full width - side by
          side at 171px wide the value was being ellipsised ("Rs 295,50…"). */}
      <CardContent className="p-4 flex flex-col sm:flex-row items-start gap-2 sm:gap-3">
        <div className={`w-9 h-9 sm:w-10 sm:h-10 rounded-lg flex items-center justify-center shrink-0 ${tones[tone]}`}>{icon}</div>
        <div className="min-w-0 w-full">
          <p className="text-xs font-medium text-gray-500 truncate">{label}</p>
          <p className="text-lg font-bold text-gray-900 break-words">{value}</p>
          {hint && <p className="text-xs text-gray-400 truncate">{hint}</p>}
        </div>
      </CardContent>
    </Card>
  )
}

function InventoryPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [tab, setTab] = useState<"items" | "sales">("items")

  // ---- items filters + modal ----
  const [search, setSearch] = useState("")
  const [categoryFilter, setCategoryFilter] = useState("")
  const [itemModal, setItemModal] = useState(false)
  const [editItemId, setEditItemId] = useState<number | null>(null)
  const [itemForm, setItemForm] = useState({
    name: "",
    category: "uniform",
    unit: "piece",
    cost_price: "",
    sale_price: "",
    stock_qty: "",
    low_stock_threshold: "",
    notes: "",
  })

  // ---- sales filters + modals ----
  const [salesFilter, setSalesFilter] = useState({ payment_type: "", from_date: "", to_date: "" })
  const [saleModal, setSaleModal] = useState(false)
  const [saleForm, setSaleForm] = useState({ sale_date: today(), payment_type: "cash", payment_method: "cash", student_id: "", notes: "" })
  const [lines, setLines] = useState<SaleLine[]>([{ key: 1, item_id: "", qty: "1", price: "" }])
  const [detailSale, setDetailSale] = useState<InventorySale | null>(null)
  const lineKey = useRef(2)

  // ---- restock (raises stock + auto-records the purchase as an expense) ----
  const [restockItem, setRestockItem] = useState<InventoryItem | null>(null)
  const [restockForm, setRestockForm] = useState({
    quantity: "",
    unit_cost: "",
    payment_method: "cash",
    expense_date: today(),
    notes: "",
  })

  // ---- queries ----
  const summary = useQuery({
    queryKey: ["inventory", "summary"],
    queryFn: () => inventoryApi.summary().then((r) => r.data),
  })

  const items = useQuery({
    queryKey: ["inventory", "items", search, categoryFilter],
    queryFn: () =>
      inventoryApi
        .items({ search: search || undefined, category: categoryFilter || undefined, include_inactive: true, limit: 500 })
        .then((r) => r.data as InventoryItem[]),
  })

  const sales = useQuery({
    queryKey: ["inventory", "sales", salesFilter],
    queryFn: () =>
      inventoryApi
        .sales({
          payment_type: salesFilter.payment_type || undefined,
          from_date: salesFilter.from_date || undefined,
          to_date: salesFilter.to_date || undefined,
          limit: 200,
        })
        .then((r) => r.data as InventorySale[]),
  })

  const students = useQuery({
    queryKey: ["students", "picker"],
    queryFn: () => studentsApi.list({ limit: 1000 }).then((r) => r.data as Student[]),
    enabled: saleForm.payment_type === "credit" && saleModal,
  })

  const activeItems = useMemo(() => (items.data ?? []).filter((i) => i.is_active), [items.data])
  const itemById = useMemo(() => new Map((items.data ?? []).map((i) => [i.id, i])), [items.data])

  // ---- mutations ----
  const saveItem = useMutation({
    mutationFn: ({ id, data }: { id: number | null; data: unknown }) =>
      id ? inventoryApi.updateItem(id, data) : inventoryApi.createItem(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inventory"] })
      setItemModal(false)
      toast.success(editItemId ? "Item updated" : "Item added to inventory")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save item")),
  })

  const deleteItem = useMutation({
    mutationFn: (id: number) => inventoryApi.deleteItem(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inventory"] })
      toast.success("Item removed")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete item")),
  })

  const createSale = useMutation({
    mutationFn: (data: unknown) => inventoryApi.createSale(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inventory"] })
      setSaleModal(false)
      toast.success("Sale recorded")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to record sale")),
  })

  const restockItemMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown; expense_total?: number }) => inventoryApi.restock(id, data),
    onSuccess: (_res, vars) => {
      const item = itemById.get(vars.id)
      queryClient.invalidateQueries({ queryKey: ["inventory"] })
      queryClient.invalidateQueries({ queryKey: ["finance"] })
      setRestockItem(null)
      toast.success(`${item?.name ?? "Stock"} restocked`, {
        description:
          vars.expense_total && vars.expense_total > 0
            ? `Purchase of ${formatCurrency(vars.expense_total)} recorded in Income & Expenses`
            : undefined,
      })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to restock")),
  })

  // ---- item modal helpers ----
  function openCreateItem() {
    setEditItemId(null)
    setItemForm({ name: "", category: "uniform", unit: "piece", cost_price: "", sale_price: "", stock_qty: "", low_stock_threshold: "", notes: "" })
    setItemModal(true)
  }

  function openEditItem(item: InventoryItem) {
    setEditItemId(item.id)
    setItemForm({
      name: item.name,
      category: item.category,
      unit: item.unit,
      cost_price: String(item.cost_price),
      sale_price: String(item.sale_price),
      stock_qty: String(item.stock_qty),
      low_stock_threshold: String(item.low_stock_threshold),
      notes: item.notes ?? "",
    })
    setItemModal(true)
  }

  function submitItem(e: React.FormEvent) {
    e.preventDefault()
    if (!itemForm.name.trim()) return toast.error("Item name is required")
    const payload = {
      name: itemForm.name.trim(),
      category: itemForm.category,
      unit: itemForm.unit.trim() || "piece",
      cost_price: Number(itemForm.cost_price) || 0,
      sale_price: Number(itemForm.sale_price) || 0,
      stock_qty: Number(itemForm.stock_qty) || 0,
      low_stock_threshold: Number(itemForm.low_stock_threshold) || 0,
      notes: itemForm.notes.trim() || null,
    }
    saveItem.mutate({ id: editItemId, data: payload })
  }

  // ---- sale modal helpers ----
  function resetSaleForm() {
    setSaleForm({ sale_date: today(), payment_type: "cash", payment_method: "cash", student_id: "", notes: "" })
    setLines([{ key: 1, item_id: "", qty: "1", price: "" }])
    lineKey.current = 2
  }

  function openSaleModal() {
    resetSaleForm()
    setSaleModal(true)
  }

  function updateLine(key: number, patch: Partial<SaleLine>) {
    setLines((prev) => prev.map((l) => (l.key === key ? { ...l, ...patch } : l)))
  }

  function onLineItemChange(key: number, itemId: string) {
    const item = itemById.get(Number(itemId))
    setLines((prev) => prev.map((l) => (l.key === key ? { ...l, item_id: itemId, price: item ? String(item.sale_price) : "" } : l)))
  }

  function addLine() {
    const key = lineKey.current++
    setLines((prev) => [...prev, { key, item_id: "", qty: "1", price: "" }])
  }

  function removeLine(key: number) {
    setLines((prev) => (prev.length > 1 ? prev.filter((l) => l.key !== key) : prev))
  }

  const saleTotal = useMemo(
    () =>
      lines.reduce((sum, l) => {
        const item = l.item_id ? itemById.get(Number(l.item_id)) : undefined
        const price = l.price !== "" ? Number(l.price) : (item?.sale_price ?? 0)
        return sum + (Number(l.qty) || 0) * (price || 0)
      }, 0),
    [lines, itemById]
  )

  function submitSale(e: React.FormEvent) {
    e.preventDefault()
    const validLines = lines.filter((l) => l.item_id)
    if (validLines.length === 0) return toast.error("Add at least one item to the sale")
    for (const l of validLines) {
      const item = itemById.get(Number(l.item_id))
      const qty = Number(l.qty)
      if (!qty || qty <= 0) return toast.error(`Quantity must be greater than zero${item ? ` for ${item.name}` : ""}`)
      if (item && qty > item.stock_qty)
        return toast.error(`Only ${fmtQty(item.stock_qty)} ${item.unit} of ${item.name} in stock`)
    }
    if (saleForm.payment_type === "credit" && !saleForm.student_id)
      return toast.error("Choose the student whose fee khata will receive this credit sale")

    const payload = {
      sale_date: saleForm.sale_date,
      payment_type: saleForm.payment_type,
      // drives the payment-account filter in Income & Expenses (cash sales only)
      payment_method: saleForm.payment_type === "cash" ? saleForm.payment_method : "cash",
      student_id: saleForm.payment_type === "credit" ? Number(saleForm.student_id) : null,
      notes: saleForm.notes.trim() || null,
      items: validLines.map((l) => ({
        item_id: Number(l.item_id),
        quantity: Number(l.qty),
        unit_price: l.price !== "" ? Number(l.price) : null,
      })),
    }
    createSale.mutate(payload)
  }

  // ---- restock modal helpers ----
  function openRestock(item: InventoryItem) {
    setRestockItem(item)
    setRestockForm({
      quantity: "",
      unit_cost: String(item.cost_price),
      payment_method: "cash",
      expense_date: today(),
      notes: "",
    })
  }

  function submitRestock(e: React.FormEvent) {
    e.preventDefault()
    if (!restockItem) return
    const quantity = Number(restockForm.quantity)
    if (!quantity || quantity <= 0) return toast.error("Quantity to add must be greater than zero")
    const unitCost = restockForm.unit_cost === "" ? null : Number(restockForm.unit_cost)
    if (unitCost !== null && (Number.isNaN(unitCost) || unitCost < 0))
      return toast.error("Unit cost must be zero or more")
    const totalCost = (unitCost ?? restockItem.cost_price) * quantity
    restockItemMutation.mutate({
      id: restockItem.id,
      data: {
        quantity,
        unit_cost: unitCost,
        payment_method: restockForm.payment_method,
        expense_date: restockForm.expense_date || null,
        notes: restockForm.notes.trim() || null,
      },
      expense_total: Math.round(totalCost * 100) / 100,
    })
  }

  const s = summary.data
  const noStock = activeItems.length === 0

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold">Inventory</h1>
          <p className="text-sm text-gray-500 mt-1">Stock items, sales and credit added to student fee khata</p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {can("create_inventory") && (
            <>
              <Button variant="secondary" onClick={openCreateItem}>
                <Plus className="w-4 h-4 mr-1.5" /> Add Item
              </Button>
              <Button onClick={openSaleModal} disabled={noStock}>
                <ShoppingCart className="w-4 h-4 mr-1.5" /> Record Sale
              </Button>
            </>
          )}
        </div>
      </div>

      {/* Summary */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard icon={<Boxes className="w-5 h-5" />} label="Active items" value={s ? String(s.active_items) : "—"} hint={s && s.low_stock_count > 0 ? `${s.low_stock_count} low on stock` : "All stocked"} tone="blue" />
        <StatCard icon={<Wallet className="w-5 h-5" />} label="Stock value (at cost)" value={s ? formatCurrency(s.stock_value) : "—"} tone="emerald" />
        <StatCard icon={<TrendingUp className="w-5 h-5" />} label="Sales this month" value={s ? formatCurrency(s.sales_this_month) : "—"} hint={s ? `Cash ${formatCurrency(s.cash_this_month)} · Credit ${formatCurrency(s.credit_this_month)}` : undefined} tone="violet" />
        <StatCard icon={<Coins className="w-5 h-5" />} label="Credit in fee khata" value={s ? formatCurrency(s.credit_outstanding) : "—"} hint="Unpaid store credit" tone="amber" />
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-2 border-b flex-wrap">
        {([
          { key: "items", label: "Stock Items", icon: Package },
          { key: "sales", label: "Sales", icon: ShoppingCart },
        ] as const).map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-sm font-medium border-b-2 -mb-px cursor-pointer transition-colors ${
              tab === t.key
                ? "border-blue-600 text-blue-600"
                : "border-transparent text-gray-500 hover:text-gray-800"
            }`}
          >
            <t.icon className="w-4 h-4" /> {t.label}
          </button>
        ))}
      </div>

      {/* ---------------- Stock items ---------------- */}
      {tab === "items" && (
        <Card>
          <CardContent className="p-4 space-y-4">
            <div className="flex items-center gap-3 flex-wrap">
              <div className="relative w-full sm:w-72">
                <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search items..."
                  className="w-full rounded-lg border border-gray-300 pl-9 pr-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                />
              </div>
              <div className="w-full sm:w-48">
                <Select
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                  placeholder="All categories"
                  options={CATEGORY_OPTIONS}
                />
              </div>
            </div>

            {items.isLoading ? (
              <div className="py-14 flex justify-center"><Spinner /></div>
            ) : (items.data ?? []).length === 0 ? (
              <div className="py-14 text-center text-sm text-gray-500">
                <Package className="w-8 h-8 mx-auto mb-2 text-gray-300" />
                {noStock ? "No items yet. Add your first stock item (uniforms, books, notebooks, pens...)." : "No items match your search."}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-sm">
                  <thead>
                    <tr className="text-left text-xs font-medium text-gray-500 uppercase border-b">
                      <th className="px-3 py-2.5">Item</th>
                      <th className="px-3 py-2.5">Category</th>
                      <th className="px-3 py-2.5 text-right">In stock</th>
                      <th className="px-3 py-2.5 text-right">Sale price</th>
                      <th className="px-3 py-2.5 text-right">Stock value</th>
                      <th className="px-3 py-2.5">Status</th>
                      <th className="px-3 py-2.5 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {(items.data ?? []).map((item) => (
                      <tr key={item.id} className={!item.is_active ? "opacity-50" : undefined}>
                        <td className="px-3 py-3">
                          <p className="font-medium text-gray-900">{item.name}</p>
                          {item.notes && <p className="text-xs text-gray-400 truncate max-w-[220px]">{item.notes}</p>}
                        </td>
                        <td className="px-3 py-3"><Badge variant={categoryVariant(item.category)}>{categoryLabel(item.category)}</Badge></td>
                        <td className="px-3 py-3 text-right">
                          <span className="font-medium">{fmtQty(item.stock_qty)}</span>
                          <span className="text-gray-400"> {item.unit}</span>
                          {item.is_active && item.low_stock && (
                            <div className="mt-1"><Badge variant="warning"><AlertTriangle className="w-3 h-3 mr-1" />Low</Badge></div>
                          )}
                        </td>
                        <td className="px-3 py-3 text-right">{formatCurrency(item.sale_price)}</td>
                        <td className="px-3 py-3 text-right text-gray-500">{formatCurrency(item.stock_qty * item.cost_price)}</td>
                        <td className="px-3 py-3">
                          <Badge variant={item.is_active ? "success" : "neutral"}>{item.is_active ? "Active" : "Inactive"}</Badge>
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex items-center justify-end gap-1">
                            {can("create_inventory") && can("create_expense") && item.is_active && (
                              <Button variant="ghost" size="sm" onClick={() => openRestock(item)} title="Restock — purchase more stock (recorded as an expense)">
                                <PackagePlus className="w-4 h-4 text-amber-600" />
                              </Button>
                            )}
                            {can("update_inventory") && (
                              <Button variant="ghost" size="sm" onClick={() => openEditItem(item)}>
                                <Pencil className="w-4 h-4 text-gray-500" />
                              </Button>
                            )}
                            {can("delete_inventory") && (
                              <Button
                                variant="ghost"
                                size="sm"
                                onClick={() => {
                                  if (confirm(`Delete "${item.name}"? Items already sold keep their history and are only deactivated.`))
                                    deleteItem.mutate(item.id)
                                }}
                              >
                                <Trash2 className="w-4 h-4 text-red-500" />
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* ---------------- Sales ---------------- */}
      {tab === "sales" && (
        <Card>
          <CardContent className="p-4 space-y-4">
            <div className="flex items-end gap-3 flex-wrap">
              <div className="w-full sm:w-44">
                <Select
                  value={salesFilter.payment_type}
                  onChange={(e) => setSalesFilter((p) => ({ ...p, payment_type: e.target.value }))}
                  placeholder="All payments"
                  options={[{ value: "cash", label: "Cash" }, { value: "credit", label: "Credit (khata)" }]}
                />
              </div>
              <div className="w-full sm:w-44">
                <label className="block text-sm font-medium text-gray-700 mb-1">From</label>
                <input
                  type="date"
                  value={salesFilter.from_date}
                  onChange={(e) => setSalesFilter((p) => ({ ...p, from_date: e.target.value }))}
                  className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                />
              </div>
              <div className="w-full sm:w-44">
                <label className="block text-sm font-medium text-gray-700 mb-1">To</label>
                <input
                  type="date"
                  value={salesFilter.to_date}
                  onChange={(e) => setSalesFilter((p) => ({ ...p, to_date: e.target.value }))}
                  className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                />
              </div>
            </div>

            {sales.isLoading ? (
              <div className="py-14 flex justify-center"><Spinner /></div>
            ) : (sales.data ?? []).length === 0 ? (
              <div className="py-14 text-center text-sm text-gray-500">
                <ShoppingCart className="w-8 h-8 mx-auto mb-2 text-gray-300" />
                No sales recorded yet.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-sm">
                  <thead>
                    <tr className="text-left text-xs font-medium text-gray-500 uppercase border-b">
                      <th className="px-3 py-2.5">Sale #</th>
                      <th className="px-3 py-2.5">Date</th>
                      <th className="px-3 py-2.5">Payment</th>
                      <th className="px-3 py-2.5">Student</th>
                      <th className="px-3 py-2.5 text-right">Total</th>
                      <th className="px-3 py-2.5">Khata</th>
                      <th className="px-3 py-2.5 text-right">Detail</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {(sales.data ?? []).map((sale) => (
                      <tr key={sale.id}>
                        <td className="px-3 py-3 font-medium text-gray-900">{sale.sale_number}</td>
                        <td className="px-3 py-3 text-gray-500">{formatDate(sale.sale_date)}</td>
                        <td className="px-3 py-3">
                          <Badge variant={sale.payment_type === "cash" ? "success" : "info"}>
                            {sale.payment_type === "cash" ? "Cash" : "Credit"}
                          </Badge>
                          {sale.payment_type === "cash" && sale.payment_method && sale.payment_method !== "cash" && (
                            <p className="text-xs text-gray-400 mt-0.5">{methodLabel(sale.payment_method)}</p>
                          )}
                        </td>
                        <td className="px-3 py-3 text-gray-700">{sale.student_name ?? <span className="text-gray-400">—</span>}</td>
                        <td className="px-3 py-3 text-right font-medium">{formatCurrency(sale.total_amount)}</td>
                        <td className="px-3 py-3">
                          {sale.payment_type === "credit" && sale.invoice_id ? (
                            <Badge variant={invoiceVariant(sale.invoice_status)}>
                              {formatCurrency(sale.invoice_balance ?? 0)} due
                            </Badge>
                          ) : (
                            <span className="text-xs text-gray-400">Paid</span>
                          )}
                        </td>
                        <td className="px-3 py-3 text-right">
                          <Button variant="ghost" size="sm" onClick={() => setDetailSale(sale)}>
                            <Eye className="w-4 h-4 text-gray-500" />
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* ---------------- Add / edit item modal ---------------- */}
      <Modal
        open={itemModal}
        onClose={() => setItemModal(false)}
        title={editItemId ? "Edit Item" : "Add Inventory Item"}
      >
        <form onSubmit={submitItem} className="space-y-4">
          <Input label="Item name" value={itemForm.name} onChange={(e) => setItemForm((p) => ({ ...p, name: e.target.value }))} placeholder="e.g. Class Uniform Shirt" required />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Select
              label="Category"
              value={itemForm.category}
              onChange={(e) => setItemForm((p) => ({ ...p, category: e.target.value }))}
              options={CATEGORY_OPTIONS}
            />
            <Input label="Unit" value={itemForm.unit} onChange={(e) => setItemForm((p) => ({ ...p, unit: e.target.value }))} placeholder="piece / set / box" />
            <Input label="Cost price" type="number" min="0" step="0.01" value={itemForm.cost_price} onChange={(e) => setItemForm((p) => ({ ...p, cost_price: e.target.value }))} placeholder="0" />
            <Input label="Sale price" type="number" min="0" step="0.01" value={itemForm.sale_price} onChange={(e) => setItemForm((p) => ({ ...p, sale_price: e.target.value }))} placeholder="0" />
            <Input label={editItemId ? "Stock quantity" : "Opening stock"} type="number" min="0" step="1" value={itemForm.stock_qty} onChange={(e) => setItemForm((p) => ({ ...p, stock_qty: e.target.value }))} placeholder="0" />
            <Input label="Low stock alert at" type="number" min="0" step="1" value={itemForm.low_stock_threshold} onChange={(e) => setItemForm((p) => ({ ...p, low_stock_threshold: e.target.value }))} placeholder="0" />
          </div>
          <Input label="Notes (optional)" value={itemForm.notes} onChange={(e) => setItemForm((p) => ({ ...p, notes: e.target.value }))} placeholder="Size, colour, supplier..." />
          <div className="flex items-center justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setItemModal(false)}>Cancel</Button>
            <Button type="submit" disabled={saveItem.isPending}>
              {saveItem.isPending ? "Saving..." : editItemId ? "Save Changes" : "Add Item"}
            </Button>
          </div>
        </form>
      </Modal>

      {/* ---------------- Restock modal ---------------- */}
      <Modal
        open={!!restockItem}
        onClose={() => setRestockItem(null)}
        title={`Restock — ${restockItem?.name ?? ""}`}
      >
        {restockItem && (
          <form onSubmit={submitRestock} className="space-y-4">
            <div className="rounded-lg bg-amber-50 border border-amber-100 p-3 text-sm text-amber-800">
              In stock now: <span className="font-semibold">{fmtQty(restockItem.stock_qty)} {restockItem.unit}</span>
              {" · "}Cost {formatCurrency(restockItem.cost_price)} · Sale {formatCurrency(restockItem.sale_price)}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Input
                label={`Quantity to add (${restockItem.unit})`}
                type="number"
                min="0"
                step="1"
                value={restockForm.quantity}
                onChange={(e) => setRestockForm((p) => ({ ...p, quantity: e.target.value }))}
                placeholder="e.g. 50"
                required
              />
              <Input
                label="Unit cost"
                type="number"
                min="0"
                step="0.01"
                value={restockForm.unit_cost}
                onChange={(e) => setRestockForm((p) => ({ ...p, unit_cost: e.target.value }))}
                placeholder={String(restockItem.cost_price)}
              />
              <Select
                label="Paid via"
                value={restockForm.payment_method}
                onChange={(e) => setRestockForm((p) => ({ ...p, payment_method: e.target.value }))}
                options={PAYMENT_METHOD_OPTIONS}
              />
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Purchase date</label>
                <input
                  type="date"
                  value={restockForm.expense_date}
                  onChange={(e) => setRestockForm((p) => ({ ...p, expense_date: e.target.value }))}
                  className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                />
              </div>
            </div>

            <Input
              label="Notes (optional)"
              value={restockForm.notes}
              onChange={(e) => setRestockForm((p) => ({ ...p, notes: e.target.value }))}
              placeholder="Supplier, bill number..."
            />

            <p className="text-xs text-gray-400">
              Stock increases immediately, and the purchase amount is recorded as an expense
              (&quot;Store Purchases&quot;) in Income &amp; Expenses automatically.
            </p>

            <div className="flex items-center justify-end gap-2 pt-1">
              <Button type="button" variant="secondary" onClick={() => setRestockItem(null)}>Cancel</Button>
              <Button type="submit" disabled={restockItemMutation.isPending}>
                {restockItemMutation.isPending ? "Restocking..." : "Restock & Record Expense"}
              </Button>
            </div>
          </form>
        )}
      </Modal>

      {/* ---------------- Record sale modal ---------------- */}
      <Modal open={saleModal} onClose={() => setSaleModal(false)} title="Record Sale" size="lg">
        <form onSubmit={submitSale} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Sale date</label>
              <input
                type="date"
                value={saleForm.sale_date}
                onChange={(e) => setSaleForm((p) => ({ ...p, sale_date: e.target.value }))}
                className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
              />
            </div>
            <Select
              label="Payment type"
              value={saleForm.payment_type}
              onChange={(e) => setSaleForm((p) => ({ ...p, payment_type: e.target.value, student_id: "" }))}
              options={[{ value: "cash", label: "Cash — paid now" }, { value: "credit", label: "Credit — add to student fee khata" }]}
            />
            {saleForm.payment_type === "cash" && (
              <Select
                label="Paid via"
                value={saleForm.payment_method}
                onChange={(e) => setSaleForm((p) => ({ ...p, payment_method: e.target.value }))}
                options={PAYMENT_METHOD_OPTIONS}
              />
            )}
          </div>

          {saleForm.payment_type === "cash" && (
            <p className="text-xs text-gray-400 -mt-1">
              Cash sales are recorded in Income &amp; Expenses automatically under the chosen payment account.
            </p>
          )}

          {saleForm.payment_type === "credit" && (
            <div className="rounded-lg bg-blue-50 border border-blue-100 p-3 space-y-3">
              <p className="text-xs text-blue-700">
                The sale amount is added to the selected student&apos;s fee khata as a pending invoice and is collected with their next fee challan.
              </p>
              <SearchableSelect
                label="Student"
                value={saleForm.student_id}
                onChange={(v) => setSaleForm((p) => ({ ...p, student_id: v }))}
                placeholder={students.isLoading ? "Loading students..." : "Search by name or student ID..."}
                emptyText="No student matches that search"
                options={(students.data ?? []).map((st) => ({
                  value: st.id,
                  label: `${st.first_name} ${st.last_name}${st.student_id ? ` (${st.student_id})` : ""}`,
                }))}
              />
            </div>
          )}

          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <h3 className="text-sm font-semibold text-gray-700">Items</h3>
              <Button type="button" variant="secondary" size="sm" onClick={addLine}>
                <Plus className="w-4 h-4 mr-1" /> Add item
              </Button>
            </div>

            {lines.map((line) => {
              const item = line.item_id ? itemById.get(Number(line.item_id)) : undefined
              const qty = Number(line.qty) || 0
              const overStock = !!item && qty > item.stock_qty
              return (
                <div key={line.key} className="rounded-lg border border-gray-200 p-3 space-y-2">
                  <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-end">
                    <div className="sm:col-span-6">
                      <Select
                        value={line.item_id}
                        onChange={(e) => onLineItemChange(line.key, e.target.value)}
                        placeholder="Choose item"
                        options={activeItems.map((i) => ({
                          value: i.id,
                          label: `${i.name} — ${formatCurrency(i.sale_price)} (${fmtQty(i.stock_qty)} in stock)`,
                        }))}
                      />
                    </div>
                    <div className="sm:col-span-2">
                      <Input
                        type="number"
                        min="0"
                        step="1"
                        value={line.qty}
                        onChange={(e) => updateLine(line.key, { qty: e.target.value })}
                        placeholder="Qty"
                        aria-label="Quantity"
                      />
                    </div>
                    <div className="sm:col-span-3">
                      <Input
                        type="number"
                        min="0"
                        step="0.01"
                        value={line.price}
                        onChange={(e) => updateLine(line.key, { price: e.target.value })}
                        placeholder={item ? `Price (${formatCurrency(item.sale_price)})` : "Price"}
                        aria-label="Unit price"
                      />
                    </div>
                    <div className="sm:col-span-1 flex sm:justify-end">
                      <Button type="button" variant="ghost" size="sm" onClick={() => removeLine(line.key)} aria-label="Remove line" className="w-full sm:w-auto">
                        <X className="w-4 h-4 text-red-500" />
                      </Button>
                    </div>
                  </div>
                  {overStock && (
                    <p className="text-xs text-amber-600">Only {fmtQty(item!.stock_qty)} {item!.unit} in stock (stock will be reduced after sale).</p>
                  )}
                </div>
              )
            })}
          </div>

          <div className="flex items-center justify-between gap-3 rounded-lg bg-gray-50 px-4 py-3 flex-wrap">
            <span className="text-sm font-medium text-gray-600">Total</span>
            <span className="text-lg font-bold text-gray-900">{formatCurrency(saleTotal)}</span>
          </div>

          <Input label="Notes (optional)" value={saleForm.notes} onChange={(e) => setSaleForm((p) => ({ ...p, notes: e.target.value }))} placeholder="Parent name, uniform size..." />

          <div className="flex items-center justify-end gap-2 pt-1">
            <Button type="button" variant="secondary" onClick={() => setSaleModal(false)}>Cancel</Button>
            <Button type="submit" disabled={createSale.isPending}>
              {createSale.isPending ? "Recording..." : saleForm.payment_type === "credit" ? "Record Credit Sale" : "Record Cash Sale"}
            </Button>
          </div>
        </form>
      </Modal>

      {/* ---------------- Sale detail modal ---------------- */}
      <Modal open={!!detailSale} onClose={() => setDetailSale(null)} title={`Sale ${detailSale?.sale_number ?? ""}`}>
        {detailSale && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-sm">
              <div>
                <p className="text-xs text-gray-500">Date</p>
                <p className="font-medium">{formatDate(detailSale.sale_date)}</p>
              </div>
              <div>
                <p className="text-xs text-gray-500">Payment</p>
                <Badge variant={detailSale.payment_type === "cash" ? "success" : "info"}>
                  {detailSale.payment_type === "cash" ? "Cash" : "Credit"}
                </Badge>
                {detailSale.payment_type === "cash" && detailSale.payment_method && detailSale.payment_method !== "cash" && (
                  <p className="text-xs text-gray-500 mt-0.5">via {methodLabel(detailSale.payment_method)}</p>
                )}
              </div>
              <div>
                <p className="text-xs text-gray-500">Total</p>
                <p className="font-medium">{formatCurrency(detailSale.total_amount)}</p>
              </div>
              {detailSale.student_name && (
                <div className="col-span-2 sm:col-span-3">
                  <p className="text-xs text-gray-500">Student</p>
                  <p className="font-medium">{detailSale.student_name}</p>
                </div>
              )}
            </div>

            <div className="overflow-x-auto">
              <table className="w-full min-w-[420px] text-sm">
                <thead>
                  <tr className="text-left text-xs font-medium text-gray-500 uppercase border-b">
                    <th className="py-2 pr-3">Item</th>
                    <th className="py-2 pr-3 text-right">Qty</th>
                    <th className="py-2 pr-3 text-right">Price</th>
                    <th className="py-2 text-right">Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {detailSale.items.map((line, idx) => (
                    <tr key={idx}>
                      <td className="py-2 pr-3">{line.item_name}</td>
                      <td className="py-2 pr-3 text-right">{fmtQty(line.quantity)} {line.unit}</td>
                      <td className="py-2 pr-3 text-right">{formatCurrency(line.unit_price)}</td>
                      <td className="py-2 text-right font-medium">{formatCurrency(line.line_total)}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="border-t">
                    <td colSpan={3} className="py-2 pr-3 text-right font-semibold">Total</td>
                    <td className="py-2 text-right font-bold">{formatCurrency(detailSale.total_amount)}</td>
                  </tr>
                </tfoot>
              </table>
            </div>

            {detailSale.payment_type === "credit" && detailSale.invoice_id && (
              <div className="rounded-lg bg-amber-50 border border-amber-100 p-3 text-sm space-y-1">
                <p className="font-medium text-amber-800">Posted to fee khata</p>
                <p className="text-amber-700">
                  Invoice <span className="font-mono">{detailSale.invoice_number}</span> ·{" "}
                  <Badge variant={invoiceVariant(detailSale.invoice_status)}>{detailSale.invoice_status}</Badge> ·
                  Balance: <span className="font-semibold">{formatCurrency(detailSale.invoice_balance ?? 0)}</span>
                </p>
                <p className="text-xs text-amber-600">Collected automatically with the student&apos;s next fee challan.</p>
              </div>
            )}

            {detailSale.notes && <p className="text-sm text-gray-500">Notes: {detailSale.notes}</p>}
          </div>
        )}
      </Modal>
    </div>
  )
}

export default function InventoryPage() {
  return (
    <PermissionGate codename="view_inventory">
      <InventoryPageInner />
    </PermissionGate>
  )
}
