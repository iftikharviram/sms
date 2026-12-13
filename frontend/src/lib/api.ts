import axios, { type AxiosResponse } from "axios"
import type { PromotionItem, SchoolAccountType } from "./types"

const api = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1",
  headers: { "Content-Type": "application/json" },
})

api.interceptors.request.use((config) => {
  if (typeof window !== "undefined") {
    const token = localStorage.getItem("access_token")
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
  }
  return config
})

let refreshing: Promise<string | null> | null = null
let redirecting = false

function clearSessionAndRedirect() {
  localStorage.removeItem("access_token")
  localStorage.removeItem("refresh_token")
  if (!redirecting && typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
    redirecting = true
    window.location.href = "/login"
  }
}

api.interceptors.response.use(
  (res) => res,
  async (err) => {
    if (err.response?.status === 401 && typeof window !== "undefined") {
      const original = err.config
      const canRetry = !(original as { _retry?: boolean })._retry
      if (canRetry) {
        ;(original as { _retry?: boolean })._retry = true
        const refreshToken = localStorage.getItem("refresh_token")
        if (!refreshToken) {
          clearSessionAndRedirect()
          return Promise.reject(err)
        }
        if (!refreshing) {
          refreshing = (async () => {
            try {
              const { data } = await axios.post(`${api.defaults.baseURL}/auth/refresh`, { refresh_token: refreshToken })
              localStorage.setItem("access_token", data.access_token)
              if (data.refresh_token) {
                localStorage.setItem("refresh_token", data.refresh_token)
              }
              return data.access_token as string
            } catch {
              clearSessionAndRedirect()
              return null
            }
          })().finally(() => { refreshing = null })
        }
        const token = await refreshing
        if (!token) return Promise.reject(err)
        original.headers.Authorization = `Bearer ${token}`
        return api(original)
      }
      clearSessionAndRedirect()
    }
    return Promise.reject(err)
  }
)

export default api

export const authApi = {
  login: (data: { username: string; password: string }) =>
    api.post("/auth/login", data),
  refresh: (refreshToken: string) =>
    api.post("/auth/refresh", { refresh_token: refreshToken }),
  me: () => api.get("/auth/me"),
  changePassword: (data: { old_password: string; new_password: string }) =>
    api.post("/auth/change-password", data),
  /** Activate one of MY already-assigned roles (dashboard/sidebar switch). */
  switchRole: (roleId: number) => api.post("/auth/switch-role", { role_id: roleId }),
}

/** Every portal role in the system (the Staff Accounts pick list). */
export const rolesApi = {
  list: () => api.get("/roles/"),
}

/**
 * Staff logins + multi-role assignment (one login, several portal roles).
 * The active role (`role_id`) still picks the dashboard; `roles` is the
 * full assigned set whose permissions union together.
 */
export const usersApi = {
  list: (params?: { skip?: number; limit?: number }) => api.get("/users/", { params }),
  get: (id: number) => api.get(`/users/${id}`),
  create: (data: unknown) => api.post("/users/", data),
  update: (id: number, data: unknown) => api.patch(`/users/${id}`, data),
  remove: (id: number) => api.delete(`/users/${id}`),
  /** Roles currently assigned to this login (with assigned_by audit data). */
  roles: (id: number) => api.get(`/users/${id}/roles`),
  /** Grant one more role (idempotent). */
  assignRole: (id: number, roleId: number) => api.post(`/users/${id}/roles`, { role_id: roleId }),
  /** Revoke one role; the login keeps every other role. */
  revokeRole: (id: number, roleId: number) => api.delete(`/users/${id}/roles/${roleId}`),
  /** Set the full role list (the edit-roles form). */
  replaceRoles: (id: number, roleIds: number[]) => api.put(`/users/${id}/roles`, { role_ids: roleIds }),
  /** Who changed which role, most recent first (audit trail panel). */
  roleAudit: (limit?: number) => api.get("/users/role-audit/", { params: { limit } }),
}

export const dashboardApi = {
  get: () => api.get("/dashboard/"),
  /** Teacher landing page: today's periods, pending attendance, homework to review. */
  teacher: () => api.get("/dashboard/teacher"),
  /** Interactive charts - one endpoint per card so they load independently. */
  attendanceTrend: (days = 30) =>
    api.get("/dashboard/charts/attendance-trend", { params: { days } }),
  feeCollection: (months = 12) =>
    api.get("/dashboard/charts/fee-collection", { params: { months } }),
  enrollment: () => api.get("/dashboard/charts/enrollment"),
}

export const studentsApi = {
  list: (params?: { skip?: number; limit?: number; class_id?: number; section_id?: number; q?: string }) =>
    api.get("/students/", { params }),
  get: (id: number) => api.get(`/students/${id}`),
  create: (data: unknown) => api.post("/students/", data),
  update: (id: number, data: unknown) => api.patch(`/students/${id}`, data),
  delete: (id: number) => api.delete(`/students/${id}`),
  myChildren: () => api.get("/students/my-children"),
  me: () => api.get("/students/me"),
  /** Attendance %, exam average, homework and flags per student this login may see. */
  performance: (params?: { class_id?: number; section_id?: number }) =>
    api.get("/students/performance", { params }),
  uploadPhoto: (id: number, file: File) => {
    const formData = new FormData()
    formData.append("file", file)
    return api.post(`/students/${id}/photo`, formData, {
      headers: { "Content-Type": "multipart/form-data" },
    })
  },
  photoUrl: (photo: string | null) => {
    if (!photo) return null
    const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
    return `${base.replace("/api/v1", "")}${photo}`
  },
}

export const teachersApi = {
  list: (params?: { skip?: number; limit?: number }) =>
    api.get("/teachers/", { params }),
  get: (id: number) => api.get(`/teachers/${id}`),
  /** The logged-in teacher's own employment record. */
  me: () => api.get("/teachers/me"),
  /** Classes/sections/subjects assigned to the logged-in teacher. */
  myClasses: () => api.get("/teachers/my-classes"),
  create: (data: unknown) => api.post("/teachers/", data),
  update: (id: number, data: unknown) => api.patch(`/teachers/${id}`, data),
  delete: (id: number) => api.delete(`/teachers/${id}`),
}

export const classesApi = {
  list: (params?: { skip?: number; limit?: number }) =>
    api.get("/classes/", { params }),
  get: (id: number) => api.get(`/classes/${id}`),
  create: (data: unknown) => api.post("/classes/", data),
  update: (id: number, data: unknown) => api.patch(`/classes/${id}`, data),
  delete: (id: number) => api.delete(`/classes/${id}`),
}

export const sectionsApi = {
  list: (classId?: number) =>
    api.get("/sections/", { params: { class_id: classId } }),
  create: (data: unknown) => api.post("/sections/", data),
  update: (id: number, data: unknown) => api.patch(`/sections/${id}`, data),
  delete: (id: number) => api.delete(`/sections/${id}`),
}

export const subjectsApi = {
  list: (params?: { skip?: number; limit?: number }) =>
    api.get("/subjects/", { params }),
  create: (data: unknown) => api.post("/subjects/", data),
  update: (id: number, data: unknown) => api.patch(`/subjects/${id}`, data),
  delete: (id: number) => api.delete(`/subjects/${id}`),
}

export const academicYearsApi = {
  list: (params?: { skip?: number; limit?: number }) =>
    api.get("/academic-years/", { params }),
  get: (id: number) => api.get(`/academic-years/${id}`),
  create: (data: unknown) => api.post("/academic-years/", data),
  update: (id: number, data: unknown) => api.patch(`/academic-years/${id}`, data),
  delete: (id: number) => api.delete(`/academic-years/${id}`),
}

export const schoolDaysApi = {
  list: () => api.get("/school-days/"),
  create: (data: unknown) => api.post("/school-days/", data),
  update: (id: number, data: unknown) => api.patch(`/school-days/${id}`, data),
  delete: (id: number) => api.delete(`/school-days/${id}`),
}

export const periodsApi = {
  list: () => api.get("/periods/"),
  create: (data: unknown) => api.post("/periods/", data),
  update: (id: number, data: unknown) => api.patch(`/periods/${id}`, data),
  delete: (id: number) => api.delete(`/periods/${id}`),
}

export const roomsApi = {
  list: (params?: { skip?: number; limit?: number }) =>
    api.get("/rooms/", { params }),
  create: (data: unknown) => api.post("/rooms/", data),
  update: (id: number, data: unknown) => api.patch(`/rooms/${id}`, data),
  delete: (id: number) => api.delete(`/rooms/${id}`),
}

export const teacherSubjectsApi = {
  list: (params?: {
    teacher_id?: number
    subject_id?: number
    class_id?: number
    section_id?: number
  }) => api.get("/teacher-subjects/", { params }),
  create: (data: unknown) => api.post("/teacher-subjects/", data),
  update: (id: number, data: unknown) => api.patch(`/teacher-subjects/${id}`, data),
  delete: (id: number) => api.delete(`/teacher-subjects/${id}`),
}

export const sectionSubjectsApi = {
  list: (params?: { section_id?: number; subject_id?: number }) =>
    api.get("/section-subjects/", { params }),
  create: (data: unknown) => api.post("/section-subjects/", data),
  update: (id: number, data: unknown) => api.patch(`/section-subjects/${id}`, data),
  delete: (id: number) => api.delete(`/section-subjects/${id}`),
}

export const timetableApi = {
  list: (params?: {
    academic_year_id?: number
    class_id?: number
    section_id?: number
    teacher_id?: number
    room_id?: number
    day_id?: number
    version_id?: number
  }) => api.get("/timetable/", { params }),
  byClass: (classId: number, params?: { section_id?: number; academic_year_id?: number; version_id?: number }) =>
    api.get(`/timetable/class/${classId}`, { params }),
  byTeacher: (teacherId: number, params?: { academic_year_id?: number; version_id?: number }) =>
    api.get(`/timetable/teacher/${teacherId}`, { params }),
  byRoom: (roomId: number, params?: { academic_year_id?: number; version_id?: number }) =>
    api.get(`/timetable/room/${roomId}`, { params }),
  byStudent: (studentId: number, params?: { academic_year_id?: number; version_id?: number }) =>
    api.get(`/timetable/student/${studentId}`, { params }),
  create: (data: unknown) => api.post("/timetable/", data),
  update: (id: number, data: unknown) => api.patch(`/timetable/${id}`, data),
  delete: (id: number) => api.delete(`/timetable/${id}`),
  checkConflicts: (data: unknown) => api.post("/timetable/check-conflicts", data),
  validate: (data: { academic_year_id?: number; version_id?: number }) =>
    api.post("/timetable/validate", data),
  preflight: (data: { academic_year_id?: number; class_id?: number; section_id?: number }) =>
    api.post("/timetable/preflight", data),
  swap: (entryAId: number, entryBId: number) =>
    api.post("/timetable/swap", { entry_a_id: entryAId, entry_b_id: entryBId }),
  unlock: (entryId: number) => api.post(`/timetable/${entryId}/unlock`),
  listFixedSlots: (params?: {
    academic_year_id?: number
    section_id?: number
    teacher_id?: number
    status?: string
  }) => api.get("/timetable/fixed-slots", { params }),
  createFixedSlot: (data: unknown) => api.post("/timetable/fixed-slots", data),
  updateFixedSlot: (id: number, data: unknown) => api.patch(`/timetable/fixed-slots/${id}`, data),
  deleteFixedSlot: (id: number) => api.delete(`/timetable/fixed-slots/${id}`),
  freeRooms: (params: {
    day_id: number
    period_id: number
    academic_year_id?: number
    version_id?: number
  }) => api.get("/timetable/reports/free-rooms", { params }),
  freeTeachers: (params: {
    day_id: number
    period_id: number
    academic_year_id?: number
    version_id?: number
  }) => api.get("/timetable/reports/free-teachers", { params }),
  generate: (data: {
    academic_year_id?: number
    class_id?: number
    section_id?: number
    version_id?: number
  }) => api.post("/timetable/generate", data),
  clear: (sectionId: number, academicYearId?: number, versionId?: number) =>
    api.delete("/timetable/clear", {
      params: { section_id: sectionId, academic_year_id: academicYearId, version_id: versionId },
    }),
  listAvailability: (params?: { teacher_id?: number; day_id?: number }) =>
    api.get("/timetable/availability", { params }),
  createAvailability: (data: unknown) => api.post("/timetable/availability", data),
  bulkAvailability: (data: unknown) => api.post("/timetable/availability/bulk", data),
  deleteAvailability: (id: number) => api.delete(`/timetable/availability/${id}`),
  listRoomAvailability: (params?: { room_id?: number; day_id?: number }) =>
    api.get("/timetable/room-availability", { params }),
  bulkRoomAvailability: (data: unknown) => api.post("/timetable/room-availability/bulk", data),
  deleteRoomAvailability: (id: number) => api.delete(`/timetable/room-availability/${id}`),
  listSectionAvailability: (params?: { section_id?: number; day_id?: number }) =>
    api.get("/timetable/section-availability", { params }),
  bulkSectionAvailability: (data: unknown) => api.post("/timetable/section-availability/bulk", data),
  deleteSectionAvailability: (id: number) => api.delete(`/timetable/section-availability/${id}`),
  listConstraints: (params?: { constraint_type?: string; priority?: string }) =>
    api.get("/timetable/constraints", { params }),
  createConstraint: (data: unknown) => api.post("/timetable/constraints", data),
  updateConstraint: (id: number, data: unknown) => api.patch(`/timetable/constraints/${id}`, data),
  deleteConstraint: (id: number) => api.delete(`/timetable/constraints/${id}`),
  listVersions: (academicYearId: number) =>
    api.get("/timetable/versions", { params: { academic_year_id: academicYearId } }),
  createVersion: (academicYearId: number, data?: unknown) =>
    api.post(`/timetable/versions?academic_year_id=${academicYearId}`, data || {}),
  publishVersion: (id: number) => api.post(`/timetable/versions/${id}/publish`),
  deleteVersion: (id: number) => api.delete(`/timetable/versions/${id}`),
}

export const teacherAttendanceApi = {
  list: (params?: { teacher_id?: number; from_date?: string; to_date?: string; skip?: number; limit?: number }) =>
    api.get("/teacher-attendance/", { params }),
  get: (id: number) => api.get(`/teacher-attendance/${id}`),
  create: (data: unknown) => api.post("/teacher-attendance/", data),
  update: (id: number, data: unknown) => api.patch(`/teacher-attendance/${id}`, data),
  delete: (id: number) => api.delete(`/teacher-attendance/${id}`),
}

export const attendanceApi = {
  list: (params?: {
    section_id?: number
    from_date?: string
    to_date?: string
    skip?: number
    limit?: number
  }) => api.get("/attendance/", { params }),
  get: (id: number) => api.get(`/attendance/${id}`),
  create: (data: unknown) => api.post("/attendance/", data),
  update: (id: number, data: unknown) => api.put(`/attendance/${id}`, data),
  delete: (id: number) => api.delete(`/attendance/${id}`),
  studentReport: (studentId: number, params?: { from_date?: string; to_date?: string }) =>
    api.get(`/attendance/reports/student/${studentId}`, { params }),
  markSheet: (sectionId: number, date: string) =>
    api.get(`/attendance/section/${sectionId}/marks`, { params: { date } }),
  mark: (data: unknown) => api.post("/attendance/mark", data),
  monthly: (sectionId: number, year: number, month: number) =>
    api.get(`/attendance/section/${sectionId}/monthly`, { params: { year, month } }),
}

export const leaveApplicationsApi = {
  list: (params?: {
    student_id?: number
    section_id?: number
    status?: string
    from_date?: string
    to_date?: string
    skip?: number
    limit?: number
  }) => api.get("/leave-applications/", { params }),
  my: () => api.get("/leave-applications/my"),
  pending: () => api.get("/leave-applications/pending"),
  create: (data: unknown) => api.post("/leave-applications/", data),
  approve: (id: number, remarks?: string) =>
    api.put(`/leave-applications/${id}/approve`, { remarks: remarks || null }),
  reject: (id: number, remarks: string) =>
    api.put(`/leave-applications/${id}/reject`, { remarks }),
  cancel: (id: number) => api.post(`/leave-applications/${id}/cancel`),
}

export const penaltiesApi = {
  list: (params?: { student_id?: number; status?: string; skip?: number; limit?: number }) =>
    api.get("/penalties/", { params }),
  settings: () => api.get("/penalties/settings"),
  create: (data: unknown) => api.post("/penalties/", data),
  update: (id: number, data: unknown) => api.patch(`/penalties/${id}`, data),
  delete: (id: number) => api.delete(`/penalties/${id}`),
}

export const attendancePoliciesApi = {
  list: () => api.get("/attendance-policies/"),
  create: (data: unknown) => api.post("/attendance-policies/", data),
  update: (id: number, data: unknown) => api.patch(`/attendance-policies/${id}`, data),
  delete: (id: number) => api.delete(`/attendance-policies/${id}`),
}

export const examsApi = {
  list: (params?: { skip?: number; limit?: number; class_id?: number }) =>
    api.get("/exams/", { params }),
  get: (id: number) => api.get(`/exams/${id}`),
  create: (data: unknown) => api.post("/exams/", data),
  update: (id: number, data: unknown) => api.patch(`/exams/${id}`, data),
  delete: (id: number) => api.delete(`/exams/${id}`),
  enterMarks: (examId: number, examSubjectId: number, data: unknown) =>
    api.post(`/exams/${examId}/subjects/${examSubjectId}/marks`, { marks: data }),
  getMarks: (examId: number, examSubjectId: number) =>
    api.get(`/exams/${examId}/subjects/${examSubjectId}/marks`),
  publish: (examId: number) => api.post(`/exams/${examId}/publish`),
  calculate: (examId: number) => api.post(`/exams/${examId}/calculate`),
  finalize: (examId: number) => api.post(`/exams/${examId}/finalize`),
  overrideResult: (examId: number, studentId: number, data: { reason: string; remarks?: string | null }) =>
    api.post(`/exams/${examId}/results/${studentId}/override`, data),
  results: (examId: number, params?: { pass_status?: string; section_id?: number }) =>
    api.get(`/exams/${examId}/results`, { params }),
  myResults: () => api.get("/exams/my-results"),
  myResult: (examId: number, studentId?: number) =>
    api.get(`/exams/${examId}/my-result`, { params: { student_id: studentId } }),
}

export const finalResultsApi = {
  examOptions: (classId: number) =>
    api.get("/final-results/exams", { params: { class_id: classId } }),
  list: (classId: number, params?: { section_id?: number; pass_status?: string }) =>
    api.get("/final-results/", { params: { class_id: classId, ...params } }),
  calculate: (data: { class_id: number; exam_ids: number[]; pass_threshold?: number }) =>
    api.post("/final-results/calculate", data),
  byPaper: (classId: number, examIds: number[]) =>
    api.get("/final-results/by-paper", {
      params: { class_id: classId, exam_ids: examIds.join(",") },
    }),
  clear: (classId: number) =>
    api.delete("/final-results/", { params: { class_id: classId } }),
}

export const promotionsApi = {
  mapping: (fromAcademicYearId: number, toAcademicYearId: number) =>
    api.get("/promotions/mapping", {
      params: { from_academic_year_id: fromAcademicYearId, to_academic_year_id: toAcademicYearId },
    }),
  saveMapping: (data: {
    from_academic_year_id: number
    to_academic_year_id: number
    mappings: { from_class_id: number; to_class_id: number | null }[]
  }) => api.put("/promotions/mapping", data),
  preview: (
    fromAcademicYearId: number,
    toAcademicYearId: number,
    params?: { from_class_id?: number; section_id?: number }
  ) =>
    api.get("/promotions/preview", {
      params: {
        from_academic_year_id: fromAcademicYearId,
        to_academic_year_id: toAcademicYearId,
        ...params,
      },
    }),
  confirm: (data: {
    from_academic_year_id: number
    to_academic_year_id: number
    items: PromotionItem[]
    set_current_academic_year?: boolean
  }) => api.post("/promotions/confirm", data),
  setupNextYear: (data: {
    from_academic_year_id: number
    name: string
    start_date: string
    end_date: string
    set_current?: boolean
  }) => api.post("/promotions/setup-next-year", data),
  history: (params?: {
    from_academic_year_id?: number
    to_academic_year_id?: number
    student_id?: number
    limit?: number
  }) => api.get("/promotions/history", { params }),
  studentHistory: (studentId: number) =>
    api.get("/promotions/student-history", { params: { student_id: studentId } }),
}

export const awardSheetsApi = {
  list: (params?: { exam_id?: number; teacher_id?: number; section_id?: number; status?: string }) =>
    api.get("/award-sheets/", { params }),
  generate: (examId: number) => api.post("/award-sheets/generate", null, { params: { exam_id: examId } }),
  get: (id: number) => api.get(`/award-sheets/${id}`),
  saveMarks: (id: number, marks: { student_id: number; marks_obtained: number }[]) =>
    api.post(`/award-sheets/${id}/marks`, marks),
  submit: (id: number) => api.post(`/award-sheets/${id}/submit`),
  correctionRequest: (id: number, reason: string) =>
    api.post(`/award-sheets/${id}/correction-request`, null, { params: { reason } }),
  correctionDecision: (id: number, accept: boolean) =>
    api.post(`/award-sheets/${id}/correction-decision`, null, { params: { accept } }),
  verify: (id: number) => api.post(`/award-sheets/${id}/verify`),
  bulkVerify: (examId: number) => api.post("/award-sheets/bulk-verify", null, { params: { exam_id: examId } }),
  downloadTemplate: (id: number) =>
    api.get(`/award-sheets/${id}/template`, { responseType: "blob" }),
  importPreview: (id: number, file: File) => {
    const fd = new FormData()
    fd.append("file", file)
    return api.post(`/award-sheets/${id}/import-preview`, fd, {
      headers: { "Content-Type": "multipart/form-data" },
    })
  },
  importConfirm: (id: number, rows: { student_id: number; marks_obtained: number }[]) =>
    api.post(`/award-sheets/${id}/import-confirm`, rows),
}

export const transportApi = {
  dashboard: () => api.get("/transport/dashboard"),
  routes: {
    list: () => api.get("/transport/routes"),
    create: (data: unknown) => api.post("/transport/routes", data),
    update: (id: number, data: unknown) => api.patch(`/transport/routes/${id}`, data),
    delete: (id: number) => api.delete(`/transport/routes/${id}`),
  },
  stops: {
    list: (routeId?: number) => api.get("/transport/stops", { params: routeId ? { route_id: routeId } : undefined }),
    create: (data: unknown) => api.post("/transport/stops", data),
    update: (id: number, data: unknown) => api.patch(`/transport/stops/${id}`, data),
    delete: (id: number) => api.delete(`/transport/stops/${id}`),
  },
  vehicles: {
    list: () => api.get("/transport/vehicles"),
    create: (data: unknown) => api.post("/transport/vehicles", data),
    update: (id: number, data: unknown) => api.patch(`/transport/vehicles/${id}`, data),
    delete: (id: number) => api.delete(`/transport/vehicles/${id}`),
  },
  drivers: {
    list: (vehicleId?: number) =>
      api.get("/transport/drivers", { params: vehicleId ? { vehicle_id: vehicleId } : undefined }),
    create: (data: unknown) => api.post("/transport/drivers", data),
    update: (id: number, data: unknown) => api.patch(`/transport/drivers/${id}`, data),
    delete: (id: number) => api.delete(`/transport/drivers/${id}`),
  },
  maintenance: {
    list: (params?: { vehicle_id?: number; status?: string }) => api.get("/transport/maintenance", { params }),
    create: (data: unknown) => api.post("/transport/maintenance", data),
    update: (id: number, data: unknown) => api.patch(`/transport/maintenance/${id}`, data),
  },
  attendance: {
    list: (date?: string) => api.get("/transport/attendance", { params: date ? { date } : undefined }),
    roster: (date?: string) => api.get("/transport/attendance/roster", { params: date ? { date } : undefined }),
    saveSheet: (data: unknown) => api.post("/transport/attendance", data),
    update: (id: number, data: unknown) => api.patch(`/transport/attendance/${id}`, data),
  },
  assignments: {
    list: (params?: { student_id?: number; route_id?: number; active_only?: boolean }) =>
      api.get("/transport/assignments", { params }),
    active: (studentId: number) => api.get(`/transport/assignments/active/${studentId}`),
    create: (data: unknown) => api.post("/transport/assignments", data),
    update: (id: number, data: unknown) => api.patch(`/transport/assignments/${id}`, data),
    delete: (id: number) => api.delete(`/transport/assignments/${id}`),
  },
  feeAssignments: () => api.get("/transport/fee-assignments"),
  feePreview: (studentId: number) => api.get(`/transport/fee-preview/${studentId}`),
}

/** The Librarian's desk: catalog, loans, returns, overdue and fines. */
export const libraryApi = {
  dashboard: () => api.get("/library/dashboard"),
  categories: {
    list: () => api.get("/library/categories"),
    create: (data: unknown) => api.post("/library/categories", data),
    update: (id: number, data: unknown) => api.patch(`/library/categories/${id}`, data),
    delete: (id: number) => api.delete(`/library/categories/${id}`),
  },
  books: {
    list: (params?: { q?: string; category_id?: number; available?: boolean }) =>
      api.get("/library/books", { params }),
    create: (data: unknown) => api.post("/library/books", data),
    update: (id: number, data: unknown) => api.patch(`/library/books/${id}`, data),
    delete: (id: number) => api.delete(`/library/books/${id}`),
  },
  issues: {
    list: (params?: { status?: string; student_id?: number; teacher_id?: number; book_id?: number; overdue?: boolean }) =>
      api.get("/library/issues", { params }),
    create: (data: unknown) => api.post("/library/issues", data),
    /** Stamp a return, reschedule the due date or annotate the loan. */
    update: (id: number, data: unknown) => api.patch(`/library/issues/${id}`, data),
    overdue: () => api.get("/library/overdue"),
    /** A student's or a staff member's full loan history. */
    history: (borrowerType: "student" | "staff", borrowerId: number) =>
      api.get(`/library/history/${borrowerType}/${borrowerId}`),
  },
  fines: {
    list: (params?: { status?: string; issue_id?: number }) => api.get("/library/fines", { params }),
    create: (data: unknown) => api.post("/library/fines", data),
    update: (id: number, data: unknown) => api.patch(`/library/fines/${id}`, data),
  },
}

export const feesApi = {
  invoices: {
    list: (params?: { student_id?: number; status?: string; class_id?: number; section_id?: number; skip?: number; limit?: number }) =>
      api.get("/fee-invoices/", { params }),
    get: (id: number) => api.get(`/fee-invoices/${id}`),
    create: (data: unknown) => api.post("/fee-invoices/", data),
    createBulk: (data: unknown) => api.post("/fee-invoices/bulk", data),
    update: (id: number, data: unknown) => api.patch(`/fee-invoices/${id}`, data),
    delete: (id: number) => api.delete(`/fee-invoices/${id}`),
    generateMonthly: (data?: { year_month?: string; academic_year_id?: number }) =>
      api.post("/fee-invoices/generate-monthly", data || {}),
    generateInitial: (studentId: number, academicYearId?: number) =>
      api.post("/fee-invoices/generate-initial", null, { params: { student_id: studentId, academic_year_id: academicYearId } }),
    ledger: (studentId: number) => api.get(`/fee-invoices/students/${studentId}/ledger`),
    receiptPdf: (id: number) =>
      api.get(`/fee-invoices/${id}/receipt-pdf`, { responseType: "blob" }),
    feeSlipPdf: (studentId: number, academicYearId?: number) =>
      api.get(`/fee-invoices/students/${studentId}/fee-slip`, {
        responseType: "blob",
        params: { academic_year_id: academicYearId },
      }),
  },
  payments: {
    list: (params?: { invoice_id?: number; skip?: number; limit?: number }) =>
      api.get("/fee-payments/", { params }),
    create: (data: unknown) => api.post("/fee-payments/", data),
  },
  types: {
    list: () => api.get("/fee-types/"),
    create: (data: unknown) => api.post("/fee-types/", data),
    update: (id: number, data: unknown) => api.patch(`/fee-types/${id}`, data),
  },
  heads: {
    list: () => api.get("/fee-heads/"),
    create: (data: unknown) => api.post("/fee-heads/", data),
    update: (id: number, data: unknown) => api.patch(`/fee-heads/${id}`, data),
    delete: (id: number) => api.delete(`/fee-heads/${id}`),
  },
  groups: {
    list: (params?: { academic_year_id?: number }) => api.get("/fee-groups/", { params }),
    get: (id: number) => api.get(`/fee-groups/${id}`),
    create: (data: unknown) => api.post("/fee-groups/", data),
    update: (id: number, data: unknown) => api.patch(`/fee-groups/${id}`, data),
    delete: (id: number) => api.delete(`/fee-groups/${id}`),
    structures: (groupId: number) => api.get(`/fee-groups/${groupId}/structures`),
    addStructure: (groupId: number, data: unknown) => api.post(`/fee-groups/${groupId}/structures`, data),
    setClasses: (groupId: number, classIds: number[]) =>
      api.post(`/fee-groups/${groupId}/classes`, { class_ids: classIds }),
  },
  structures: {
    list: (params?: { fee_group_id?: number }) => api.get("/fee-structures/", { params }),
    create: (data: unknown) => api.post("/fee-structures/", data),
    update: (id: number, data: unknown) => api.patch(`/fee-structures/${id}`, data),
    delete: (id: number) => api.delete(`/fee-structures/${id}`),
  },
  assignments: {
    list: (params?: { student_id?: number; academic_year_id?: number }) =>
      api.get("/fee-assignments/", { params }),
    assignToStudent: (studentId: number, data: { academic_year_id?: number; generate_initial?: boolean }) =>
      api.post(`/fee-assignments/students/${studentId}/assign`, data),
    update: (id: number, data: unknown) => api.patch(`/fee-assignments/${id}`, data),
    delete: (id: number) => api.delete(`/fee-assignments/${id}`),
  },
  concessions: {
    list: (params?: { student_id?: number }) => api.get("/fee-concessions/", { params }),
    create: (data: unknown) => api.post("/fee-concessions/", data),
    update: (id: number, data: unknown) => api.patch(`/fee-concessions/${id}`, data),
    delete: (id: number) => api.delete(`/fee-concessions/${id}`),
  },
  boardFees: {
    list: () => api.get("/board-fee-schedules/"),
    create: (data: unknown) => api.post("/board-fee-schedules/", data),
    update: (id: number, data: unknown) => api.patch(`/board-fee-schedules/${id}`, data),
    delete: (id: number) => api.delete(`/board-fee-schedules/${id}`),
    generate: (id: number) => api.post(`/board-fee-schedules/${id}/generate`),
  },
  challans: {
    list: (params?: {
      period?: string
      student_id?: number
      status_filter?: string
      class_id?: number
      section_id?: number
      skip?: number
      limit?: number
    }) => api.get("/fee-challans/", { params }),
    get: (id: number) => api.get(`/fee-challans/${id}`),
    summary: (period: string) => api.get("/fee-challans/summary", { params: { period } }),
    create: (data: { student_id: number; period: string; notes?: string }) =>
      api.post("/fee-challans/", data),
    generateBulk: (data: { period: string; class_id?: number | null; section_id?: number | null }) =>
      api.post("/fee-challans/generate", data),
    settle: (id: number, data: { amount: number; payment_method: string; payment_date?: string; transaction_id?: string; reference_number?: string }) =>
      api.post(`/fee-challans/${id}/settle`, data),
    cancel: (id: number, reason: string) => api.post(`/fee-challans/${id}/cancel`, { reason }),
    inquiry: (id: number) => api.post(`/fee-challans/${id}/inquiry`),
    pdf: (id: number) => api.get(`/fee-challans/${id}/pdf`, { responseType: "blob" }),
    status: (psid: string) => api.get(`/fee-challans/status/${psid}`),
    simulatePayment: (psid: string, amount?: number, bank_ref?: string) =>
      api.post("/1bill/simulate-payment", { psid, amount, bank_ref }),
    gatewayHealth: () => api.get("/1bill/health"),
  },
}

export const employeeApi = {
  employees: {
    list: (params?: { skip?: number; limit?: number }) =>
      api.get("/employee/list", { params }),
    get: (id: number) => api.get(`/employee/${id}`),
    create: (data: unknown) => api.post("/employee/", data),
    update: (id: number, data: unknown) => api.patch(`/employee/${id}`, data),
    delete: (id: number) => api.delete(`/employee/${id}`),
  },
  policy: {
    get: () => api.get("/employee/policy"),
    update: (data: unknown) => api.patch("/employee/policy", data),
  },
  leaves: {
    list: (params?: { teacher_id?: number; status?: string; from_date?: string; to_date?: string; skip?: number; limit?: number }) =>
      api.get("/employee/leaves", { params }),
    create: (data: unknown) => api.post("/employee/leaves", data),
    update: (id: number, data: unknown) => api.patch(`/employee/leaves/${id}`, data),
  },
  salaries: {
    list: (params?: { month?: number; year?: number; teacher_id?: number; skip?: number; limit?: number }) =>
      api.get("/employee/salaries", { params }),
    calculate: (data: unknown) => api.post("/employee/salaries/calculate", data),
    finalize: (id: number) => api.post(`/employee/salaries/${id}/finalize`),
  },
}

export const schoolsApi = {
  list: (params?: { skip?: number; limit?: number }) =>
    api.get("/schools/", { params }),
  get: (id: number) => api.get(`/schools/${id}`),
  create: (data: unknown) => api.post("/schools/", data),
  update: (id: number, data: unknown) => api.patch(`/schools/${id}`, data),
  delete: (id: number) => api.delete(`/schools/${id}`),
  /** Superadmin: every school-admin login (reset / deactivate / activate). */
  admins: () => api.get("/schools/admins"),
  /** Superadmin: give a school without one an admin ID + password. */
  createAdmin: (schoolId: number, data: unknown) => api.post(`/schools/${schoolId}/admin`, data),
  /** Superadmin: reset the admin ID or password, or activate/deactivate it. */
  updateAdmin: (schoolId: number, data: unknown) => api.patch(`/schools/${schoolId}/admin`, data),
  uploadLogo: (id: number, file: File) => {
    const formData = new FormData()
    formData.append("file", file)
    return api.post(`/schools/${id}/logo`, formData, {
      headers: { "Content-Type": "multipart/form-data" },
    })
  },
  logoUrl: (logo: string | null | undefined) => {
    if (!logo) return null
    if (/^https?:\/\//.test(logo)) return logo
    const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
    return `${base.replace("/api/v1", "")}${logo}`
  },
}

/** Login IDs (ID + password) a school admin hands out to his own school. */
export const schoolAccountsApi = {
  list: (params: {
    entity_type: SchoolAccountType
    school_id?: number
    search?: string
    account?: "all" | "with" | "without"
    skip?: number
    limit?: number
  }) => api.get("/school-accounts/", { params }),
  /** Creates the login; the plain password is returned ONCE in the response. */
  create: (entityType: SchoolAccountType, entityId: number, data: { username?: string; password?: string }, schoolId?: number) =>
    api.post(`/school-accounts/${entityType}/${entityId}`, data, { params: { school_id: schoolId } }),
  /** Reset ID, reset password, and/or deactivate-activate. */
  update: (
    entityType: SchoolAccountType,
    entityId: number,
    data: { username?: string; password?: string; is_active?: boolean },
    schoolId?: number
  ) => api.patch(`/school-accounts/${entityType}/${entityId}`, data, { params: { school_id: schoolId } }),
}

/**
 * School-level settings a school admin controls for his own campus.
 * Deliberately NOT under /schools — that prefix is platform-superadmin only.
 */
export const schoolSettingsApi = {
  studentPortal: () => api.get("/school-settings/student-portal"),
  updateStudentPortal: (data: { show_fees_to_students: boolean }) =>
    api.patch("/school-settings/student-portal", data),
  autoBilling: () => api.get("/school-settings/auto-billing"),
  updateAutoBilling: (data: { enabled: boolean }) => api.patch("/school-settings/auto-billing", data),
  /** Withhold a student's roll slip while their fee balance is outstanding. */
  examSlips: () => api.get("/school-settings/exam-slips"),
  updateExamSlips: (data: { withhold_unpaid: boolean }) => api.patch("/school-settings/exam-slips", data),
  /** The school's instruction medium (english | urdu) - the default for new content. */
  medium: () => api.get("/school-settings/medium"),
  updateMedium: (data: { medium: string }) => api.patch("/school-settings/medium", data),
  billingRuns: (limit = 12) => api.get("/school-settings/billing-runs", { params: { limit } }),
}

export const qrApi = {
  student: (studentId: number) => api.get(`/qr/students/${studentId}`),
  studentImage: (studentId: number) => api.get(`/qr/students/${studentId}/image`, { responseType: "blob" }),
  rotateStudent: (studentId: number) => api.post(`/qr/students/${studentId}/rotate`),
  revokeStudent: (studentId: number) => api.post(`/qr/students/${studentId}/revoke`),
  invoice: (invoiceId: number) => api.get(`/qr/invoices/${invoiceId}`),
  payment: (paymentId: number) => api.get(`/qr/payments/${paymentId}`),
}

export const reportsApi = {
  attendance: (params?: {
    class_id?: number
    section_id?: number
    from_date?: string
    to_date?: string
  }) => api.get("/reports/attendance", { params }),
  fee: (params?: {
    from_date?: string
    to_date?: string
    group_by?: string
  }) => api.get("/reports/fee", { params }),
  students: () => api.get("/reports/students"),
  exam: (examId: number) => api.get(`/reports/exams/${examId}`),
  teachers: () => api.get("/reports/teachers"),
}

export const homeworkApi = {
  list: (params?: {
    class_id?: number
    section_id?: number
    subject_id?: number
    academic_year_id?: number
    status?: string
    from_date?: string
    to_date?: string
    /** 'mine' (default) or 'all' - teachers may edit any homework of their school. */
    scope?: "mine" | "all"
    skip?: number
    limit?: number
  }) => api.get("/homeworks/", { params }),
  get: (id: number) => api.get(`/homeworks/${id}`),
  create: (data: unknown) => api.post("/homeworks/", data),
  update: (id: number, data: unknown) => api.patch(`/homeworks/${id}`, data),
  delete: (id: number) => api.delete(`/homeworks/${id}`),
  stats: () => api.get("/homeworks/stats"),
  assigned: () => api.get("/homeworks/assigned"),
  my: (params?: { from_date?: string; to_date?: string }) =>
    api.get("/homeworks/my", { params }),
  /** One list, every subject, soonest deadline first. Students only. */
  todo: () => api.get("/homeworks/todo"),
  myChildren: () => api.get("/homeworks/my-children"),
  calendar: (month?: string, studentId?: number) =>
    api.get("/homeworks/calendar", { params: { month, student_id: studentId } }),
  uploadAttachment: (id: number, file: File) => {
    const formData = new FormData()
    formData.append("file", file)
    return api.post(`/homeworks/${id}/attachments`, formData, {
      headers: { "Content-Type": "multipart/form-data" },
    })
  },
  deleteAttachment: (attachmentId: number) =>
    api.delete(`/homeworks/attachments/${attachmentId}`),
  submissions: (id: number) => api.get(`/homeworks/${id}/submissions`),
  mySubmission: (id: number) => api.get(`/homeworks/${id}/my-submission`),
  submit: (id: number, file: File | null, remarks: string) => {
    const formData = new FormData()
    if (file) formData.append("file", file)
    formData.append("remarks", remarks)
    return api.post(`/homeworks/${id}/submit`, formData, {
      headers: { "Content-Type": "multipart/form-data" },
    })
  },
  review: (submissionId: number, data: { marks?: number | null; status?: string; remarks?: string | null }) =>
    api.patch(`/homeworks/submissions/${submissionId}`, data),
}

export const notificationsApi = {
  list: (limit?: number) => api.get("/notifications/", { params: { limit } }),
  unreadCount: () => api.get("/notifications/unread-count"),
  markRead: (id: number) => api.post(`/notifications/${id}/read`),
  markAllRead: () => api.post("/notifications/read-all"),
}

// School-wide notice board: everyone reads, only the school admin writes.
export const noticesApi = {
  list: (limit?: number) => api.get("/notices/", { params: { limit } }),
  get: (id: number) => api.get(`/notices/${id}`),
  create: (data: { title: string; message?: string }) => api.post("/notices/", data),
  upload: (data: FormData) =>
    api.post("/notices/upload", data, { headers: { "Content-Type": "multipart/form-data" } }),
  update: (id: number, data: { title?: string; message?: string }) => api.put(`/notices/${id}`, data),
  attach: (id: number, data: FormData) =>
    api.post(`/notices/${id}/attachment`, data, { headers: { "Content-Type": "multipart/form-data" } }),
  remove: (id: number) => api.delete(`/notices/${id}`),
}

// Teacher lesson plans: a teacher keeps their own, the principal reads them all.
export const lessonPlansApi = {
  list: (params?: {
    class_id?: number
    section_id?: number
    subject_id?: number
    teacher_id?: number
    status?: string
    from_date?: string
    to_date?: string
    skip?: number
    limit?: number
  }) => api.get("/lesson-plans/", { params }),
  progress: (teacherId?: number) => api.get("/lesson-plans/progress", { params: { teacher_id: teacherId } }),
  get: (id: number) => api.get(`/lesson-plans/${id}`),
  create: (data: unknown) => api.post("/lesson-plans/", data),
  update: (id: number, data: unknown) => api.patch(`/lesson-plans/${id}`, data),
  delete: (id: number) => api.delete(`/lesson-plans/${id}`),
}

// Class announcements: a teacher posts to a section they teach; students and
// parents of that section read it (and get a bell notification).
export const announcementsApi = {
  list: (params?: { section_id?: number; skip?: number; limit?: number }) =>
    api.get("/announcements/", { params }),
  create: (data: {
    class_id: number
    section_id: number
    subject_id?: number
    title: string
    message: string
    audience: string
  }) => api.post("/announcements/", data),
  update: (id: number, data: unknown) => api.patch(`/announcements/${id}`, data),
  delete: (id: number) => api.delete(`/announcements/${id}`),
}

export const familiesApi = {
  list: (params?: { skip?: number; limit?: number }) =>
    api.get("/families/", { params }),
  get: (id: number) => api.get(`/families/${id}`),
  create: (data: unknown) => api.post("/families/", data),
  update: (id: number, data: unknown) => api.patch(`/families/${id}`, data),
  delete: (id: number) => api.delete(`/families/${id}`),
  account: (id: number) => api.get(`/families/${id}/account`),
  pay: (id: number, data: unknown) => api.post(`/families/${id}/payments`, data),
  wallet: (id: number) => api.get(`/families/${id}/wallet`),
  applyWallet: (id: number, data: unknown) =>
    api.post(`/families/${id}/wallet/apply`, data),
}

export const guardiansApi = {
  list: (params?: { skip?: number; limit?: number; family_id?: number }) =>
    api.get("/parents/", { params }),
  get: (id: number) => api.get(`/parents/${id}`),
  create: (data: unknown) => api.post("/parents/", data),
  update: (id: number, data: unknown) => api.patch(`/parents/${id}`, data),
  delete: (id: number) => api.delete(`/parents/${id}`),
}

export const concessionPoliciesApi = {
  list: () => api.get("/concession-policies/"),
  create: (data: unknown) => api.post("/concession-policies/", data),
  update: (id: number, data: unknown) => api.patch(`/concession-policies/${id}`, data),
  delete: (id: number) => api.delete(`/concession-policies/${id}`),
}

export const familyFeeProfilesApi = {
  list: (params?: { family_id?: number }) =>
    api.get("/family-fee-profiles/", { params }),
  create: (data: unknown) => api.post("/family-fee-profiles/", data),
  update: (id: number, data: unknown) => api.patch(`/family-fee-profiles/${id}`, data),
  delete: (id: number) => api.delete(`/family-fee-profiles/${id}`),
}

export type FinancePeriod =
  | "today" | "yesterday" | "this_week" | "last_week"
  | "this_month" | "last_month" | "this_quarter"
  | "this_year" | "last_year" | "custom"

export type FinanceQuery = {
  period?: FinancePeriod
  from_date?: string
  to_date?: string
  payment_method?: string
}

export const expenseCategoriesApi = {
  list: (params?: { include_inactive?: boolean }) =>
    api.get("/expense-categories/", { params }),
  get: (id: number) => api.get(`/expense-categories/${id}`),
  create: (data: unknown) => api.post("/expense-categories/", data),
  update: (id: number, data: unknown) => api.patch(`/expense-categories/${id}`, data),
  delete: (id: number) => api.delete(`/expense-categories/${id}`),
}

export const expensesApi = {
  list: (params?: {
    from_date?: string
    to_date?: string
    category_id?: number
    payment_method?: string
    status?: string
    skip?: number
    limit?: number
  }) => api.get("/expenses/", { params }),
  get: (id: number) => api.get(`/expenses/${id}`),
  create: (data: unknown) => api.post("/expenses/", data),
  update: (id: number, data: unknown) => api.patch(`/expenses/${id}`, data),
  reverse: (id: number, reason: string) => api.post(`/expenses/${id}/reverse`, { reason }),
  delete: (id: number) => api.delete(`/expenses/${id}`),
  uploadAttachment: (id: number, file: File) => {
    const formData = new FormData()
    formData.append("file", file)
    return api.post(`/expenses/${id}/attachment`, formData, {
      headers: { "Content-Type": "multipart/form-data" },
    })
  },
}

export const financeApi = {
  summary: (params: FinanceQuery) => api.get("/finance/summary", { params }),
  trend: (params: FinanceQuery) => api.get("/finance/trend", { params }),
  incomeBreakdown: (params: FinanceQuery & { group_by?: "method" | "fee_head" }) =>
    api.get("/finance/income-breakdown", { params }),
  expenseBreakdown: (params: FinanceQuery) => api.get("/finance/expense-breakdown", { params }),
}

export const riskAlertsApi = {
  scan: () => api.post("/risk-alerts/scan", {}),
  list: (params?: {
    risk_level?: "medium" | "high"
    status?: "open" | "acknowledged" | "resolved" | "dismissed"
    section_id?: number
    student_id?: number
    limit?: number
    offset?: number
  }) => api.get("/risk-alerts/", { params }),
  summary: () => api.get("/risk-alerts/summary"),
  myChildren: () => api.get("/risk-alerts/my-children"),
  get: (id: number) => api.get(`/risk-alerts/${id}`),
  review: (
    id: number,
    data: { status: "acknowledged" | "resolved" | "dismissed"; note?: string | null; notify_parents?: boolean }
  ) => api.post(`/risk-alerts/${id}/review`, data),
}

export const inventoryApi = {
  items: (params?: {
    search?: string
    category?: string
    include_inactive?: boolean
    skip?: number
    limit?: number
  }) => api.get("/inventory/items", { params }),
  createItem: (data: unknown) => api.post("/inventory/items", data),
  updateItem: (id: number, data: unknown) => api.patch(`/inventory/items/${id}`, data),
  deleteItem: (id: number) => api.delete(`/inventory/items/${id}`),
  /** Buy more stock: raises qty AND auto-records the purchase as an expense */
  restock: (id: number, data: unknown) => api.post(`/inventory/items/${id}/restock`, data),
  sales: (params?: {
    payment_type?: string
    from_date?: string
    to_date?: string
    student_id?: number
    skip?: number
    limit?: number
  }) => api.get("/inventory/sales", { params }),
  getSale: (id: number) => api.get(`/inventory/sales/${id}`),
  createSale: (data: unknown) => api.post("/inventory/sales", data),
  summary: () => api.get("/inventory/summary"),
}

// ---------------------------------------------------------------------------
// Accountant Portal: fee collection, other income, expenses, payroll, cash &
// bank, the ledger, defaulters, approvals and the 10 financial reports.
// ---------------------------------------------------------------------------

export const accountantApi = {
  dashboard: (params?: { period?: string; from_date?: string; to_date?: string }) =>
    api.get("/accountant/dashboard", { params }),
}

// ---------------------------------------------------------------------------
// Principal Portal: one read-only board for the whole school - performance,
// staff, results, attendance, money and everything waiting for a signature.
// ---------------------------------------------------------------------------
export const principalApi = {
  dashboard: (params?: { period?: string; from_date?: string; to_date?: string }) =>
    api.get("/principal/dashboard", { params }),
}

export const incomeApi = {
  categories: {
    list: () => api.get("/income/categories"),
    create: (data: unknown) => api.post("/income/categories", data),
    update: (id: number, data: unknown) => api.patch(`/income/categories/${id}`, data),
    delete: (id: number) => api.delete(`/income/categories/${id}`),
  },
  transactions: {
    list: (params?: {
      from_date?: string
      to_date?: string
      category_id?: number
      payment_method?: string
      skip?: number
      limit?: number
    }) => api.get("/income/transactions", { params }),
    count: (params?: { from_date?: string; to_date?: string; category_id?: number }) =>
      api.get("/income/transactions/count", { params }),
    create: (data: unknown) => api.post("/income/transactions", data),
    update: (id: number, data: unknown) => api.patch(`/income/transactions/${id}`, data),
    delete: (id: number) => api.delete(`/income/transactions/${id}`),
    uploadAttachment: (id: number, file: File) => {
      const formData = new FormData()
      formData.append("file", file)
      return api.post(`/income/transactions/${id}/attachment`, formData, {
        headers: { "Content-Type": "multipart/form-data" },
      })
    },
  },
}

export const financialApi = {
  accounts: {
    list: () => api.get("/financial/accounts"),
    create: (data: unknown) => api.post("/financial/accounts", data),
    update: (id: number, data: unknown) => api.patch(`/financial/accounts/${id}`, data),
  },
  /** Live cash/bank/total balances straight off the ledger. */
  balances: () => api.get("/financial/balances"),
  transactions: (params?: {
    account_id?: number
    category?: string
    source_type?: string
    status?: string
    from_date?: string
    to_date?: string
    search?: string
    skip?: number
    limit?: number
  }) => api.get("/financial/transactions", { params }),
  cashBook: (params?: { period?: string; from_date?: string; to_date?: string }) =>
    api.get("/financial/cash-book", { params }),
  bankBook: (params?: { period?: string; from_date?: string; to_date?: string }) =>
    api.get("/financial/bank-book", { params }),
  transfers: {
    list: (params?: { from_date?: string; to_date?: string; skip?: number; limit?: number }) =>
      api.get("/financial/transfers", { params }),
    /** Cash-to-bank and back: two ledger legs, never income. */
    create: (data: unknown) => api.post("/financial/transfers", data),
  },
  auditLogs: (params?: { limit?: number; skip?: number }) =>
    api.get("/financial/audit-logs", { params }),
  documents: (params?: { limit?: number }) => api.get("/financial/documents", { params }),
  settings: () => api.get("/financial/settings"),
  /** School Admin only - the approval thresholds the school runs on. */
  updateSettings: (data: unknown) => api.patch("/financial/settings", data),
}

export const payrollApi = {
  runs: {
    list: (params?: { month?: number; year?: number; status?: string; skip?: number; limit?: number }) =>
      api.get("/payroll/runs", { params }),
    get: (id: number) => api.get(`/payroll/runs/${id}`),
    create: (data: { month: number; year: number; notes?: string }) =>
      api.post("/payroll/runs", data),
    submit: (id: number) => api.post(`/payroll/runs/${id}/submit`),
    approve: (id: number) => api.post(`/payroll/runs/${id}/approve`),
    pay: (id: number, data: unknown) => api.post(`/payroll/runs/${id}/pay`, data),
  },
  payments: {
    list: (params?: { month?: number; year?: number; skip?: number; limit?: number }) =>
      api.get("/payroll/payments", { params }),
    reverse: (id: number, reason: string) =>
      api.post(`/payroll/payments/${id}/reverse`, { reason }),
  },
  payslips: {
    get: (salaryId: number) => api.get(`/payroll/payslips/${salaryId}`),
    pdf: (salaryId: number) =>
      api.get(`/payroll/payslips/${salaryId}/pdf`, { responseType: "blob" }),
  },
}

/** The 10 financial reports; `format` swaps JSON for an Excel/PDF download. */
export const FINANCIAL_REPORTS = [
  { id: "daily-collection", label: "Daily Collection" },
  { id: "monthly-fee", label: "Monthly Fee" },
  { id: "outstanding", label: "Outstanding Fees" },
  { id: "class-wise-collection", label: "Class-wise Collection" },
  { id: "expense-category", label: "Expense by Category" },
  { id: "salary", label: "Salary Report" },
  { id: "cash-book", label: "Cash Book" },
  { id: "bank-book", label: "Bank Book" },
  { id: "income-expenditure", label: "Income & Expenditure" },
  { id: "annual", label: "Annual Report" },
] as const

export type FinancialReportId = (typeof FINANCIAL_REPORTS)[number]["id"]

export const financialReportsApi = {
  get: (
    report: string,
    params?: { period?: string; from_date?: string; to_date?: string; year?: number }
  ) => api.get(`/financial-reports/${report}`, { params }),
  file: (
    report: string,
    params: { period?: string; from_date?: string; to_date?: string; year?: number; format: "excel" | "pdf" }
  ) => api.get(`/financial-reports/${report}`, { params, responseType: "blob" }),
}

export const feeDefaultersApi = {
  list: (params?: {
    class_id?: number
    section_id?: number
    search?: string
    min_outstanding?: number
    min_months?: number
    skip?: number
    limit?: number
  }) => api.get("/fee-defaulters/", { params }),
  summary: () => api.get("/fee-defaulters/summary"),
  followups: {
    list: (params?: { student_id?: number; status?: string; skip?: number; limit?: number }) =>
      api.get("/fee-defaulters/followups", { params }),
    create: (data: unknown) => api.post("/fee-defaulters/followups", data),
    update: (id: number, data: unknown) => api.patch(`/fee-defaulters/followups/${id}`, data),
  },
  /** Communication only - never changes a student's academic standing. */
  remind: (studentId: number) => api.post(`/fee-defaulters/${studentId}/reminders`),
}

export const financialApprovalsApi = {
  list: (params?: {
    status?: string
    subject_type?: string
    skip?: number
    limit?: number
  }) => api.get("/financial-approvals/", { params }),
  pendingCount: () => api.get("/financial-approvals/pending-count"),
  approve: (id: number, note?: string) =>
    api.post(`/financial-approvals/${id}/approve`, note ? { note } : {}),
  reject: (id: number, note?: string) =>
    api.post(`/financial-approvals/${id}/reject`, note ? { note } : {}),
}

export const registrarApi = {
  dashboard: () => api.get("/registrar/dashboard"),

  inquiries: {
    list: (params?: { q?: string; status?: string; from_date?: string; to_date?: string; limit?: number }) =>
      api.get("/admission-inquiries/", { params }),
    get: (id: number) => api.get(`/admission-inquiries/${id}`),
    create: (data: unknown) => api.post("/admission-inquiries/", data),
    update: (id: number, data: unknown) => api.put(`/admission-inquiries/${id}`, data),
    /** Turns a warm inquiry into a draft admission application. */
    convert: (id: number) => api.post(`/admission-inquiries/${id}/convert`),
  },

  admissions: {
    list: (params?: { status?: string; q?: string; class_id?: number; limit?: number }) =>
      api.get("/admissions/", { params }),
    get: (id: number) => api.get(`/admissions/${id}`),
    create: (data: unknown) => api.post("/admissions/", data),
    update: (id: number, data: unknown) => api.put(`/admissions/${id}`, data),
    submit: (id: number) => api.post(`/admissions/${id}/submit`),
    review: (id: number) => api.post(`/admissions/${id}/review`),
    approve: (id: number, note?: string) =>
      api.post(`/admissions/${id}/approve`, note ? { note } : {}),
    reject: (id: number, reason: string) => api.post(`/admissions/${id}/reject`, { reason }),
    enroll: (id: number) => api.post(`/admissions/${id}/enroll`),
    documents: (id: number) => api.get(`/admissions/${id}/documents`),
    uploadDocument: (id: number, file: File, documentType: string) => {
      const formData = new FormData()
      formData.append("file", file)
      formData.append("document_type", documentType)
      return api.post(`/admissions/${id}/documents`, formData, {
        headers: { "Content-Type": "multipart/form-data" },
      })
    },
    /** Free seats per section - the wizard only offers sections with room. */
    seats: () => api.get("/admissions/sections/seats"),
  },

  students: {
    /** Registrar search: admission number, name or father's name. */
    search: (q: string, params?: { limit?: number }) =>
      api.get("/students/", { params: { q, ...(params ?? {}) } }),
    history: (id: number) => api.get(`/registrar/students/${id}/history`),
    changes: (params?: { student_id?: number; section?: string; limit?: number }) =>
      api.get("/registrar/changes", { params }),
  },

  allocations: {
    overview: (academicYearId?: number) =>
      api.get("/registrar/allocations", { params: { academic_year_id: academicYearId } }),
    assign: (data: { student_id: number; section_id: number; academic_year_id?: number }) =>
      api.post("/registrar/allocations/assign", data),
  },

  documents: {
    list: (params?: { status?: string; q?: string; limit?: number }) =>
      api.get("/registrar/documents", { params }),
    verify: (id: number, status: "verified" | "rejected" | "pending", note?: string) =>
      api.put(`/registrar/documents/${id}`, { status, note }),
  },

  idCards: (params?: { class_id?: number; section_id?: number; q?: string }) =>
    api.get("/registrar/id-cards", { params }),

  transfers: {
    list: (params?: { status?: string; type?: string }) =>
      api.get("/registrar/transfers", { params }),
    create: (data: unknown) => api.post("/registrar/transfers", data),
    decide: (id: number, action: "approve" | "reject", note?: string) =>
      api.post(`/registrar/transfers/${id}/decide`, { action, note }),
  },

  withdrawals: {
    list: (params?: { status?: string }) => api.get("/registrar/withdrawals", { params }),
    create: (data: unknown) => api.post("/registrar/withdrawals", data),
    update: (id: number, data: unknown) => api.put(`/registrar/withdrawals/${id}`, data),
    decide: (id: number, action: "approve" | "reject", note?: string) =>
      api.post(`/registrar/withdrawals/${id}/decide`, { action, note }),
    certificate: (id: number) => api.post(`/registrar/withdrawals/${id}/certificate`),
  },

  certificates: {
    list: (params?: { type?: string }) => api.get("/registrar/certificates", { params }),
    // The return type is spelled out because the two branches of the ternary
    // infer different response types (one sends `responseType: "blob"`), and
    // that union escapes to every caller - which then fails to satisfy a
    // consumer expecting a single response shape. `unknown` rather than `any`
    // so callers have to say what they expect the body to be.
    get: (id: number, format: "json" | "pdf" = "json"): Promise<AxiosResponse<unknown>> =>
      format === "pdf"
        ? api.get(`/registrar/certificates/${id}`, { params: { format }, responseType: "blob" })
        : api.get(`/registrar/certificates/${id}`, { params: { format } }),
  },

  parents: {
    list: (q?: string) => api.get("/registrar/parents", { params: q ? { q } : {} }),
    create: (data: unknown) => api.post("/registrar/parents", data),
    link: (id: number, data: { student_ids?: number[]; family_id?: number }) =>
      api.post(`/registrar/parents/${id}/link`, data),
    activatePortal: (id: number, data: { username: string; password: string }) =>
      api.post(`/registrar/parents/${id}/portal`, data),
    deactivatePortal: (id: number) => api.delete(`/registrar/parents/${id}/portal`),
  },

  attendanceOverview: (params?: { month?: string; class_id?: number; section_id?: number }) =>
    api.get("/registrar/attendance-overview", { params }),

  admissionFees: (params?: { status?: string }) =>
    api.get("/registrar/admission-fees", { params }),

  promotionRequests: {
    list: (params?: { status?: string }) => api.get("/registrar/promotion-requests", { params }),
    create: (data: { payload: unknown; note?: string }) =>
      api.post("/registrar/promotion-requests", data),
    decide: (id: number, action: "approve" | "reject", note?: string) =>
      api.post(`/registrar/promotion-requests/${id}/decide`, { action, note }),
  },

  reports: {
    run: (report: string, params?: Record<string, string | number | undefined>) =>
      api.get(`/registrar/reports/${report}`, { params }),
    /** Same rows as `run`, but as a downloadable Excel/PDF file. */
    download: (
      report: string,
      format: "excel" | "pdf",
      params?: Record<string, string | number | undefined>
    ) => api.get(`/registrar/reports/${report}`, { params: { ...params, format }, responseType: "blob" }),
  },

  admissionSettings: () => api.get("/school-settings/admissions"),
}

/** The Examination Controller's own endpoints (date sheets, monitoring, sign-off). */
export const examinerApi = {
  dashboard: () => api.get("/examiner/dashboard"),
  /** Per-sheet marks progress for one exam, or every exam's stage in one list. */
  marksMonitor: (examId?: number) => api.get("/examiner/marks-monitor", { params: examId ? { exam_id: examId } : {} }),
  pipeline: () => api.get("/examiner/pipeline"),
  approve: (examId: number) => api.post(`/examiner/exams/${examId}/approve`),
  reportCard: (examId: number, studentId: number) =>
    api.get("/examiner/report-card", { params: { exam_id: examId, student_id: studentId } }),
  /** The same report card as a downloadable file. */
  reportCardFile: (examId: number, studentId: number, format: "excel" | "pdf") =>
    api.get("/examiner/report-card", {
      params: { exam_id: examId, student_id: studentId, format },
      responseType: "blob",
    }),
}

/** Exam date sheets: drafted per subject, published for students in one action. */
export const examSchedulesApi = {
  list: (params?: { exam_id?: number; class_id?: number; status?: string }) =>
    api.get("/exam-schedules/", { params }),
  save: (data: { exam_id: number; items: unknown[] }) => api.post("/exam-schedules/", data),
  update: (id: number, data: unknown) => api.patch(`/exam-schedules/${id}`, data),
  remove: (id: number) => api.delete(`/exam-schedules/${id}`),
  publish: (examId: number, publish: boolean) =>
    api.post("/exam-schedules/publish", { exam_id: examId, publish }),
  /** Published sheets of the logged-in student's (or child's) class. */
  student: () => api.get("/exam-schedules/student"),
  sections: (classId: number) => api.get("/exam-schedules/sections", { params: { class_id: classId } }),
}

/**
 * The Examination preparation desk: scheduling rules, the constraint solver,
 * per-exam roll numbers and the admit-card PDFs.
 */
export const examRollsApi = {
  rules: (examId: number) => api.get(`/exam-rolls/rules/${examId}`),
  saveRules: (examId: number, data: unknown) => api.put(`/exam-rolls/rules/${examId}`, data),
  generate: (data: { exam_id: number; rules?: unknown }) =>
    api.post("/exam-rolls/generate-datesheet", data),
  /** What is wrong with the sheet as saved: blocking errors and advisories. */
  conflicts: (examId: number) => api.get("/exam-rolls/conflicts", { params: { exam_id: examId } }),
  rolls: (examId: number) => api.get(`/exam-rolls/${examId}`),
  assign: (examId: number, data: unknown) => api.post(`/exam-rolls/${examId}/assign`, data),
  updateRoll: (rollId: number, data: { roll_number: string }) =>
    api.patch(`/exam-rolls/roll/${rollId}`, data),
  clear: (examId: number) => api.delete(`/exam-rolls/${examId}`),
  /** Bulk PDF for a whole exam, one section, or one student. */
  slipsPdf: (examId: number, opts?: { studentId?: number; sectionId?: number; qr?: boolean }) =>
    api.get(`/exam-rolls/${examId}/slips.pdf`, {
      params: {
        ...(opts?.studentId ? { student_id: opts.studentId } : {}),
        ...(opts?.sectionId ? { section_id: opts.sectionId } : {}),
        qr: opts?.qr ?? true,
      },
      responseType: "blob",
    }),
  slipPdf: (rollId: number, qr = true) =>
    api.get(`/exam-rolls/roll/${rollId}/slip.pdf`, { params: { qr }, responseType: "blob" }),
  /** The logged-in student's (or a parent's child's) own slip. */
  mySlipPdf: (examId: number) =>
    api.get("/exam-rolls/my-slip.pdf", { params: { exam_id: examId }, responseType: "blob" }),
}

/** Closures the date-sheet generator refuses to schedule into. */
export const holidaysApi = {
  list: () => api.get("/holidays/"),
  create: (data: { holiday_date: string; name: string; reason?: string | null }) =>
    api.post("/holidays/", data),
  remove: (id: number) => api.delete(`/holidays/${id}`),
}

/** The per-school grading scale behind every report card. */
export const gradesApi = {
  list: () => api.get("/grades/"),
  get: (id: number) => api.get(`/grades/${id}`),
  create: (data: unknown) => api.post("/grades/", data),
  update: (id: number, data: unknown) => api.patch(`/grades/${id}`, data),
  remove: (id: number) => api.delete(`/grades/${id}`),
}

/**
 * The Receptionist's front desk: visitor log, phone log, appointment book,
 * parent inquiries and the compact student lookup. Every row is school-owned;
 * approvals, money and users live on other APIs this role cannot reach.
 */
export const receptionApi = {
  dashboard: () => api.get("/reception/dashboard"),
  visitors: {
    list: (params?: { q?: string; from_date?: string; to_date?: string; on_site?: boolean; limit?: number }) =>
      api.get("/reception/visitors", { params }),
    create: (data: unknown) => api.post("/reception/visitors", data),
    update: (id: number, data: unknown) => api.patch(`/reception/visitors/${id}`, data),
  },
  calls: {
    list: (params?: { q?: string; direction?: string; from_date?: string; to_date?: string; limit?: number }) =>
      api.get("/reception/calls", { params }),
    create: (data: unknown) => api.post("/reception/calls", data),
    update: (id: number, data: unknown) => api.patch(`/reception/calls/${id}`, data),
  },
  appointments: {
    list: (params?: { q?: string; status?: string; from_date?: string; to_date?: string; limit?: number }) =>
      api.get("/reception/appointments", { params }),
    create: (data: unknown) => api.post("/reception/appointments", data),
    update: (id: number, data: unknown) => api.patch(`/reception/appointments/${id}`, data),
  },
  parentInquiries: {
    list: (params?: { q?: string; status?: string; limit?: number }) =>
      api.get("/reception/parent-inquiries", { params }),
    create: (data: unknown) => api.post("/reception/parent-inquiries", data),
    update: (id: number, data: unknown) => api.patch(`/reception/parent-inquiries/${id}`, data),
  },
  /** Compact lookup: name, class, and who to call. */
  students: (q?: string, limit?: number) => api.get("/reception/students", { params: { q, limit } }),
}

/**
 * The Platform Super Admin Portal: the price list, one subscription per
 * school, bulk monthly invoices, payments, the platform's own staff and
 * support tickets. Every route sits behind the structural superuser gate
 * (`is_superuser AND school_id IS NULL`) - a school-scoped admin gets a 403.
 * Money history has no DELETE: invoices are waived/settled, subscriptions
 * are cancelled, tickets alone can be removed.
 */
export const platformApi = {
  dashboard: () => api.get("/platform/dashboard"),

  /**
   * The operator's roster: every school with its active-student headcount
   * and its date of subscription. Built from `schools`, so a tenant with no
   * subscription yet is still listed with a null `start_date`. `status:
   * "subscribed"` narrows to schools that actually hold a subscription;
   * any other value is a real subscription status.
   */
  subscribedSchools: (params?: { status?: string; q?: string }) =>
    api.get("/platform/schools", { params }),

  plans: {
    list: () => api.get("/platform/plans"),
    create: (data: unknown) => api.post("/platform/plans", data),
    update: (id: number, data: unknown) => api.patch(`/platform/plans/${id}`, data),
    remove: (id: number) => api.delete(`/platform/plans/${id}`),
  },

  subscriptions: {
    list: (params?: { status?: string; school_id?: number }) =>
      api.get("/platform/subscriptions", { params }),
    create: (data: unknown) => api.post("/platform/subscriptions", data),
    update: (id: number, data: unknown) => api.patch(`/platform/subscriptions/${id}`, data),
    remove: (id: number) => api.delete(`/platform/subscriptions/${id}`),
  },

  invoices: {
    list: (params?: { status?: string; school_id?: number; month?: string }) =>
      api.get("/platform/invoices", { params }),
    /** Idempotent per subscription+month: created/skipped counts come back. */
    generate: (periodMonth: string) =>
      api.post("/platform/invoices/generate", { period_month: periodMonth }),
    /** `status` accepts pending | paid | waived - `overdue` is computed. */
    update: (id: number, data: unknown) => api.patch(`/platform/invoices/${id}`, data),
  },

  payments: {
    list: (params?: { school_id?: number; method?: string; invoice_id?: number }) =>
      api.get("/platform/payments", { params }),
    create: (data: unknown) => api.post("/platform/payments", data),
  },

  /** Tenant kill switch: flips `schools.is_active`, logins die on both sides. */
  suspendSchool: (id: number) => api.post(`/platform/schools/${id}/suspend`),
  activateSchool: (id: number) => api.post(`/platform/schools/${id}/activate`),

  users: {
    list: () => api.get("/platform/users"),
    create: (data: unknown) => api.post("/platform/users", data),
    update: (id: number, data: unknown) => api.patch(`/platform/users/${id}`, data),
    setPassword: (id: number, password: string) =>
      api.post(`/platform/users/${id}/password`, { password }),
    remove: (id: number) => api.delete(`/platform/users/${id}`),
  },

  tickets: {
    list: (params?: { status?: string; priority?: string; school_id?: number }) =>
      api.get("/platform/tickets", { params }),
    create: (data: unknown) => api.post("/platform/tickets", data),
    update: (id: number, data: unknown) => api.patch(`/platform/tickets/${id}`, data),
    remove: (id: number) => api.delete(`/platform/tickets/${id}`),
  },
}

/**
 * Speech-to-text (Faster-Whisper on the backend).
 *
 * The browser records a clip with MediaRecorder and posts it here; the
 * caller APPENDS the returned text to whatever the field already contained.
 */
export const sttApi = {
  transcribe: (blob: Blob, language?: string) => {
    const formData = new FormData()
    formData.append("file", blob, "speech.webm")
    if (language) formData.append("language", language)
    return api.post<{ text: string; language: string | null; duration: number; model: string }>(
      "/stt/transcribe",
      formData,
      {
        headers: { "Content-Type": "multipart/form-data" },
        // A long dictation on CPU can take a while to decode.
        timeout: 120_000,
      }
    )
  },
}

// Portal directory: every portal of the school and the logins that open it.
// Read-only by design - handing out logins stays in Staff Accounts (/staff).
export const portalsApi = {
  list: (params?: { school_id?: number }) => api.get("/portals/", { params }),
}

// Question Bank: the per-class pool of MCQ / short / long questions a
// teacher fills in, keyed by school + class + subject + chapter.
export const questionsApi = {
  list: (params?: {
    class_id?: number
    subject_id?: number
    chapter?: string
    question_type?: string
    difficulty?: string
    status?: string
    medium?: string
    search?: string
    skip?: number
    limit?: number
  }) => api.get("/questions/", { params }),
  /** Per-chapter ACTIVE counts - the pre-flight for the paper config screen. */
  availability: (classId: number, subjectId: number, medium?: string) =>
    api.get("/questions/availability", { params: { class_id: classId, subject_id: subjectId, medium } }),
  get: (id: number) => api.get(`/questions/${id}`),
  create: (data: unknown) => api.post("/questions/", data),
  update: (id: number, data: unknown) => api.patch(`/questions/${id}`, data),
  delete: (id: number) => api.delete(`/questions/${id}`),
}

// Papers: draw a random, chapter-balanced set out of the bank, then preview,
// edit, re-draw or delete it. Every write returns the whole paper.
export const papersApi = {
  list: (params?: { class_id?: number; subject_id?: number; medium?: string; skip?: number; limit?: number }) =>
    api.get("/papers/", { params }),
  get: (id: number) => api.get(`/papers/${id}`),
  generate: (data: unknown) => api.post("/papers/generate", data),
  update: (id: number, data: unknown) => api.patch(`/papers/${id}`, data),
  delete: (id: number) => api.delete(`/papers/${id}`),
  /** Drop one drawn question; the rest renumber themselves. */
  removeQuestion: (paperId: number, paperQuestionId: number) =>
    api.delete(`/papers/${paperId}/questions/${paperQuestionId}`),
  /** Swap one drawn question for another of the same chapter and type. */
  replaceQuestion: (paperId: number, paperQuestionId: number) =>
    api.post(`/papers/${paperId}/questions/${paperQuestionId}/replace`),
  /** Re-draw the whole paper under its original configuration. */
  regenerate: (paperId: number) => api.post(`/papers/${paperId}/regenerate`),
}

export function fileUrl(path: string | null | undefined) {
  if (!path) return null
  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
  return `${base.replace("/api/v1", "")}${path}`
}
