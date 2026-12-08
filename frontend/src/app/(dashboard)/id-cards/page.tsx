"use client"

import { useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { registrarApi, classesApi, sectionsApi, studentsApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Select from "@/components/ui/select"
import Button from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { formatDate } from "@/lib/utils"
import type { SchoolClass, Section } from "@/lib/types"
import { IdCard, Printer, Search, User } from "lucide-react"

interface IdCardRow {
  id: number
  student_id: string
  admission_number: string | null
  name: string
  photo: string | null
  date_of_birth: string | null
  gender: string | null
  blood_group: string | null
  roll_number: number | null
  class_name: string | null
  section_name: string | null
  valid_till: string | null
}

interface IdCardsResponse {
  school: { name: string; code: string; address: string | null; phone: string | null; logo_url: string | null }
  session: string | null
  cards: IdCardRow[]
}

/**
 * Student ID cards: filter to a class / section (or search a name) and print
 * the whole batch. The card carries both identifiers the registrar keeps
 * straight - the human-readable admission number and the internal student
 * code - plus blood group and the session it is valid for.
 *
 * Printing is browser-side (the print stylesheet hides the filters), so the
 * same screen works on a phone at the front desk.
 */
function IdCardsPageInner() {
  const [classFilter, setClassFilter] = useState("")
  const [sectionFilter, setSectionFilter] = useState("")
  const [search, setSearch] = useState("")

  const { data, isLoading } = useQuery({
    queryKey: ["registrar-id-cards", classFilter, sectionFilter, search],
    queryFn: () =>
      registrarApi
        .idCards({
          class_id: classFilter ? Number(classFilter) : undefined,
          section_id: sectionFilter ? Number(sectionFilter) : undefined,
          q: search.trim() || undefined,
        })
        .then((r) => r.data as IdCardsResponse),
  })

  const { data: classes } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list().then((r) => r.data as SchoolClass[]),
  })

  const { data: sections } = useQuery({
    queryKey: ["sections", classFilter],
    queryFn: () => sectionsApi.list(classFilter ? Number(classFilter) : undefined).then((r) => r.data as Section[]),
  })

  const cards = useMemo(() => data?.cards ?? [], [data])
  const photoUrl = (photo: string | null) => studentsApi.photoUrl(photo)

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6 print:space-y-0">
      <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
        <div>
          <h1 className="text-2xl font-bold">Student ID Cards</h1>
          <p className="text-sm text-gray-500 mt-1">
            {cards.length} card{cards.length === 1 ? "" : "s"}
            {data?.session ? ` · valid for ${data.session}` : ""}
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => window.print()} disabled={!cards.length}>
            <Printer className="w-4 h-4 mr-2" /> Print cards
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-end gap-3 print:hidden">
        <Select
          label="Class"
          options={[{ value: "", label: "All classes" }, ...(classes ?? []).map((c) => ({ value: c.id, label: c.name }))]}
          value={classFilter}
          onChange={(e) => {
            setClassFilter(e.target.value)
            setSectionFilter("")
          }}
          className="w-44"
        />
        <Select
          label="Section"
          options={[
            { value: "", label: "All sections" },
            ...(sections ?? []).map((s) => ({ value: s.id, label: s.name })),
          ]}
          value={sectionFilter}
          onChange={(e) => setSectionFilter(e.target.value)}
          className="w-40"
        />
        <div className="relative flex-1 min-w-[200px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search name or admission no..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search students"
          />
        </div>
      </div>

      {/* ---------------------------------------------------- the cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4 print:grid print:grid-cols-2 print:gap-3">
        {cards.map((card) => (
          <div
            key={card.id}
            className="rounded-xl border border-gray-200 bg-white overflow-hidden shadow-sm print:border print:break-inside-avoid print:shadow-none"
          >
            <div className="flex items-center justify-between gap-2 bg-blue-700 px-3 py-2 text-white print:bg-blue-700">
              <span className="text-xs font-semibold truncate">{data?.school.name}</span>
              <span className="text-[10px] opacity-80 shrink-0">{data?.school.code}</span>
            </div>

            <div className="p-3 flex gap-3">
              <div className="w-16 h-20 rounded-lg bg-gray-100 overflow-hidden shrink-0 flex items-center justify-center">
                {photoUrl(card.photo) ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={photoUrl(card.photo)!} alt={card.name} className="w-full h-full object-cover" />
                ) : (
                  <User className="w-7 h-7 text-gray-300" />
                )}
              </div>
              <div className="min-w-0 text-sm">
                <p className="font-semibold leading-tight truncate">{card.name}</p>
                <p className="text-xs text-gray-500 mt-0.5">
                  {card.class_name ?? "No class"}
                  {card.section_name ? ` - ${card.section_name}` : ""}
                  {card.roll_number != null ? ` · Roll ${card.roll_number}` : ""}
                </p>
                <dl className="mt-2 space-y-0.5 text-xs">
                  <div className="flex justify-between gap-2">
                    <dt className="text-gray-400">Admission No</dt>
                    <dd className="font-mono truncate">{card.admission_number ?? "-"}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-gray-400">Student ID</dt>
                    <dd className="font-mono truncate">{card.student_id}</dd>
                  </div>
                  {card.blood_group && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-gray-400">Blood</dt>
                      <dd className="font-medium text-red-600">{card.blood_group}</dd>
                    </div>
                  )}
                  {card.date_of_birth && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-gray-400">Born</dt>
                      <dd>{formatDate(card.date_of_birth)}</dd>
                    </div>
                  )}
                </dl>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 border-t border-gray-100 px-3 py-1.5 text-[10px] text-gray-500">
              <span className="flex items-center gap-1">
                <IdCard className="w-3 h-3" />
                {data?.session ?? "Session?"}
              </span>
              {card.valid_till && <span>valid till {formatDate(card.valid_till)}</span>}
            </div>
          </div>
        ))}
      </div>

      {!cards.length && (
        <Card className="print:hidden">
          <CardContent className="py-12 text-center text-sm text-gray-400">
            No student matches these filters
          </CardContent>
        </Card>
      )}

      <Card className="print:hidden">
        <CardHeader>
          <h2 className="font-semibold">About these cards</h2>
        </CardHeader>
        <CardContent className="text-sm text-gray-500 space-y-1">
          <p>
            {data?.school.name}
            {data?.school.address ? ` · ${data.school.address}` : ""}
            {data?.school.phone ? ` · ${data.school.phone}` : ""}
          </p>
          <p>
            Every card shows both identifiers: the admission number (minted once, unique per school) and the internal
            student code used across the system.
          </p>
        </CardContent>
      </Card>
    </div>
  )
}

export default function IdCardsPage() {
  return (
    <PermissionGate codename="view_student">
      <IdCardsPageInner />
    </PermissionGate>
  )
}
