import "./style.css";
import type { AgentEvent } from "./types";
import type { Block, ConfirmBlock, RoundView, ToolStatus, UIState } from "./reducer";
import { applyEvent, applyEvents, initialState } from "./reducer";
import { SseClient, type ConnectionStatus } from "./sse";
import {
  ApiError,
  cancelRound,
  fetchHistory,
  respondConfirm,
  sendMessage,
} from "./api";

const SESSION_KEY = "streaming-dialog.session-id";
const RECONNECT_DELAY_MS = 3000;

function getSessionId(): string {
  const existing = localStorage.getItem(SESSION_KEY);
  if (existing) {
    return existing;
  }
  const id =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `s-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  localStorage.setItem(SESSION_KEY, id);
  return id;
}

const sessionId = getSessionId();
const state: UIState = initialState();
let failNextImage = false;
let connection: ConnectionStatus = "disconnected";
let renderQueued = false;
let reconnectTimer: number | null = null;

const app = document.getElementById("app");
if (!app) {
  throw new Error("missing #app element");
}

app.innerHTML = `
  <header class="topbar">
    <h1>流式对话与确认卡片演示</h1>
    <span id="conn" class="conn disconnected">未连接</span>
  </header>
  <main class="layout">
    <section class="chat">
      <div id="timeline" class="timeline"></div>
      <form id="composer" class="composer">
        <textarea id="input" rows="2" placeholder="输入消息，回车发送，Shift+回车换行。"></textarea>
        <div class="composer-actions">
          <button type="submit">发送</button>
          <button type="button" id="cancel" class="secondary" disabled>取消</button>
        </div>
      </form>
    </section>
    <aside class="debug">
      <h2>调试面板</h2>
      <button type="button" id="disconnect">断开连接</button>
      <label class="toggle"><input type="checkbox" id="fail-image" /> 下一次生图失败</label>
      <button type="button" id="send-again" class="secondary">再发一次（运行中）</button>
      <p class="hint">点击“断开连接”会主动关闭 SSE，${RECONNECT_DELAY_MS / 1000} 秒后按最后的序号自动重连。</p>
      <div id="toast" class="toast" hidden></div>
    </aside>
  </main>
`;

const timelineEl = document.getElementById("timeline") as HTMLElement;
const composerEl = document.getElementById("composer") as HTMLFormElement;
const inputEl = document.getElementById("input") as HTMLTextAreaElement;
const cancelBtn = document.getElementById("cancel") as HTMLButtonElement;
const connEl = document.getElementById("conn") as HTMLElement;
const toastEl = document.getElementById("toast") as HTMLElement;
const failImageEl = document.getElementById("fail-image") as HTMLInputElement;
const disconnectBtn = document.getElementById("disconnect") as HTMLButtonElement;
const sendAgainBtn = document.getElementById("send-again") as HTMLButtonElement;

// --- rendering --------------------------------------------------------------
function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function connectionLabel(status: ConnectionStatus): string {
  if (status === "connected") {
    return "已连接";
  }
  if (status === "connecting") {
    return "连接中";
  }
  return "未连接";
}

function toolStatusLabel(status: ToolStatus): string {
  switch (status) {
    case "running":
      return "运行中";
    case "done":
      return "已完成";
    case "error":
      return "失败";
    case "cancelled":
      return "已取消";
  }
}

function confirmStatusLabel(status: ConfirmBlock["status"]): string {
  switch (status) {
    case "pending":
      return "待处理";
    case "approved":
      return "已通过";
    case "modified":
      return "修改后通过";
    case "rejected":
      return "已拒绝";
  }
}

function roundReasonLabel(reason: string): string {
  switch (reason) {
    case "completed":
      return "已完成";
    case "cancelled":
      return "已取消";
    case "rejected":
      return "已拒绝";
    case "error":
      return "出错";
    default:
      return reason;
  }
}

function errorLabel(error: string): string {
  if (error === "cancelled") {
    return "已取消";
  }
  if (error === "image generation failed") {
    return "图片生成失败";
  }
  return error;
}

function renderTool(block: Extract<Block, { kind: "tool" }>): string {
  const label = block.tool === "search" ? "正在检索资料" : "正在生成图片";
  let detail = "";
  if (block.tool === "search" && block.status === "done" && Array.isArray(block.result)) {
    const results = block.result as Array<{ title?: string; url?: string }>;
    detail = `<ul class="search-results">${results
      .map(
        (item) =>
          `<li><a href="${escapeHtml(item.url ?? "#")}" target="_blank" rel="noreferrer">${escapeHtml(
            item.title ?? item.url ?? "",
          )}</a></li>`,
      )
      .join("")}</ul>`;
  }
  if (block.status === "error" && block.error) {
    detail = `<div class="error-text">${escapeHtml(errorLabel(block.error))}</div>`;
  }
  return `<div class="tool ${block.status}">
    <span class="tool-name">${label}</span>
    <span class="tool-status">${escapeHtml(toolStatusLabel(block.status))}</span>
    ${detail}
  </div>`;
}

function renderConfirm(round: RoundView, block: ConfirmBlock): string {
  const pending = block.status === "pending";
  const disabled = pending ? "" : "disabled";
  const statusLabel = pending
    ? "等待你的决定"
    : `决定：${confirmStatusLabel(block.status)}`;
  const finalPrompt =
    block.status === "modified" && block.finalPrompt
      ? `<div class="final-prompt">修改后的提示词：${escapeHtml(block.finalPrompt)}</div>`
      : "";
  return `<div class="confirm-card" data-round="${escapeHtml(round.roundId)}">
    <div class="confirm-title">确认生图提示词</div>
    <div class="confirm-status">${escapeHtml(statusLabel)}</div>
    <textarea class="confirm-prompt" data-role="prompt" ${disabled}>${escapeHtml(block.prompt)}</textarea>
    <div class="confirm-actions">
      <button type="button" data-action="approve" ${disabled}>通过</button>
      <button type="button" data-action="modify" ${disabled}>修改后通过</button>
      <button type="button" data-action="reject" class="danger" ${disabled}>拒绝</button>
    </div>
    ${finalPrompt}
  </div>`;
}

function renderBlock(round: RoundView, block: Block): string {
  switch (block.kind) {
    case "text":
      return `<div class="agent-text">${escapeHtml(block.text)}</div>`;
    case "tool":
      return renderTool(block);
    case "confirm":
      return renderConfirm(round, block);
    case "image":
      return `<figure class="image">
        <img src="${escapeHtml(block.url)}" alt="${escapeHtml(block.prompt)}" />
        <figcaption>${escapeHtml(block.prompt)}</figcaption>
      </figure>`;
    case "notice":
      return `<div class="notice">${escapeHtml(block.text)}</div>`;
  }
}

function render(): void {
  renderQueued = false;
  const parts: string[] = [];
  for (const round of state.rounds) {
    parts.push(`<div class="round status-${round.status}">`);
    if (round.userText) {
      parts.push(`<div class="user-msg">${escapeHtml(round.userText)}</div>`);
    }
    for (const block of round.blocks) {
      parts.push(renderBlock(round, block));
    }
    if (round.endedReason) {
      parts.push(`<div class="round-end">本轮结束：${escapeHtml(roundReasonLabel(round.endedReason))}</div>`);
    }
    parts.push(`</div>`);
  }
  const drafts = captureDrafts();
  timelineEl.innerHTML = parts.join("");
  restoreDrafts(drafts);
  timelineEl.scrollTop = timelineEl.scrollHeight;
  cancelBtn.disabled = state.activeRoundId === null;
  updateConnectionBadge();
}

// Keep whatever the user typed into a pending confirmation box across a full
// re-render (e.g. an SSE reconnect). Otherwise a re-render would reset the
// textarea to the server's original prompt and "修改后通过" would submit the
// un-edited prompt.
function captureDrafts(): Map<string, string> {
  const drafts = new Map<string, string>();
  timelineEl.querySelectorAll<HTMLElement>(".confirm-card").forEach((card) => {
    const roundId = card.dataset.round;
    const promptEl = card.querySelector<HTMLTextAreaElement>("textarea[data-role=prompt]");
    if (roundId && promptEl && !promptEl.disabled) {
      drafts.set(roundId, promptEl.value);
    }
  });
  return drafts;
}

function restoreDrafts(drafts: Map<string, string>): void {
  if (drafts.size === 0) {
    return;
  }
  timelineEl.querySelectorAll<HTMLElement>(".confirm-card").forEach((card) => {
    const roundId = card.dataset.round;
    const promptEl = card.querySelector<HTMLTextAreaElement>("textarea[data-role=prompt]");
    if (roundId && promptEl && !promptEl.disabled && drafts.has(roundId)) {
      promptEl.value = drafts.get(roundId) ?? "";
    }
  });
}

function updateConnectionBadge(): void {
  connEl.textContent = connectionLabel(connection);
  connEl.className = `conn ${connection}`;
}

function scheduleRender(): void {
  if (renderQueued) {
    return;
  }
  renderQueued = true;
  requestAnimationFrame(render);
}

let toastTimer: number | null = null;
function showToast(message: string): void {
  toastEl.textContent = message;
  toastEl.hidden = false;
  if (toastTimer !== null) {
    window.clearTimeout(toastTimer);
  }
  toastTimer = window.setTimeout(() => {
    toastEl.hidden = true;
    toastTimer = null;
  }, 5000);
}

function describe(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

// --- events + connection ----------------------------------------------------
function handleEvent(event: AgentEvent): void {
  if (applyEvent(state, event)) {
    scheduleRender();
  }
}

function handleStatus(status: ConnectionStatus): void {
  connection = status;
  if (status === "connected" && reconnectTimer !== null) {
    window.clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }
  if (status === "disconnected") {
    scheduleReconnect(RECONNECT_DELAY_MS);
  }
  // Only the connection badge changes here; do not re-render the whole chat,
  // so a reconnect cannot wipe an in-progress confirmation-box edit.
  updateConnectionBadge();
}

function scheduleReconnect(delay: number): void {
  if (reconnectTimer !== null) {
    return;
  }
  reconnectTimer = window.setTimeout(() => {
    reconnectTimer = null;
    void connect();
  }, delay);
}

const sse = new SseClient({ onEvent: handleEvent, onStatus: handleStatus });

function connect(): void {
  void sse.connect(sessionId, state.lastSeq);
}

// --- commands ---------------------------------------------------------------
async function submitMessage(text: string): Promise<void> {
  const content = text.trim();
  if (!content) {
    return;
  }
  inputEl.value = "";
  try {
    await sendMessage(sessionId, content);
    // The user_message event arrives over SSE and creates the round.
  } catch (error) {
    inputEl.value = content;
    if (error instanceof ApiError && error.status === 409) {
      showToast("已有轮次正在运行，请先完成或取消。");
    } else {
      showToast(`发送失败：${describe(error)}`);
    }
  }
}

async function handleConfirm(
  roundId: string,
  action: "approve" | "modify" | "reject",
  edited: string,
): Promise<void> {
  const useFail = failNextImage && action !== "reject";
  const prompt = action === "modify" ? edited : null;
  try {
    await respondConfirm(sessionId, roundId, action, prompt, useFail);
    if (useFail) {
      failNextImage = false;
      failImageEl.checked = false;
    }
  } catch (error) {
    showToast(`确认失败：${describe(error)}`);
  }
}

// --- wiring -----------------------------------------------------------------
composerEl.addEventListener("submit", (event) => {
  event.preventDefault();
  void submitMessage(inputEl.value);
});

inputEl.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    void submitMessage(inputEl.value);
  }
});

cancelBtn.addEventListener("click", async () => {
  try {
    await cancelRound(sessionId);
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) {
      showToast("当前没有可取消的轮次。");
    } else {
      showToast(`取消失败：${describe(error)}`);
    }
  }
});

timelineEl.addEventListener("click", (event) => {
  const target = event.target as HTMLElement;
  const action = target.dataset.action;
  if (!action) {
    return;
  }
  const card = target.closest(".confirm-card") as HTMLElement | null;
  if (!card) {
    return;
  }
  const roundId = card.dataset.round;
  if (!roundId) {
    return;
  }
  const promptEl = card.querySelector("textarea[data-role=prompt]") as HTMLTextAreaElement | null;
  void handleConfirm(roundId, action as "approve" | "modify" | "reject", promptEl?.value ?? "");
});

disconnectBtn.addEventListener("click", () => {
  // Manual drop; handleStatus schedules the automatic reconnect.
  sse.disconnect();
});

sendAgainBtn.addEventListener("click", () => {
  void submitMessage("再说点别的吧。");
});

failImageEl.addEventListener("change", () => {
  failNextImage = failImageEl.checked;
});

// --- bootstrap --------------------------------------------------------------
async function bootstrap(): Promise<void> {
  try {
    const history = await fetchHistory(sessionId);
    applyEvents(state, history.events);
    scheduleRender();
  } catch (error) {
    showToast(`加载历史失败：${describe(error)}`);
  }
  connect();
}

void bootstrap();
