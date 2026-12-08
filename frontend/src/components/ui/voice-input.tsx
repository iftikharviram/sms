"use client"

import { useEffect, useRef, useState } from "react"
import { Loader2, Mic, Square, Undo2, X } from "lucide-react"
import { toast } from "sonner"
import { cn } from "@/lib/utils"
import { sttApi } from "@/lib/api"

/**
 * VoiceInput - speak into any text field instead of typing it.
 *
 * Drop it next to a textarea (or a single-line input) and pass the field's
 * current value plus its setter:
 *
 *   <VoiceInput value={form.description} onChange={(v) => setForm({ ...form, description: v })}
 *               label="homework instructions" />
 *
 * Flow: Start recording -> Stop recording -> processing indicator ->
 * the recognized text is APPENDED to whatever was already in the field
 * (never overwritten) -> the inserted text is shown in a chip with Undo,
 * and the field itself stays fully editable as always.
 *
 * `variant="compact"` renders an icon-only button for tight spots such as
 * table cells; feedback then comes through toasts instead of the chip.
 */

type Status = "idle" | "recording" | "processing"

interface VoiceInputProps {
  /** Current text of the target field - the transcript is appended to it. */
  value: string
  /** Receives the full new value (existing text + appended transcript). */
  onChange: (next: string) => void
  /** What is being dictated, e.g. "homework instructions" - used in labels/toasts. */
  label?: string
  /** BCP-47 code to pin (e.g. "en"). Omitted = auto-detect each clip. */
  language?: string
  /** "full" shows status text + an undoable transcript chip; "compact" is icon-only. */
  variant?: "full" | "compact"
  /** Safety net: the recording auto-stops after this many seconds. */
  maxSeconds?: number
  className?: string
}

const MIME_CANDIDATES = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/ogg;codecs=opus",
  "audio/ogg",
]

/** Append, never overwrite: new paragraph for multi-line boxes, space for one-liners. */
export function appendTranscript(existing: string, addition: string): string {
  if (!existing) return addition
  if (/\s$/.test(existing)) return existing + addition
  return existing.includes("\n") ? `${existing}\n${addition}` : `${existing} ${addition}`
}

function clock(seconds: number): string {
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return `${m}:${String(s).padStart(2, "0")}`
}

function shortToast(text: string, max = 70): string {
  return text.length > max ? `${text.slice(0, max)}…` : text
}

export function VoiceInput({
  value,
  onChange,
  label = "this field",
  language,
  variant = "full",
  maxSeconds = 120,
  className,
}: VoiceInputProps) {
  const [status, setStatus] = useState<Status>("idle")
  const [elapsed, setElapsed] = useState(0)
  const [preview, setPreview] = useState<{ before: string; after: string } | null>(null)

  // The recorder's callbacks fire long after the render that started them,
  // so the latest props live in refs (synced after each render).
  const valueRef = useRef(value)
  const onChangeRef = useRef(onChange)
  const statusRef = useRef<Status>("idle")
  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const timerRef = useRef<number | null>(null)
  const elapsedRef = useRef(0)
  const startingRef = useRef(false)

  useEffect(() => {
    valueRef.current = value
    onChangeRef.current = onChange
    statusRef.current = status
  })

  const clearTimer = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current)
      timerRef.current = null
    }
  }

  const releaseMic = () => {
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
  }

  useEffect(() => {
    return () => {
      clearTimer()
      releaseMic()
      if (recorderRef.current && recorderRef.current.state !== "inactive") {
        try {
          recorderRef.current.stop()
        } catch {
          /* already stopped */
        }
      }
    }
  }, [])

  const finish = async (mimeType: string) => {
    releaseMic()
    const chunks = chunksRef.current
    chunksRef.current = []
    if (chunks.length === 0) {
      setStatus("idle")
      toast.error("No audio was captured - please try again")
      return
    }
    const blob = new Blob(chunks, { type: mimeType || "audio/webm" })
    if (blob.size < 512) {
      setStatus("idle")
      toast.error("That recording was too short - hold the button and speak")
      return
    }

    setStatus("processing")
    try {
      const res = await sttApi.transcribe(blob, language)
      const text = (res.data.text || "").trim()
      if (!text) {
        toast.error(`I couldn't catch that - please speak ${label} again`)
        return
      }
      const before = valueRef.current
      const after = appendTranscript(before, text)
      onChangeRef.current(after)
      setPreview({ before, after })
      if (variant === "compact") {
        toast.success(`Added to ${label}: "${shortToast(text)}"`)
      }
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      toast.error(detail || "Couldn't reach the transcription service - please try again")
    } finally {
      setStatus("idle")
    }
  }

  const stopRecording = () => {
    const rec = recorderRef.current
    // Recording is over: release the double-click guard. From here the
    // statusRef (processing -> idle) decides when a new take can start.
    startingRef.current = false
    clearTimer()
    if (!rec || rec.state === "inactive") {
      setStatus("idle")
      return
    }
    const mimeType = rec.mimeType || "audio/webm"
    rec.onstop = () => {
      recorderRef.current = null
      void finish(mimeType)
    }
    rec.stop()
  }

  const startRecording = async () => {
    if (startingRef.current || statusRef.current !== "idle") return
    startingRef.current = true
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      startingRef.current = false
      toast.error("Microphone capture is not supported in this browser")
      return
    }
    if (typeof MediaRecorder === "undefined") {
      startingRef.current = false
      toast.error("This browser cannot record audio")
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      streamRef.current = stream
      const preferred = MIME_CANDIDATES.find((type) => MediaRecorder.isTypeSupported(type))
      const rec = preferred ? new MediaRecorder(stream, { mimeType: preferred }) : new MediaRecorder(stream)
      chunksRef.current = []
      rec.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data)
      }
      rec.start(250)
      recorderRef.current = rec
      elapsedRef.current = 0
      setElapsed(0)
      setPreview(null)
      setStatus("recording")
      timerRef.current = window.setInterval(() => {
        elapsedRef.current += 1
        setElapsed(elapsedRef.current)
        if (elapsedRef.current >= maxSeconds) stopRecording()
      }, 1000)
    } catch {
      startingRef.current = false
      toast.error("Microphone access was denied - allow the mic and try again")
    }
  }

  const undo = () => {
    if (!preview) return
    onChangeRef.current(preview.before)
    setPreview(null)
  }

  const recording = status === "recording"
  const processing = status === "processing"

  const button = (
    <button
      type="button"
      onClick={recording ? stopRecording : startRecording}
      disabled={processing}
      aria-label={recording ? `Stop voice input for ${label}` : `Start voice input for ${label}`}
      title={recording ? "Stop and transcribe" : `Speak ${label}`}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-lg text-xs font-medium transition-colors cursor-pointer disabled:opacity-60 disabled:cursor-wait",
        variant === "compact" ? "w-7 h-7 p-0" : "px-2.5 py-1.5",
        processing && "bg-gray-400 text-white",
        recording && "bg-red-600 text-white hover:bg-red-700",
        !processing && !recording && "bg-[var(--pane-accent,#2563eb)] text-white hover:bg-[var(--pane-accent-dark,#1d4ed8)]"
      )}
    >
      {processing ? (
        <Loader2 className="w-3.5 h-3.5 animate-spin" />
      ) : recording ? (
        <Square className="w-3 h-3 fill-current" />
      ) : (
        <Mic className="w-3.5 h-3.5" />
      )}
      {variant === "full" && (
        <span>
          {processing ? "Transcribing…" : recording ? `Stop ${clock(elapsed)}` : "Speak"}
        </span>
      )}
    </button>
  )

  if (variant === "compact") {
    return (
      <span className={cn("inline-flex items-center align-middle", className)}>{button}</span>
    )
  }

  return (
    <div className={cn("flex flex-wrap items-center gap-2", className)}>
      {button}
      {recording && (
        <span className="text-xs text-red-600 font-medium animate-pulse">
          Listening… press Stop when you&apos;re finished
        </span>
      )}
      {processing && <span className="text-xs text-gray-500">Turning your speech into text…</span>}
      {preview && (
        <span className="inline-flex max-w-full items-center gap-1.5 rounded-lg border border-[var(--pane-border,#e5e7eb)] bg-[var(--pane-head,#f9fafb)] px-2 py-1 text-xs text-gray-700">
          <span className="truncate">Added: &ldquo;{preview.after.slice(preview.before.length)}&rdquo;</span>
          <button
            type="button"
            onClick={undo}
            aria-label="Undo inserted text"
            className="shrink-0 rounded p-0.5 text-gray-500 hover:bg-white hover:text-gray-800 cursor-pointer"
          >
            <Undo2 className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setPreview(null)}
            aria-label="Dismiss"
            className="shrink-0 rounded p-0.5 text-gray-500 hover:bg-white hover:text-gray-800 cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </span>
      )}
    </div>
  )
}
