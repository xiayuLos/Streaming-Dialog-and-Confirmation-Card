// A small SSE client built on fetch instead of EventSource.
// EventSource cannot send a custom `last_seq` or be aborted cleanly, both of
// which the demo's reconnect behaviour depends on.

import type { AgentEvent } from "./types";

export type ConnectionStatus = "connected" | "connecting" | "disconnected";

export interface SseHandlers {
  onEvent: (event: AgentEvent) => void;
  onStatus: (status: ConnectionStatus) => void;
}

export class SseClient {
  private controller: AbortController | null = null;
  private stopped = true;
  private lastSeq = 0;

  constructor(private readonly handlers: SseHandlers) {}

  /** Open the stream. Replays every event with seq > lastSeq, then tails live. */
  async connect(sessionId: string, lastSeq: number): Promise<void> {
    this.stopped = false;
    this.lastSeq = lastSeq;
    this.controller = new AbortController();
    this.handlers.onStatus("connecting");

    const url = `/api/sse?session_id=${encodeURIComponent(sessionId)}&last_seq=${lastSeq}`;
    try {
      const response = await fetch(url, {
        signal: this.controller.signal,
        headers: { Accept: "text/event-stream" },
      });
      if (!response.ok || !response.body) {
        throw new Error(`SSE HTTP ${response.status}`);
      }
      this.handlers.onStatus("connected");
      await this.readStream(response.body);
      if (!this.stopped) {
        this.handlers.onStatus("disconnected");
      }
    } catch {
      // Abort (manual disconnect) lands here too; only report when unexpected.
      if (!this.stopped) {
        this.handlers.onStatus("disconnected");
      }
    }
  }

  disconnect(): void {
    this.stopped = true;
    this.controller?.abort();
    this.controller = null;
    this.handlers.onStatus("disconnected");
  }

  private async readStream(body: ReadableStream<Uint8Array>): Promise<void> {
    const reader = body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        return;
      }
      buffer += decoder.decode(value, { stream: true });
      let boundary = buffer.indexOf("\n\n");
      while (boundary >= 0) {
        this.handleFrame(buffer.slice(0, boundary));
        buffer = buffer.slice(boundary + 2);
        boundary = buffer.indexOf("\n\n");
      }
    }
  }

  private handleFrame(frame: string): void {
    const dataLines: string[] = [];
    for (const line of frame.split("\n")) {
      if (line.startsWith(":")) {
        continue; // keepalive comment
      }
      if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).replace(/^ /, ""));
      }
    }
    if (dataLines.length === 0) {
      return;
    }
    try {
      const event = JSON.parse(dataLines.join("\n")) as AgentEvent;
      if (event.seq > this.lastSeq) {
        this.lastSeq = event.seq;
        this.handlers.onEvent(event);
      }
    } catch {
      // Ignore malformed frames; the next replay will reconcile.
    }
  }
}
