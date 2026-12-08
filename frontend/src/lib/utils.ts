import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/**
 * Pakistan wall-clock time is the school's clock, so it is the clock the whole
 * UI speaks: a receipt, an attendance log or a "last updated" stamp must read
 * the same in Karachi as on a device set to any other zone. Every date/time
 * helper below pins `Asia/Karachi` for that reason.
 */
const PK_TZ = "Asia/Karachi"

/** Date as DD/MM/YYYY - `05/12/2026`. */
export function formatDate(date: string | Date | null | undefined) {
  if (!date) return ""
  return new Date(date).toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    timeZone: PK_TZ,
  })
}

/** Today (or a day offset from it) as a YYYY-MM-DD string for date inputs. */
export function todayIso(offsetDays = 0) {
  // Built from Pakistan's calendar rather than the device's, so the date an
  // <input type="date"> pre-fills agrees with formatDate() above.
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: PK_TZ,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date())
  const part = (t: string) => Number(parts.find((p) => p.type === t)?.value ?? 0)
  const shifted = new Date(Date.UTC(part("year"), part("month") - 1, part("day")) + offsetDays * 86400000)
  return shifted.toISOString().slice(0, 10)
}

/** Clock part of a timestamp - the front desk logs events by time of day. 12-hour, Pakistan time. */
export function formatTime(value: string | Date | null | undefined) {
  if (!value) return ""
  return new Date(value).toLocaleTimeString("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
    timeZone: PK_TZ,
  })
}

/** Both halves in one stamp - `05/12/2026, 02:30 PM`. For audit trails, "last updated", logs. */
export function formatDateTime(value: string | Date | null | undefined) {
  if (!value) return ""
  return `${formatDate(value)}, ${formatTime(value)}`
}

export function formatCurrency(amount: number | null | undefined) {
  if (amount == null) return "Rs. 0"
  return new Intl.NumberFormat("en-PK", {
    style: "currency",
    currency: "PKR",
    maximumFractionDigits: 0,
  }).format(amount)
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export function apiErrorMessage(err: unknown, fallback: string) {
  if (err && typeof err === "object" && "response" in err) {
    const detail = (err as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
    // FastAPI sends `detail` as a string for hand-raised HTTPExceptions, but
    // as an ARRAY of {loc, msg, type} objects for pydantic validation errors
    // (422). Returning that array verbatim handed React an array of objects
    // to render as a text child, which throws rather than displaying. Flatten
    // it to the messages instead.
    if (Array.isArray(detail)) {
      const msgs = detail
        .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : ""))
        .filter(Boolean)
      if (msgs.length) return msgs.join("; ")
    } else if (typeof detail === "string" && detail) {
      return detail
    }
  }
  if (err instanceof Error && err.message) return err.message
  return fallback
}

/**
 * Reference for a counter payment, pre-filled into the Record Payment dialog.
 *
 * It is editable - a real bank reference can overwrite it - but it is never
 * blank, because `uq_fee_payment_transaction_school` is unique on
 * (school_id, transaction_id) for every NON-NULL value and Postgres treats
 * '' as non-NULL. Two payments saved with an empty Transaction ID therefore
 * collided and surfaced as a 409. The random tail keeps two payments within
 * the same second apart.
 */
export function generateTransactionId() {
  const d = new Date()
  const p = (n: number) => String(n).padStart(2, "0")
  const stamp = `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`
  const tail = Math.random().toString(36).slice(2, 8).toUpperCase()
  return `TXN-${stamp}-${tail}`
}
