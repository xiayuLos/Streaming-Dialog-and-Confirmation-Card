// Wire types mirroring backend/app/events.py. Every event shares the envelope.

export type RoundEndReason = "completed" | "cancelled" | "rejected" | "error";
export type ConfirmAction = "approve" | "modify" | "reject";

interface BaseEvent {
  seq: number;
  ts: number;
  round_id: string;
}

export type AgentEvent =
  | (BaseEvent & { type: "user_message"; content: string })
  | (BaseEvent & { type: "tool_start"; tool: string })
  | (BaseEvent & {
      type: "tool_end";
      tool: string;
      ok: boolean;
      result?: unknown;
      error?: string;
    })
  | (BaseEvent & { type: "confirm_request"; prompt: string })
  | (BaseEvent & {
      type: "confirm_response";
      action: ConfirmAction;
      prompt?: string | null;
    })
  | (BaseEvent & { type: "text_delta"; delta: string })
  | (BaseEvent & {
      type: "round_end";
      reason: RoundEndReason;
      final_text?: string;
      error?: string;
    });

export interface HistoryResponse {
  session_id: string;
  last_seq: number;
  events: AgentEvent[];
}
