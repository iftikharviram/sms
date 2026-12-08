"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import {
  Bot,
  Loader2,
  Mic,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  User,
  Volume2,
  VolumeX,
  X,
} from "lucide-react"
import { toast } from "sonner"
import { useAuth } from "@/lib/auth"
import {
  AI_EVENT_OPEN,
  aiApi,
  canUseAssistant,
  type AIChart,
  type AIChatMessage,
  type AITable,
} from "@/lib/ai"
import { apiErrorMessage, cn } from "@/lib/utils"
import { AiChartView, AiTable } from "./ai-widgets"

interface UiMessage {
  id: string
  role: "user" | "assistant"
  content: string
  transcript?: string | null
  table?: AITable | null
  chart?: AIChart | null
  toolsUsed?: string[]
  blocked?: boolean
  error?: boolean
}

const HISTORY_LIMIT = 10
const PLACEHOLDER = "Ask about attendance, fees, students, income & expenses…"

function pickMimeType(): string | undefined {
  if (typeof MediaRecorder === "undefined") return undefined
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]
  return candidates.find((type) => MediaRecorder.isTypeSupported?.(type))
}

function newId() {
  return Math.random().toString(36).slice(2) + Date.now().toString(36)
}

export function AiAssistant() {
  const { user } = useAuth()
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState<UiMessage[]>([])
  const [input, setInput] = useState("")
  const [sending, setSending] = useState(false)
  const [recording, setRecording] = useState(false)
  const [speakingId, setSpeakingId] = useState<string | null>(null)
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [suggestions, setSuggestions] = useState<{ label: string; prompt: string }[]>([])

  const scrollRef = useRef<HTMLDivElement | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const busyRef = useRef(false)

  const allowed = canUseAssistant(user)

  useEffect(() => {
    const onOpen = () => setOpen(true)
    window.addEventListener(AI_EVENT_OPEN, onOpen)
    return () => window.removeEventListener(AI_EVENT_OPEN, onOpen)
  }, [])

  useEffect(() => {
    if (!open || !allowed) return
    aiApi
      .capabilities()
      .then((res) => setSuggestions(res.data.suggestions || []))
      .catch(() => setSuggestions([]))
  }, [open, allowed])

  useEffect(() => {
    const el = scrollRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages, sending])

  useEffect(() => () => window.speechSynthesis?.cancel(), [])

  const historyPayload = useCallback((): AIChatMessage[] => {
    return messages
      .filter((m) => !m.error)
      .slice(-HISTORY_LIMIT)
      .map((m) => ({ role: m.role, content: m.content.slice(0, 2000) }))
  }, [messages])

  const speak = useCallback((message: UiMessage) => {
    if (typeof window === "undefined" || !window.speechSynthesis) {
      toast.info("Text-to-speech is not supported in this browser.")
      return
    }
    if (speakingId === message.id) {
      window.speechSynthesis.cancel()
      setSpeakingId(null)
      return
    }
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(message.content)
    utterance.rate = 1.02
    utterance.onend = () => setSpeakingId(null)
    utterance.onerror = () => setSpeakingId(null)
    setSpeakingId(message.id)
    window.speechSynthesis.speak(utterance)
  }, [speakingId])

  const sendQuestion = useCallback(
    async (question: string) => {
      const text = question.trim()
      if (!text || busyRef.current) return
      busyRef.current = true
      setSending(true)
      setInput("")
      const userMessage: UiMessage = { id: newId(), role: "user", content: text }
      setMessages((prev) => [...prev, userMessage])

      try {
        const res = await aiApi.chat({
          message: text,
          conversation_id: conversationId,
          history: historyPayload(),
        })
        const data = res.data
        if (data.conversation_id && !conversationId) setConversationId(data.conversation_id)
        setMessages((prev) => [
          ...prev,
          {
            id: newId(),
            role: "assistant",
            content: data.answer,
            table: data.table,
            chart: data.chart,
            toolsUsed: data.tools_used,
            blocked: data.blocked,
          },
        ])
      } catch (err) {
        toast.error(apiErrorMessage(err, "I couldn't answer that. Please try again."))
        setMessages((prev) => [
          ...prev,
          {
            id: newId(),
            role: "assistant",
            content: apiErrorMessage(err, "I couldn't answer that. Please try again."),
            error: true,
          },
        ])
      } finally {
        setSending(false)
        busyRef.current = false
      }
    },
    [conversationId, historyPayload]
  )

  const sendVoice = useCallback(
    async (blob: Blob) => {
      if (busyRef.current) return
      busyRef.current = true
      setSending(true)
      try {
        const ext = (blob.type.split("/")[1] || "webm").split(";")[0]
        const file = new File([blob], `question.${ext}`, { type: blob.type || "audio/webm" })
        const res = await aiApi.voice(file, conversationId)
        const data = res.data
        if (data.conversation_id && !conversationId) setConversationId(data.conversation_id)
        setMessages((prev) => [
          ...prev,
          { id: newId(), role: "user", content: data.transcript || "🎤 Voice question" },
          {
            id: newId(),
            role: "assistant",
            content: data.answer,
            table: data.table,
            chart: data.chart,
            toolsUsed: data.tools_used,
            blocked: data.blocked,
          },
        ])
      } catch (err) {
        toast.error(apiErrorMessage(err, "I couldn't process that recording. Please try again or type instead."))
      } finally {
        setSending(false)
        busyRef.current = false
      }
    },
    [conversationId]
  )

  const startRecording = useCallback(async () => {
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      toast.error("Voice input isn't supported in this browser. Please type your question.")
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mimeType = pickMimeType()
      const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined)
      chunksRef.current = []
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data)
      }
      recorder.onstop = () => {
        stream.getTracks().forEach((track) => track.stop())
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" })
        if (blob.size > 0) void sendVoice(blob)
        else toast.error("That recording was empty. Please try again.")
      }
      recorder.start()
      recorderRef.current = recorder
      setRecording(true)
    } catch {
      toast.error("Microphone access was denied. Allow the microphone and try again.")
    }
  }, [sendVoice])

  const stopRecording = useCallback(() => {
    recorderRef.current?.stop()
    setRecording(false)
  }, [])

  if (!allowed) return null

  const disabled = sending || recording

  return (
    <>
      {/* Floating launcher — hidden while the panel is open so it never
          covers the chat input; close via the header ✕ instead */}
      {!open && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="fixed bottom-5 right-5 z-[60] inline-flex items-center gap-2 rounded-full bg-blue-600 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-blue-600/30 transition hover:bg-blue-700 cursor-pointer"
          aria-label="Open AI assistant"
        >
          <Sparkles className="w-5 h-5" />
          <span className="hidden sm:inline">Ask AI</span>
        </button>
      )}

      {/* Chat panel */}
      <div
        className={cn(
          "fixed top-0 right-0 z-[55] h-full w-full sm:w-[560px] lg:w-[71vw] xl:w-[76vw] 2xl:w-[82vw] max-w-[1500px] bg-white border-l border-gray-200 shadow-2xl flex flex-col transform transition-transform duration-200",
          open ? "translate-x-0" : "translate-x-full"
        )}
        aria-hidden={!open}
      >
        <div className="px-4 py-3 bg-gradient-to-r from-blue-700 to-blue-600 text-white flex items-start justify-between gap-2 shrink-0">
          <div className="flex items-start gap-2 min-w-0">
            <Sparkles className="w-5 h-5 mt-0.5 shrink-0" />
            <div className="min-w-0">
              <p className="font-semibold leading-tight">School AI Assistant</p>
              <p className="text-[11px] text-blue-100 flex items-center gap-1 mt-0.5">
                <ShieldCheck className="w-3.5 h-3.5" /> Read-only · answers from your school data
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="p-1 rounded-lg hover:bg-white/15 cursor-pointer shrink-0"
            aria-label="Close assistant"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div ref={scrollRef} className="flex-1 min-h-0 overflow-y-auto px-4 py-4 space-y-3 bg-gray-50">
          {messages.length === 0 && (
            <div className="space-y-3">
              <div className="rounded-xl bg-white border border-gray-200 p-4 text-sm text-gray-700">
                <p className="font-medium mb-1">Hi{user ? `, ${user.username}` : ""}!</p>
                <p className="text-gray-600 leading-relaxed">
                  Ask me anything about this school&apos;s attendance, students, fees or finances.
                  I can only read data — I can&apos;t change anything.
                </p>
              </div>
              {suggestions.length > 0 && (
                <div className="space-y-2">
                  <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">Try asking</p>
                  <div className="flex flex-wrap gap-2">
                    {suggestions.map((s) => (
                      <button
                        key={s.prompt}
                        type="button"
                        onClick={() => void sendQuestion(s.prompt)}
                        className="rounded-full border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-100 cursor-pointer"
                      >
                        {s.label}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {messages.map((message) => (
            <div key={message.id} className={cn("flex", message.role === "user" ? "justify-end" : "justify-start")}>
              <div
                className={cn(
                  "max-w-[92%] rounded-2xl px-3.5 py-2.5 text-sm shadow-sm",
                  message.role === "user"
                    ? "bg-blue-600 text-white rounded-br-md"
                    : message.error
                      ? "bg-red-50 text-red-800 border border-red-200 rounded-bl-md"
                      : "bg-white text-gray-800 border border-gray-200 rounded-bl-md"
                )}
              >
                <div className="flex items-start gap-2">
                  {message.role === "assistant" && !message.error && (
                    <Bot className="w-4 h-4 mt-0.5 text-blue-600 shrink-0" />
                  )}
                  {message.role === "user" && <User className="w-4 h-4 mt-0.5 text-blue-100 shrink-0" />}
                  <div className="min-w-0 flex-1">
                    <p className="whitespace-pre-wrap break-words leading-relaxed">{message.content}</p>

                    {message.role === "assistant" && message.table && <AiTable table={message.table} />}
                    {message.role === "assistant" && message.chart && <AiChartView chart={message.chart} />}

                    {message.role === "assistant" && !message.error && (
                      <div className="mt-2 flex items-center justify-between gap-2 text-[11px] text-gray-400">
                        <span>
                          {message.toolsUsed?.length
                            ? `Data: ${message.toolsUsed.map((t) => t.replace(/_/g, " ")).join(", ")}`
                            : "No live data used"}
                        </span>
                        <button
                          type="button"
                          onClick={() => speak(message)}
                          className="inline-flex items-center gap-1 hover:text-blue-600 cursor-pointer"
                          aria-label={speakingId === message.id ? "Stop reading" : "Read aloud"}
                        >
                          {speakingId === message.id ? <VolumeX className="w-3.5 h-3.5" /> : <Volume2 className="w-3.5 h-3.5" />}
                          {speakingId === message.id ? "Stop" : "Listen"}
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          ))}

          {sending && (
            <div className="flex justify-start">
              <div className="rounded-2xl rounded-bl-md bg-white border border-gray-200 px-3.5 py-2.5 text-sm text-gray-500 flex items-center gap-2 shadow-sm">
                <Loader2 className="w-4 h-4 animate-spin text-blue-600" />
                {recording ? "Recording…" : "Checking school data…"}
              </div>
            </div>
          )}
        </div>

        <div className="border-t border-gray-200 bg-white p-3 shrink-0">
          <div className="flex items-end gap-2">
            <button
              type="button"
              onClick={() => (recording ? stopRecording() : void startRecording())}
              disabled={sending}
              className={cn(
                "shrink-0 rounded-lg p-2.5 border transition cursor-pointer",
                recording
                  ? "bg-red-600 text-white border-red-600 animate-pulse"
                  : "bg-white text-gray-600 border-gray-300 hover:bg-gray-50 disabled:opacity-50"
              )}
              aria-label={recording ? "Stop recording" : "Ask with voice"}
              title={recording ? "Stop & send recording" : "Ask with your voice"}
            >
              {recording ? <Square className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
            </button>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault()
                  void sendQuestion(input)
                }
              }}
              rows={1}
              placeholder={recording ? "Listening… release to send" : PLACEHOLDER}
              className="flex-1 resize-none rounded-lg border border-gray-300 px-3 py-2.5 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 max-h-28"
            />
            <button
              type="button"
              onClick={() => void sendQuestion(input)}
              disabled={disabled || !input.trim()}
              className="shrink-0 rounded-lg bg-blue-600 p-2.5 text-white hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
              aria-label="Send question"
            >
              <Send className="w-4 h-4" />
            </button>
          </div>
          <p className="mt-1.5 text-[10px] text-gray-400 text-center">
            Read-only assistant · Enter to send · Shift+Enter for a new line
          </p>
        </div>
      </div>
    </>
  )
}
