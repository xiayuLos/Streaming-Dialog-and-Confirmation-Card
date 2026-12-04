// Pure event reducer. The same function folds a full history replay and a live
// SSE stream into identical UI state, which is what makes refresh and reconnect
// lossless.

import type { AgentEvent } from "./types";

export type ToolStatus = "running" | "done" | "error" | "cancelled";

export interface ToolBlock {
  kind: "tool";
  tool: string;
  status: ToolStatus;
  result?: unknown;
  error?: string;
}

export interface TextBlock {
  kind: "text";
  text: string;
}

export interface ConfirmBlock {
  kind: "confirm";
  prompt: string;
  status: "pending" | "approved" | "modified" | "rejected";
  finalPrompt?: string;
}

export interface ImageBlock {
  kind: "image";
  url: string;
  prompt: string;
}

export interface NoticeBlock {
  kind: "notice";
  text: string;
}

export type Block = ToolBlock | TextBlock | ConfirmBlock | ImageBlock | NoticeBlock;

export type RoundStatus = "running" | "completed" | "cancelled" | "rejected" | "error";

export interface RoundView {
  roundId: string;
  userText: string;
  blocks: Block[];
  status: RoundStatus;
  endedReason?: string;
}

export interface UIState {
  lastSeq: number;
  rounds: RoundView[];
  activeRoundId: string | null;
}

export function initialState(): UIState {
  return { lastSeq: 0, rounds: [], activeRoundId: null };
}

function findRound(state: UIState, roundId: string): RoundView {
  let round = state.rounds.find((candidate) => candidate.roundId === roundId);
  if (!round) {
    round = { roundId, userText: "", blocks: [], status: "running" };
    state.rounds.push(round);
  }
  return round;
}

function lastConfirmBlock(round: RoundView): ConfirmBlock | undefined {
  for (let index = round.blocks.length - 1; index >= 0; index -= 1) {
    const block = round.blocks[index];
    if (block.kind === "confirm" && block.status === "pending") {
      return block;
    }
  }
  return undefined;
}

function lastToolBlock(round: RoundView, tool: string): ToolBlock | undefined {
  for (let index = round.blocks.length - 1; index >= 0; index -= 1) {
    const block = round.blocks[index];
    if (block.kind === "tool" && block.tool === tool && block.status === "running") {
      return block;
    }
  }
  return undefined;
}

/**
 * Apply one event to ``state`` in place.
 * Returns false when the event was already applied (seq <= last applied seq),
 * which is how replays avoid duplicating content on reconnect.
 */
export function applyEvent(state: UIState, event: AgentEvent): boolean {
  if (event.seq <= state.lastSeq) {
    return false;
  }
  state.lastSeq = event.seq;

  if (event.type === "user_message") {
    const round = findRound(state, event.round_id);
    round.userText = event.content;
    round.status = "running";
    round.endedReason = undefined;
    state.activeRoundId = event.round_id;
    return true;
  }

  const round = findRound(state, event.round_id);

  switch (event.type) {
    case "tool_start": {
      round.blocks.push({ kind: "tool", tool: event.tool, status: "running" });
      break;
    }
    case "tool_end": {
      const toolBlock = lastToolBlock(round, event.tool);
      if (toolBlock) {
        toolBlock.status = event.ok
          ? "done"
          : event.error === "cancelled"
            ? "cancelled"
            : "error";
        toolBlock.result = event.result;
        toolBlock.error = event.error;
      }
      if (event.tool === "generate_image" && event.ok) {
        const result = event.result as
          | { image_url?: string; prompt?: string }
          | undefined;
        if (result?.image_url) {
          round.blocks.push({
            kind: "image",
            url: result.image_url,
            prompt: result.prompt ?? "",
          });
        }
      }
      break;
    }
    case "confirm_request": {
      round.blocks.push({ kind: "confirm", prompt: event.prompt, status: "pending" });
      break;
    }
    case "confirm_response": {
      const confirmBlock = lastConfirmBlock(round);
      if (confirmBlock) {
        confirmBlock.status =
          event.action === "approve"
            ? "approved"
            : event.action === "modify"
              ? "modified"
              : "rejected";
        confirmBlock.finalPrompt = event.prompt ?? undefined;
      }
      break;
    }
    case "text_delta": {
      const last = round.blocks[round.blocks.length - 1];
      if (last && last.kind === "text") {
        last.text += event.delta;
      } else {
        round.blocks.push({ kind: "text", text: event.delta });
      }
      break;
    }
    case "round_end": {
      round.status = event.reason;
      round.endedReason = event.reason;
      for (const block of round.blocks) {
        if (block.kind === "tool" && block.status === "running") {
          block.status = "cancelled";
        }
      }
      if (state.activeRoundId === event.round_id) {
        state.activeRoundId = null;
      }
      break;
    }
  }
  return true;
}

export function applyEvents(state: UIState, events: AgentEvent[]): UIState {
  for (const event of events) {
    applyEvent(state, event);
  }
  return state;
}
