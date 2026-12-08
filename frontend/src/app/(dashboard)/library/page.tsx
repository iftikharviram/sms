"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { libraryApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage } from "@/lib/utils"
import type { Book, BookCategory } from "@/lib/types"
import { BookOpen, Layers, Pencil, Plus, Search, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const EMPTY_BOOK = {
  title: "",
  author: "",
  isbn: "",
  publisher: "",
  edition: "",
  publication_year: "",
  category_id: "",
  copies_total: "1",
  shelf_location: "",
  description: "",
}

function LibraryPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  // Catalog filters.
  const [q, setQ] = useState("")
  const [categoryFilter, setCategoryFilter] = useState("")
  const [freeOnly, setFreeOnly] = useState(false)

  // Book modal.
  const [showBook, setShowBook] = useState(false)
  const [editBookId, setEditBookId] = useState<number | null>(null)
  const [bookForm, setBookForm] = useState(EMPTY_BOOK)

  // Category modal.
  const [showCat, setShowCat] = useState(false)
  const [editCatId, setEditCatId] = useState<number | null>(null)
  const [catForm, setCatForm] = useState({ name: "", description: "" })

  const { data: categories } = useQuery({
    queryKey: ["library-categories"],
    queryFn: () => libraryApi.categories.list().then((r) => r.data as BookCategory[]),
  })
  const { data: books, isLoading } = useQuery({
    queryKey: ["library-books", { q, categoryFilter, freeOnly }],
    queryFn: () =>
      libraryApi.books
        .list({
          q: q || undefined,
          category_id: categoryFilter ? Number(categoryFilter) : undefined,
          available: freeOnly || undefined,
        })
        .then((r) => r.data as Book[]),
  })

  const invalidate = () => {
    ["library-books", "library-categories", "library-dashboard"].forEach((k) =>
      queryClient.invalidateQueries({ queryKey: [k] })
    )
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Failed"))

  const createBook = useMutation({
    mutationFn: (d: unknown) => libraryApi.books.create(d),
    onSuccess: () => {
      invalidate()
      closeBookModal()
      toast.success("Book added to the catalog")
    },
    onError: err,
  })
  const updateBook = useMutation({
    mutationFn: ({ id, d }: { id: number; d: unknown }) => libraryApi.books.update(id, d),
    onSuccess: () => {
      invalidate()
      closeBookModal()
      toast.success("Book updated")
    },
    onError: err,
  })
  const deleteBook = useMutation({
    mutationFn: (id: number) => libraryApi.books.delete(id),
    onSuccess: () => {
      invalidate()
      toast.success("Book deleted")
    },
    onError: err,
  })
  const createCat = useMutation({
    mutationFn: (d: unknown) => libraryApi.categories.create(d),
    onSuccess: () => {
      invalidate()
      closeCatModal()
      toast.success("Category created")
    },
    onError: err,
  })
  const updateCat = useMutation({
    mutationFn: ({ id, d }: { id: number; d: unknown }) => libraryApi.categories.update(id, d),
    onSuccess: () => {
      invalidate()
      closeCatModal()
      toast.success("Category updated")
    },
    onError: err,
  })
  const deleteCat = useMutation({
    mutationFn: (id: number) => libraryApi.categories.delete(id),
    onSuccess: () => {
      invalidate()
      toast.success("Category deleted")
    },
    onError: err,
  })

  function closeBookModal() {
    setShowBook(false)
    setEditBookId(null)
    setBookForm(EMPTY_BOOK)
  }
  function closeCatModal() {
    setShowCat(false)
    setEditCatId(null)
    setCatForm({ name: "", description: "" })
  }

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <BookOpen className="w-6 h-6" /> Book Catalog
        </h1>
        <div className="flex gap-2 flex-wrap">
          {can("create_bookcategory") && (
            <Button
              variant="secondary"
              onClick={() => {
                closeCatModal()
                setShowCat(true)
              }}
            >
              <Layers className="w-4 h-4 mr-2" /> New Category
            </Button>
          )}
          {can("create_book") && (
            <Button
              onClick={() => {
                closeBookModal()
                setShowBook(true)
              }}
            >
              <Plus className="w-4 h-4 mr-2" /> Add Book
            </Button>
          )}
        </div>
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center gap-3 justify-between">
            <div className="flex items-center gap-2">
              <BookOpen className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">Books</h2>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
                <input
                  className="pl-9 pr-3 py-2 text-sm border border-gray-300 rounded-lg w-44 focus:outline-none focus:ring-2 focus:ring-blue-200"
                  placeholder="Title, author or ISBN"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                />
              </div>
              <select
                className="text-sm border border-gray-300 rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-blue-200"
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
              >
                <option value="">All categories</option>
                {categories?.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
              <label className="flex items-center gap-1.5 text-sm text-gray-600 cursor-pointer">
                <input type="checkbox" checked={freeOnly} onChange={(e) => setFreeOnly(e.target.checked)} />
                Free copies only
              </label>
            </div>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Title</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">ISBN</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Category</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Copies</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Shelf</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {books?.map((b) => (
                <tr key={b.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 text-sm font-medium">
                    {b.title}
                    {b.author ? <p className="text-xs text-gray-500">{b.author}</p> : null}
                  </td>
                  <td className="px-6 py-4 text-sm font-mono">{b.isbn || "-"}</td>
                  <td className="px-6 py-4 text-sm">{b.category_name || <span className="text-gray-400">Unfiled</span>}</td>
                  <td className="px-6 py-4 text-sm">
                    <Badge variant={b.copies_available > 0 ? "success" : "danger"}>
                      {b.copies_available}/{b.copies_total} free
                    </Badge>
                    {b.copies_out > 0 ? <p className="text-xs text-gray-500 mt-1">{b.copies_out} on loan</p> : null}
                  </td>
                  <td className="px-6 py-4 text-sm font-mono">{b.shelf_location || "-"}</td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex justify-end gap-2">
                      {can("update_book") && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setEditBookId(b.id)
                            setBookForm({
                              title: b.title,
                              author: b.author || "",
                              isbn: b.isbn || "",
                              publisher: b.publisher || "",
                              edition: b.edition || "",
                              publication_year: b.publication_year != null ? String(b.publication_year) : "",
                              category_id: b.category_id ? String(b.category_id) : "",
                              copies_total: String(b.copies_total),
                              shelf_location: b.shelf_location || "",
                              description: b.description || "",
                            })
                            setShowBook(true)
                          }}
                        >
                          <Pencil className="w-4 h-4" />
                        </Button>
                      )}
                      {can("delete_book") && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            if (confirm(`Delete "${b.title}" from the catalog?`)) deleteBook.mutate(b.id)
                          }}
                        >
                          <Trash2 className="w-4 h-4 text-red-500" />
                        </Button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {books?.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-6 py-10 text-center text-gray-400">
                    No books match yet. Add the first title to the catalog.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Layers className="w-5 h-5 text-purple-600" />
            <h2 className="font-semibold">Categories</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Name</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Books</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Description</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {categories?.map((c) => (
                <tr key={c.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 text-sm font-medium">{c.name}</td>
                  <td className="px-6 py-4 text-sm">{c.books_count}</td>
                  <td className="px-6 py-4 text-sm text-gray-500">{c.description || "-"}</td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex justify-end gap-2">
                      {can("update_bookcategory") && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setEditCatId(c.id)
                            setCatForm({ name: c.name, description: c.description || "" })
                            setShowCat(true)
                          }}
                        >
                          <Pencil className="w-4 h-4" />
                        </Button>
                      )}
                      {can("delete_bookcategory") && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            if (confirm(`Delete the category "${c.name}"?`)) deleteCat.mutate(c.id)
                          }}
                        >
                          <Trash2 className="w-4 h-4 text-red-500" />
                        </Button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {categories?.length === 0 && (
                <tr>
                  <td colSpan={4} className="px-6 py-8 text-center text-gray-400">
                    No categories yet - create one to file the catalog under.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Modal open={showBook} onClose={closeBookModal} title={editBookId ? "Edit Book" : "Add Book"} size="lg">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const payload = {
              title: bookForm.title,
              author: bookForm.author || null,
              isbn: bookForm.isbn || null,
              publisher: bookForm.publisher || null,
              edition: bookForm.edition || null,
              publication_year: bookForm.publication_year ? Number(bookForm.publication_year) : null,
              category_id: bookForm.category_id ? Number(bookForm.category_id) : null,
              copies_total: Number(bookForm.copies_total) || 1,
              shelf_location: bookForm.shelf_location || null,
              description: bookForm.description || null,
            }
            if (editBookId) updateBook.mutate({ id: editBookId, d: payload })
            else createBook.mutate(payload)
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="Title"
              placeholder="e.g. The Silent Patient"
              value={bookForm.title}
              onChange={(e) => setBookForm((p) => ({ ...p, title: e.target.value }))}
              required
            />
            <Input
              label="Author"
              value={bookForm.author}
              onChange={(e) => setBookForm((p) => ({ ...p, author: e.target.value }))}
            />
            <Input
              label="ISBN"
              value={bookForm.isbn}
              onChange={(e) => setBookForm((p) => ({ ...p, isbn: e.target.value }))}
            />
            <Input
              label="Publisher"
              value={bookForm.publisher}
              onChange={(e) => setBookForm((p) => ({ ...p, publisher: e.target.value }))}
            />
            <Input
              label="Edition"
              value={bookForm.edition}
              onChange={(e) => setBookForm((p) => ({ ...p, edition: e.target.value }))}
            />
            <Input
              label="Publication Year"
              type="number"
              value={bookForm.publication_year}
              onChange={(e) => setBookForm((p) => ({ ...p, publication_year: e.target.value }))}
            />
            <Input
              label="Copies on the Shelf"
              type="number"
              min={1}
              value={bookForm.copies_total}
              onChange={(e) => setBookForm((p) => ({ ...p, copies_total: e.target.value }))}
              required
            />
            <Input
              label="Shelf Location"
              placeholder="e.g. A-4"
              value={bookForm.shelf_location}
              onChange={(e) => setBookForm((p) => ({ ...p, shelf_location: e.target.value }))}
            />
          </div>
          <Select
            label="Category"
            options={[{ value: "", label: "Unfiled" }, ...(categories?.map((c) => ({ value: c.id, label: c.name })) || [])]}
            value={bookForm.category_id}
            onChange={(e) => setBookForm((p) => ({ ...p, category_id: e.target.value }))}
          />
          <Input
            label="Description"
            value={bookForm.description}
            onChange={(e) => setBookForm((p) => ({ ...p, description: e.target.value }))}
          />
          <div className="rounded-lg bg-blue-50 border border-blue-200 px-4 py-3 text-sm text-blue-800">
            Every new copy starts on the shelf. Issuing takes one off, returning puts it back - the count can never drop
            below the copies already on loan.
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={closeBookModal}>
              Cancel
            </Button>
            <Button type="submit" loading={createBook.isPending || updateBook.isPending}>
              {editBookId ? "Update" : "Create"}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={showCat}
        onClose={closeCatModal}
        title={editCatId ? "Edit Category" : "New Category"}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const payload = { name: catForm.name, description: catForm.description || null }
            if (editCatId) updateCat.mutate({ id: editCatId, d: payload })
            else createCat.mutate(payload)
          }}
          className="space-y-4"
        >
          <Input
            label="Name"
            placeholder="e.g. Fiction"
            value={catForm.name}
            onChange={(e) => setCatForm((p) => ({ ...p, name: e.target.value }))}
            required
          />
          <Input
            label="Description"
            value={catForm.description}
            onChange={(e) => setCatForm((p) => ({ ...p, description: e.target.value }))}
          />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={closeCatModal}>
              Cancel
            </Button>
            <Button type="submit" loading={createCat.isPending || updateCat.isPending}>
              {editCatId ? "Update" : "Create"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function LibraryPage() {
  return (
    <PermissionGate codename="view_book">
      <LibraryPageInner />
    </PermissionGate>
  )
}
