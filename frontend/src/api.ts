// REST control plane calls. The SSE stream is the only source of agent events.

import type { ConfirmAction, HistoryResponse } from "./types";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // non-JSON error body; keep the status text
    }
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

function jsonInit(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export function sendMessage(
  sessionId: string,
  content: string,
): Promise<{ round_id: string }> {
  return request("/api/message", jsonInit("POST", { session_id: sessionId, content }));
}

export function respondConfirm(
  sessionId: string,
  roundId: string,
  action: ConfirmAction,
  prompt: string | null,
  failImage: boolean,
): Promise<{ ok: boolean }> {
  return request(
    "/api/confirm",
    jsonInit("POST", {
      session_id: sessionId,
      round_id: roundId,
      action,
      prompt,
      fail_image: failImage,
    }),
  );
}

export function cancelRound(sessionId: string): Promise<{ ok: boolean }> {
  return request("/api/cancel", jsonInit("POST", { session_id: sessionId }));
}

export function fetchHistory(sessionId: string): Promise<HistoryResponse> {
  return request(`/api/history?session_id=${encodeURIComponent(sessionId)}`);
}
