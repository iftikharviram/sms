"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { periodsApi, roomsApi, schoolDaysApi } from "@/lib/api"
import type { Period, Room, SchoolDay } from "@/lib/types"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Pencil, Plus, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { apiErrorMessage, cn } from "@/lib/utils"

const timeLabel = (t?: string | null) => (t ? t.slice(0, 5) : "")

type DayForm = { day_name: string; order: string; is_working: boolean }
type PeriodForm = { name: string; start_time: string; end_time: string; order: string; is_break: boolean }
type RoomForm = { room_name: string; code: string; capacity: string; room_type: string; is_active: boolean }

const EMPTY_DAY: DayForm = { day_name: "", order: "1", is_working: true }
const EMPTY_PERIOD: PeriodForm = { name: "", start_time: "08:00", end_time: "08:45", order: "1", is_break: false }
const EMPTY_ROOM: RoomForm = { room_name: "", code: "", capacity: "", room_type: "class", is_active: true }

const ROOM_TYPES = [
  { value: "class", label: "Classroom" },
  { value: "lab", label: "Lab (any)" },
  { value: "computer_lab", label: "Computer Lab" },
  { value: "physics_lab", label: "Physics Lab" },
  { value: "chemistry_lab", label: "Chemistry Lab" },
  { value: "bio_lab", label: "Biology Lab" },
  { value: "library", label: "Library" },
  { value: "hall", label: "Hall" },
  { value: "other", label: "Other" },
]

export function SetupTab() {
  const queryClient = useQueryClient()

  const [dayModal, setDayModal] = useState(false)
  const [editDay, setEditDay] = useState<SchoolDay | null>(null)
  const [dayForm, setDayForm] = useState<DayForm>(EMPTY_DAY)

  const [periodModal, setPeriodModal] = useState(false)
  const [editPeriod, setEditPeriod] = useState<Period | null>(null)
  const [periodForm, setPeriodForm] = useState<PeriodForm>(EMPTY_PERIOD)

  const [roomModal, setRoomModal] = useState(false)
  const [editRoom, setEditRoom] = useState<Room | null>(null)
  const [roomForm, setRoomForm] = useState<RoomForm>(EMPTY_ROOM)

  const daysQ = useQuery({
    queryKey: ["school-days"],
    queryFn: () => schoolDaysApi.list().then(r => r.data as SchoolDay[]),
  })
  const periodsQ = useQuery({
    queryKey: ["periods"],
    queryFn: () => periodsApi.list().then(r => r.data as Period[]),
  })
  const roomsQ = useQuery({
    queryKey: ["rooms"],
    queryFn: () => roomsApi.list({ limit: 200 }).then(r => r.data as Room[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["school-days"] })
    queryClient.invalidateQueries({ queryKey: ["periods"] })
    queryClient.invalidateQueries({ queryKey: ["rooms"] })
  }

  const saveDay = useMutation({
    mutationFn: (data: { id?: number; body: unknown }) =>
      data.id ? schoolDaysApi.update(data.id, data.body) : schoolDaysApi.create(data.body),
    onSuccess: () => { invalidate(); setDayModal(false); setEditDay(null); setDayForm(EMPTY_DAY); toast.success("Day saved") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })
  const deleteDay = useMutation({
    mutationFn: (id: number) => schoolDaysApi.delete(id),
    onSuccess: () => { invalidate(); toast.success("Day deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const savePeriod = useMutation({
    mutationFn: (data: { id?: number; body: unknown }) =>
      data.id ? periodsApi.update(data.id, data.body) : periodsApi.create(data.body),
    onSuccess: () => { invalidate(); setPeriodModal(false); setEditPeriod(null); setPeriodForm(EMPTY_PERIOD); toast.success("Period saved") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })
  const deletePeriod = useMutation({
    mutationFn: (id: number) => periodsApi.delete(id),
    onSuccess: () => { invalidate(); toast.success("Period deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const saveRoom = useMutation({
    mutationFn: (data: { id?: number; body: unknown }) =>
      data.id ? roomsApi.update(data.id, data.body) : roomsApi.create(data.body),
    onSuccess: () => { invalidate(); setRoomModal(false); setEditRoom(null); setRoomForm(EMPTY_ROOM); toast.success("Room saved") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })
  const deleteRoom = useMutation({
    mutationFn: (id: number) => roomsApi.delete(id),
    onSuccess: () => { invalidate(); toast.success("Room deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const days = [...(daysQ.data || [])].sort((a, b) => a.order - b.order)
  const periods = [...(periodsQ.data || [])].sort((a, b) => a.order - b.order)
  const rooms = roomsQ.data || []

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
      <Card>
        <CardContent className="p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-semibold">School Days</h2>
            <Button size="sm" onClick={() => { setEditDay(null); setDayForm(EMPTY_DAY); setDayModal(true) }}>
              <Plus className="w-4 h-4 mr-1" /> Add
            </Button>
          </div>
          <div className="space-y-2">
            {days.length === 0 && <p className="text-sm text-gray-500 py-4 text-center">No days configured.</p>}
            {days.map(d => (
              <div key={d.id} className="flex items-center justify-between p-2.5 bg-gray-50 rounded-lg border">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-medium truncate">{d.day_name}</span>
                    <Badge variant={d.is_working ? "success" : "neutral"}>{d.is_working ? "Working" : "Off"}</Badge>
                  </div>
                  <div className="text-xs text-gray-500">Order {d.order}</div>
                </div>
                <div className="flex gap-1 shrink-0">
                  <Button variant="ghost" size="sm" onClick={() => {
                    setEditDay(d)
                    setDayForm({ day_name: d.day_name, order: String(d.order), is_working: d.is_working })
                    setDayModal(true)
                  }}><Pencil className="w-3.5 h-3.5" /></Button>
                  <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete day?")) deleteDay.mutate(d.id) }}>
                    <Trash2 className="w-3.5 h-3.5 text-red-500" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-semibold">Periods</h2>
            <Button size="sm" onClick={() => { setEditPeriod(null); setPeriodForm(EMPTY_PERIOD); setPeriodModal(true) }}>
              <Plus className="w-4 h-4 mr-1" /> Add
            </Button>
          </div>
          <div className="space-y-2">
            {periods.length === 0 && <p className="text-sm text-gray-500 py-4 text-center">No periods configured.</p>}
            {periods.map(p => (
              <div key={p.id} className="flex items-center justify-between p-2.5 bg-gray-50 rounded-lg border">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-medium truncate">{p.name}</span>
                    <Badge variant={p.is_break ? "warning" : "info"}>{p.is_break ? "Break" : `#${p.order}`}</Badge>
                  </div>
                  <div className="text-xs text-gray-500">{timeLabel(p.start_time)} – {timeLabel(p.end_time)}</div>
                </div>
                <div className="flex gap-1 shrink-0">
                  <Button variant="ghost" size="sm" onClick={() => {
                    setEditPeriod(p)
                    setPeriodForm({
                      name: p.name,
                      start_time: timeLabel(p.start_time),
                      end_time: timeLabel(p.end_time),
                      order: String(p.order),
                      is_break: p.is_break,
                    })
                    setPeriodModal(true)
                  }}><Pencil className="w-3.5 h-3.5" /></Button>
                  <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete period?")) deletePeriod.mutate(p.id) }}>
                    <Trash2 className="w-3.5 h-3.5 text-red-500" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-semibold">Rooms</h2>
            <Button size="sm" onClick={() => { setEditRoom(null); setRoomForm(EMPTY_ROOM); setRoomModal(true) }}>
              <Plus className="w-4 h-4 mr-1" /> Add
            </Button>
          </div>
          <div className="space-y-2 max-h-[520px] overflow-y-auto">
            {rooms.length === 0 && <p className="text-sm text-gray-500 py-4 text-center">No rooms configured.</p>}
            {rooms.map(r => (
              <div key={r.id} className="flex items-center justify-between p-2.5 bg-gray-50 rounded-lg border">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-medium truncate">{r.room_name}</span>
                    <Badge variant={r.is_active ? "success" : "neutral"}>{r.room_type}</Badge>
                  </div>
                  <div className="text-xs text-gray-500">
                    {r.code ? `${r.code} · ` : ""}{r.capacity != null ? `Cap ${r.capacity}` : "No capacity"}
                  </div>
                </div>
                <div className="flex gap-1 shrink-0">
                  <Button variant="ghost" size="sm" onClick={() => {
                    setEditRoom(r)
                    setRoomForm({
                      room_name: r.room_name,
                      code: r.code || "",
                      capacity: r.capacity != null ? String(r.capacity) : "",
                      room_type: r.room_type,
                      is_active: r.is_active,
                    })
                    setRoomModal(true)
                  }}><Pencil className="w-3.5 h-3.5" /></Button>
                  <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete room?")) deleteRoom.mutate(r.id) }}>
                    <Trash2 className="w-3.5 h-3.5 text-red-500" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <Modal open={dayModal} onClose={() => setDayModal(false)} title={editDay ? "Edit School Day" : "Add School Day"}>
        <form onSubmit={e => {
          e.preventDefault()
          saveDay.mutate({
            id: editDay?.id,
            body: { day_name: dayForm.day_name, order: Number(dayForm.order) || 1, is_working: dayForm.is_working },
          })
        }} className="space-y-4">
          <Input label="Day Name" value={dayForm.day_name} onChange={e => setDayForm(p => ({ ...p, day_name: e.target.value }))} required placeholder="e.g., Monday" />
          <Input label="Order" type="number" min={1} value={dayForm.order} onChange={e => setDayForm(p => ({ ...p, order: e.target.value }))} required />
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={dayForm.is_working} onChange={e => setDayForm(p => ({ ...p, is_working: e.target.checked }))} className="rounded" />
            Working day
          </label>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setDayModal(false)}>Cancel</Button>
            <Button type="submit" loading={saveDay.isPending}>Save</Button>
          </div>
        </form>
      </Modal>

      <Modal open={periodModal} onClose={() => setPeriodModal(false)} title={editPeriod ? "Edit Period" : "Add Period"}>
        <form onSubmit={e => {
          e.preventDefault()
          savePeriod.mutate({
            id: editPeriod?.id,
            body: {
              name: periodForm.name,
              start_time: periodForm.start_time,
              end_time: periodForm.end_time,
              order: Number(periodForm.order) || 1,
              is_break: periodForm.is_break,
            },
          })
        }} className="space-y-4">
          <Input label="Name" value={periodForm.name} onChange={e => setPeriodForm(p => ({ ...p, name: e.target.value }))} required placeholder="e.g., Period 1" />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input label="Start" type="time" value={periodForm.start_time} onChange={e => setPeriodForm(p => ({ ...p, start_time: e.target.value }))} required />
            <Input label="End" type="time" value={periodForm.end_time} onChange={e => setPeriodForm(p => ({ ...p, end_time: e.target.value }))} required />
          </div>
          <Input label="Order" type="number" min={1} value={periodForm.order} onChange={e => setPeriodForm(p => ({ ...p, order: e.target.value }))} required />
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={periodForm.is_break} onChange={e => setPeriodForm(p => ({ ...p, is_break: e.target.checked }))} className="rounded" />
            Break period
          </label>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setPeriodModal(false)}>Cancel</Button>
            <Button type="submit" loading={savePeriod.isPending}>Save</Button>
          </div>
        </form>
      </Modal>

      <Modal open={roomModal} onClose={() => setRoomModal(false)} title={editRoom ? "Edit Room" : "Add Room"}>
        <form onSubmit={e => {
          e.preventDefault()
          saveRoom.mutate({
            id: editRoom?.id,
            body: {
              room_name: roomForm.room_name,
              code: roomForm.code || null,
              capacity: roomForm.capacity ? Number(roomForm.capacity) : null,
              room_type: roomForm.room_type,
              is_active: roomForm.is_active,
            },
          })
        }} className="space-y-4">
          <Input label="Room Name" value={roomForm.room_name} onChange={e => setRoomForm(p => ({ ...p, room_name: e.target.value }))} required placeholder="e.g., Room 101" />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input label="Code" value={roomForm.code} onChange={e => setRoomForm(p => ({ ...p, code: e.target.value }))} placeholder="Optional" />
            <Input label="Capacity" type="number" min={0} value={roomForm.capacity} onChange={e => setRoomForm(p => ({ ...p, capacity: e.target.value }))} placeholder="Seats" />
          </div>
          <Select label="Room Type" value={roomForm.room_type} options={ROOM_TYPES} onChange={e => setRoomForm(p => ({ ...p, room_type: e.target.value }))} required />
          <label className={cn("flex items-center gap-2 text-sm", "cursor-pointer")}>
            <input type="checkbox" checked={roomForm.is_active} onChange={e => setRoomForm(p => ({ ...p, is_active: e.target.checked }))} className="rounded" />
            Active
          </label>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setRoomModal(false)}>Cancel</Button>
            <Button type="submit" loading={saveRoom.isPending}>Save</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
