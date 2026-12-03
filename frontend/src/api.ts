const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000")
  .trim()
  .replace(/\/+$/, "");

export type Conversation = {
  conversation_id: number;
  status: string;
};

export type ChatResponse = {
  conversation_id: number;
  answer: string;
  outcome: "resolve" | "escalate";
  confidence: number;
  escalation_id: number | null;
  needs_verification: boolean;
};

export type HandoffAction = {
  tool_name: string;
  summary: string;
  timestamp: string;
};

export type HandoffSource = {
  document: string;
  section: string;
  snippet: string;
};

export type Handoff = {
  escalation_reason: string;
  decision_needed: string;
  customer: {
    id: number | null;
    verified: boolean;
    verification_method: string | null;
  };
  customer_issue: string;
  actions_taken: HandoffAction[];
  actions_not_taken: string[];
  sources: HandoffSource[];
  agent_confidence: number;
  recommended_next_step: string;
  open_questions: string[];
};

export type EscalationListItem = {
  id: number;
  status: string;
  escalation_reason: string;
  decision_needed: string;
  handoff: Handoff;
  created_at: string;
};

export type EscalationDetail = EscalationListItem & {
  conversation_id: number;
  transcript: Array<{
    role: string;
    content: string;
    created_at: string;
  }>;
  reviewer_decisions: Array<{
    decision: string;
    reason: string | null;
    edited_text: string | null;
    created_at: string;
  }>;
};

type RequestOptions = {
  method?: "GET" | "POST";
  body?: unknown;
  signal?: AbortSignal;
};

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: options.method ?? "GET",
      headers: options.body === undefined ? undefined : { "Content-Type": "application/json" },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new Error("The support server is waking up or unavailable. Please try again shortly.");
  }

  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      typeof payload === "object" &&
      payload !== null &&
      "detail" in payload &&
      typeof payload.detail === "string"
        ? payload.detail
        : `Request failed (${response.status}).`;
    throw new Error(detail);
  }
  return payload as T;
}

export const supportApi = {
  health: (signal?: AbortSignal) =>
    request<{ status: string; database: string }>("/health", { signal }),
  createConversation: () =>
    request<Conversation>("/conversations", { method: "POST", body: {} }),
  verify: (conversationId: number, email: string, orderNumber: string) =>
    request<{ verified: boolean; message: string }>("/verify", {
      method: "POST",
      body: {
        conversation_id: conversationId,
        email,
        order_number: orderNumber,
      },
    }),
  chat: (conversationId: number, message: string) =>
    request<ChatResponse>("/chat", {
      method: "POST",
      body: { conversation_id: conversationId, message },
    }),
  escalations: () => request<EscalationListItem[]>("/escalations"),
  escalation: (id: number) => request<EscalationDetail>(`/escalations/${id}`),
  decide: (
    id: number,
    decision: "approve" | "edit" | "reject",
    reason?: string,
    editedText?: string,
  ) =>
    request<{ escalation_id: number; decision_id: number; decision: string; status: string }>(
      `/escalations/${id}/decision`,
      {
        method: "POST",
        body: { decision, reason: reason || null, edited_text: editedText || null },
      },
    ),
};
