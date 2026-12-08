import api from "./api"

export interface AITable {
  title?: string
  columns: string[]
  rows: (string | number | null)[][]
}

export interface AIChartSeries {
  name: string
  values: number[]
}

export interface AIChart {
  type: "bar" | "line" | "pie"
  title?: string
  labels: string[]
  series: AIChartSeries[]
}

export interface AIChatMessage {
  role: "user" | "assistant"
  content: string
}

export interface AIChatResponse {
  conversation_id: string
  answer: string
  transcript?: string | null
  table?: AITable | null
  chart?: AIChart | null
  tools_used: string[]
  blocked: boolean
  model: string
  duration_ms: number
  created_at: string
}

export interface AISuggestion {
  label: string
  prompt: string
}

export interface AICapabilities {
  enabled: boolean
  model: string
  suggestions: AISuggestion[]
  allowed_tools: string[]
  read_only: boolean
  voice_input_supported: boolean
}

export const aiApi = {
  capabilities: () => api.get<AICapabilities>("/ai/capabilities"),
  chat: (data: { message: string; conversation_id?: string | null; history?: AIChatMessage[] }) =>
    api.post<AIChatResponse>("/ai/chat", data),
  voice: (file: File, conversationId?: string | null) => {
    const formData = new FormData()
    formData.append("file", file)
    const params = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : ""
    return api.post<AIChatResponse>(`/ai/voice${params}`, formData, {
      headers: { "Content-Type": "multipart/form-data" },
      timeout: 120_000,
    })
  },
}

export const AI_EVENT_OPEN = "sms-ai-assistant:open"

/** Ask the floating assistant to open (used by sidebar / shortcuts). */
export function openAiAssistant() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(AI_EVENT_OPEN))
  }
}

export function canUseAssistant(user: {
  is_superuser?: boolean
  role?: { permissions?: { codename: string }[] } | null
} | null): boolean {
  if (!user) return false
  if (user.is_superuser) return true
  return !!user.role?.permissions?.some((p) => p.codename === "use_ai_assistant")
}
