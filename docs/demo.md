# 演示场景文档

本文件是现场讲解的操作手册：按顺序执行 7 个场景，每个场景给出**前置状态、操作、预期界面、
预期事件序列、讲解要点**。界面文案为中文；事件名与协议字段仍用英文（与 `backend/app/events.py` 一致）。

> 默认时序：搜索 1.4s、生图 4.0s、最终回复每字符 0.03s（约 3–4 秒）。可在 `.env` 的
> `SEARCH_DELAY / GENERATE_DELAY / CHAR_DELAY` 调整。演示建议用默认值，节奏刚好能看清「运行中」。

## 0. 准备

```bash
docker compose up --build      # 或：python dev.py
```

打开 <http://localhost:8000>（本地开发的 Vite 版是 <http://localhost:5173>）。

开始前确认：

- 右上角连接状态为 **已连接**。
- 调试面板三个控件可见：`断开连接`、`下一次生图失败`、`再发一次（运行中）`。
- 浏览器 DevTools 的 Network 里能看到一条 `sse?session_id=...&last_seq=...` 的长连接（讲解断线重连时用）。

可选：在 Console 里观察事件日志（不影响功能）：

```js
fetch('/api/history?session_id=' + localStorage.getItem('streaming-dialog.session-id'))
  .then(r => r.json()).then(d => console.table(d.events.map(e => ({ seq: e.seq, type: e.type, round: e.round_id }))));
```

---

## 场景 1 · 正常走完一轮

**目标**：展示 search → confirm → generate_image → 流式回复 的完整链路。

**前置**：空闲，无进行中轮次。

**操作**
1. 输入 `一只在窗边看书的猫`（或任意一句），回车发送。
2. 等搜索结束，确认卡片出现。
3. 直接点 **通过**（不修改 prompt）。
4. 观察生图与最终回复。

**预期界面**
- 右侧出现用户消息气泡。
- 依次出现：`正在检索资料`（运行中 → 已完成，展开三条结果链接）。
- 出现 **确认生图提示词** 卡片，prompt 为 `一张简洁的扁平风格插画：一只在窗边看书的猫`，
  三个按钮：`通过` / `修改后通过` / `拒绝`。
- 点「通过」后：`正在生成图片`（运行中 ~4s → 已完成），随后出现占位图（SVG 内含 prompt 文字）。
- 底部逐字出现最终回复，最后一行 `本轮结束：已完成`。

**预期事件序列**
```
user_message
tool_start(search) → tool_end(search, ok=true, result=[3 条])
confirm_request(prompt)
confirm_response(action=approve, prompt=原始 prompt)
tool_start(generate_image) → tool_end(generate_image, ok=true, result={image_url, prompt})
text_delta × N
round_end(reason=completed, final_text=…)
```

**讲解要点**
- 所有事件带递增 `seq`；SSE 只是「事件日志 + 追尾」的视图。
- 确认卡片出现时 loop 阻塞在 `_wait_confirm`，此时「取消」按钮可用。
- 占位图由后端 `/api/placeholder?text=…&color=…` 生成，SVG 里就是 prompt 文本。

---

## 场景 2 · 修改后通过（prompt 生效）

**目标**：证明「修改后通过」使用编辑后的 prompt。

**前置**：空闲。

**操作**
1. 发一句话，例如 `一只狐狸`。
2. 确认卡片出现后，在卡片文本框里把 prompt 改成 `雪地里的红狐狸`。
3. 点 **修改后通过**。

**预期界面**
- 卡片变为 `决定：修改后通过`，并显示 `修改后的提示词：雪地里的红狐狸`。
- 生成的占位图里显示的是**改过之后**的文字 `雪地里的红狐狸`（不是原 prompt）。
- 最终回复中也引用改后的 prompt。

**预期事件序列（关键差异）**
```
confirm_response(action=modify, prompt="雪地里的红狐狸")
tool_end(generate_image, ok=true, result={prompt:"雪地里的红狐狸", image_url: "…"})
```

**讲解要点**
- `modify` 与 `approve` 走同一条生成路径，区别只是 `confirm_result.prompt` 被替换。
- 后端对 `modify` 校验非空（空则返回 422），前端会把错误以 toast 显示。

---

## 场景 3 · 生图过程中取消

**目标**：展示取消会立即停止当前工具，并以 `cancelled` 结束本轮。

**前置**：空闲。

**操作**
1. 发一句话，点 **通过**。
2. 看到 `正在生成图片` 变成运行中（约 4 秒窗口）后，立刻点底部的 **取消**。

**预期界面**
- `正在生成图片` 变为 `已取消`（红色左边框）。
- 出现 `本轮结束：已取消`。
- 不会出现占位图，也不会出现最终回复。
- 「取消」按钮回到禁用状态。

**预期事件序列**
```
tool_start(generate_image)
tool_end(generate_image, ok=false, error="cancelled")
round_end(reason=cancelled)
```

**讲解要点**
- 取消是**协作式**的：可中断的等待被替换为「等待 `cancel_event` 或超时」，
  因此能先补发 `tool_end(error="cancelled")`，再发 `round_end(cancelled)`。
- 取消优先于确认：确认等待期间点取消同样以 `cancelled` 结束。

---

## 场景 4 · 流式回复中断线，重连不丢不重

**目标**：证明按 `last_seq` 补发，文字不丢、不重复。

**前置**：空闲。

**操作**
1. 发一句话，点 **通过**，等生图完成。
2. 在**最终回复逐字输出时**，点调试面板的 **断开连接**。

**预期界面**
- 右上角变为 **未连接**，回复文字停住（不再增长）。
- 约 3 秒后自动重连，右上角回到 **已连接**，回复文字**从断点继续**增长，直到完整。
- 完整的最终回复与预期一致，**没有重复的片段，也没有缺失**。
- 末尾出现 `本轮结束：已完成`。

**如何现场自证**
- 观察 Network：重连后新的 `sse?...&last_seq=<断线时的序号>`，响应里补发的正是缺失的 `text_delta`。
- 最终文本是完整句子，且开头不重复、结尾不缺字。
- 可对照 `/api/history`：所有 `text_delta` 的 `delta` 拼接后等于最终文本。

**预期行为说明**
- loop 不依赖连接，断线期间继续跑；事件照常写入日志。
- 重连时客户端带 `last_seq = 已处理最大序号`，服务端只补发 `seq > last_seq` 的事件。
- 客户端 reducer 再次用 `seq > lastSeq` 过滤，双保险去重。

---

## 场景 5 · 生图失败

**目标**：展示生图失败的确定行为（直接结束本轮，`error`）。

**前置**：空闲。

**操作**
1. 勾选调试面板 **下一次生图失败**。
2. 发一句话，点 **通过**。

**预期界面**
- `正在生成图片` 结束为 `失败`，并显示 `图片生成失败`。
- 出现一句致歉文本（逐字）：
  `这次图片没能生成成功，所以本轮先结束。你可以再发一条消息重试。`
- 末尾 `本轮结束：出错`。
- 该开关用后自动取消勾选（只影响下一次生成）。

**预期事件序列**
```
tool_start(generate_image)
tool_end(generate_image, ok=false, error="image generation failed")
text_delta × N（致歉文本）
round_end(reason=error)
```

**讲解要点**
- 策略：不自动重试、不追问，直接结束本轮，保持演示可复现（README 已写明）。
- 用户可直接再发一条消息重来。

---

## 场景 6 · loop 进行中「再发一次」

**目标**：展示单会话并发控制。

**前置**：空闲。

**操作**
1. 发一句话，让轮次进入运行中（搜索或生图阶段都可以）。
2. 点调试面板 **再发一次（运行中）**。

**预期界面**
- 右下角出现红色 toast：`已有轮次正在运行，请先完成或取消。`
- 当前轮次不受影响，继续执行。

**预期行为说明**
- `POST /api/message` 在 `session.current_round is not None` 时返回 **HTTP 409**。
- 检查与创建轮次之间无 await，单事件循环内是原子的，不会出现两个轮次并行。
- 这就是「同一会话同一时刻只有一个 loop」的落地方式（README 已写明）。

---

## 场景 7 · 确认卡片挂着时直接发新消息

**目标**：展示确认卡片待处理时新消息的规则。

**前置**：空闲。

**操作**
1. 发一句话，等到确认卡片出现（不要点任何按钮）。
2. 直接在输入框输入 `那再画一只狗` 并回车发送。

**预期界面**
- 出现 toast：`已有轮次正在运行，请先完成或取消。`
- **旧卡片保持待处理**，不会被自动关闭或拒绝。
- 输入框里保留刚才未发送成功的文字。
- 之后你仍可对旧卡片点「通过 / 修改后通过 / 拒绝」，或点「取消」。

**预期行为说明**
- 规则：卡片挂着 = 轮次运行中，新消息被 409 拒绝；状态机保持线性。
- 想继续对话，必须先处理卡片或取消本轮。

---

## 附录 A · 事件速查

| 事件 | 关键字段 | 说明 |
| --- | --- | --- |
| `user_message` | `content` | 轮次创建后立即发 |
| `tool_start` | `tool` | `search` / `generate_image` 开始 |
| `tool_end` | `tool`, `ok`, `result` 或 `error` | 取消时 `ok=false, error="cancelled"` |
| `confirm_request` | `prompt` | 需要确认 |
| `confirm_response` | `action`, `prompt` | `approve` / `modify` / `reject` |
| `text_delta` | `delta` | 逐字符 |
| `round_end` | `reason`, `final_text` 或 `error` | `completed` / `cancelled` / `rejected` / `error` |

所有事件公共字段：`seq`（会话内连续递增）、`ts`、`round_id`、`type`。

## 附录 B · 现场排查

| 现象 | 排查 |
| --- | --- |
| 页面一直显示「未连接」 | 后端是否启动；`/health` 是否 200；Vite 代理或同源是否正常 |
| 点了「通过」没反应 | 是否有 409/422 toast；确认 `round_id` 匹配、卡片仍待处理 |
| 断线后不自动重连 | 点「断开连接」后应 3 秒自动连；检查 Network 是否在重试 `sse?last_seq=` |
| 生图失败开关没生效 | 只有**下一次**生成生效，且只在点「通过 / 修改后通过」时传递；用后自动复位 |
| 刷新后状态丢失 | 确认 `localStorage` 里有 `streaming-dialog.session-id`，且后端未重启（会话在内存） |
| 多开标签页互相干扰 | 同一 `session_id` 共享一个会话与事件日志，属预期；演示用一个标签页 |
| 后端多 worker 时重连丢会话 | 必须单 worker 运行（本项目启动命令均不带 `--workers`） |
