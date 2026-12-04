# 设计文档

本文说明这个演示的内部结构，重点放在几个工程问题：事件日志与序号、断线重连补发、
取消、确认卡片阻塞、单会话并发控制、刷新恢复。实现代码量很小，刻意把状态机放在显眼的位置。

## 1. 目标与非目标

**目标**

- 用户一句话触发一次 agent 轮次，按 search → confirm → generate_image → 最终回复执行。
- 所有过程通过 SSE 以**带递增序号的事件**推给前端。
- 客户端断线重连后按 `last_seq` 补发，内容不丢、不重复。
- 用户可以取消正在执行的轮次，工具立即停止。
- 确认卡片支持通过 / 修改后通过 / 拒绝。
- loop 不依赖客户端连接；客户端断开后仍继续执行并保存结果。
- 刷新页面能恢复到完整状态。

**非目标**

- 不接真实模型，不追求生成质量。
- 不做多进程持久化；会话只在内存里。
- 不做多用户鉴权。

## 2. 数据模型

三层：

```
SessionStore ── contains ──► Session ── contains ──► Round (at most one active)
                                  │
                                  └─ append-only Event log
```

- **Session**：由前端生成 `session_id`（localStorage 持久化），后端用字典按 id 管理。
  一个会话拥有一个追加式事件日志和一组 SSE 订阅者。
- **Round（轮次）**：一次用户消息对应的完整处理过程。同一会话同一时刻最多一个进行中的轮次。
  轮次保存 `cancel_event`、`confirm_event`、`confirm_result` 和一个后台 asyncio task。
- **Event（事件）**：日志的基本单元，公共字段 `seq / ts / round_id / type`，再加各自的负载。

事件日志是**唯一事实来源**：SSE 不是独立的数据通道，而是「把日志里 `seq > last_seq` 的部分补发，
然后继续追尾」的视图。

## 3. 事件协议

| type | 负载字段 | 何时产生 |
| --- | --- | --- |
| `user_message` | `content` | 轮次创建后立即 |
| `tool_start` | `tool` | 工具开始（`search` / `generate_image`） |
| `tool_end` | `tool`, `ok`, `result` 或 `error` | 工具结束；取消时 `ok=false, error="cancelled"` |
| `confirm_request` | `prompt` | 需要用户确认 |
| `confirm_response` | `action`, `prompt` | 用户回应后 |
| `text_delta` | `delta` | 最终回复逐字符 |
| `round_end` | `reason`, `final_text` 或 `error` | 本轮结束 |

`reason ∈ {completed, cancelled, rejected, error}`。

### 序号分配

`Session.emit` 在 `asyncio.Lock` 内用 `len(events) + 1` 赋值 `seq` 并 append，之后才唤醒订阅者。
因此在任意时刻日志里的 `seq` 都是连续的 `1..N`，这就是测试里 `test_sequence_numbers_are_contiguous` 的依据。

### 补发为什么不会重复/丢失

`GET /api/sse?session_id&last_seq` 的生成器：

1. 先 `subscribe()` 拿到一个「唤醒队列」；
2. 循环：扫描 `session.events`，把 `seq > sent` 的事件全部 yield 出去并更新 `sent`；
3. 若本轮没有可发事件，就 `await queue.get()`（15 秒超时则发 keepalive）。

关键点：**订阅先于扫描**，且队列里只放「有变化」的唤醒信号，负载永远从日志重新读。
这样即使「扫描完、等待前」有新事件写入，它也会进日志并唤醒队列，下一轮扫描就能补上；
订阅后重复进入队列的事件也因为有 `sent` 水位而被跳过。客户端再用 `seq > lastSeq` 过滤一次，双保险。

## 4. 轮次状态机

```
created
  └─► searching ──(search done)──► awaiting_confirm
                                        ├─(approve / modify)─► generating
                                        │                          ├─(ok)──► finalizing ──► completed
                                        │                          └─(fail)─► error
                                        └─(reject)──────────────────────────► rejected

任意进行中状态 ──(cancel_event)──► cancelled
```

`round_end` 是每个轮次的最后一个事件，且只发一次。

## 5. 取消

取消是**协作式**的，不使用 `task.cancel()` 强杀，这样能保证取消时先把正在进行工具的
`tool_end(ok=false, error="cancelled")` 写进日志，再发 `round_end(cancelled)`。

- 工具内部的等待用 `_sleep`：`asyncio.wait_for(cancel_event.wait(), timeout=seconds)`。
  若在超时前 `cancel_event` 被置位，立即抛 `LoopCancelled`；否则正常睡满。
- 确认等待用 `_wait_confirm`：同时等待 `confirm_event` 和 `cancel_event`，谁先到算谁，
  并且**取消优先**。
- 最终回复逐字符输出时，每个字符前都会检查一次取消，所以流式过程中也能即时中断。

用户点「取消」→ `POST /api/cancel` 置位 `cancel_event`，loop 在最近的检查点停下。

## 6. 确认卡片

`confirm_request` 之后 loop 阻塞在 `_wait_confirm`，直到：

- `POST /api/confirm` 带上 `action`：
  - `approve`：使用原始 prompt；
  - `modify`：使用用户编辑后的 prompt（必须非空，否则 422）；
  - `reject`：不生成图，发 `confirm_response` 后直接 `round_end(rejected)`；
- 或 `POST /api/cancel`。

确认结果写进 `round.confirm_result`，然后置位 `confirm_event`。
`confirm_response` 事件会把用户的选择也写进日志，因此刷新后能看到历史决策。

`fail_image` 调试标志也随确认请求一起传，只用在下一次生成。生图失败策略见 README：直接结束本轮（`error`）。

## 7. 并发控制

同一会话同一时刻只允许一个进行中的轮次：

- `POST /api/message` 在 `session.current_round is not None` 时返回 HTTP `409`；
- 检查与 `new_round()` 之间没有任何 `await`，因此在单线程事件循环里是原子的，不会出现两个请求
  同时通过检查。
- 前端收到 409 会提示「已有轮次在运行」。这就是调试面板「再发一次」和「确认卡片挂着时发新消息」
  两条规则背后的行为。

## 8. 刷新与历史恢复

- 前端在 `localStorage` 保存 `session_id`。
- 加载时 `GET /api/history` 拿到完整事件日志，用**同一个 reducer** 重放。
- 然后用 `last_seq = 已处理最大序号` 打开 SSE，继续接收。
- 由于所有事件（包括 `text_delta`）都在日志里，历史恢复是精确的，不存在只在实时通道里出现的内容。

reducer 是纯函数：输入有序事件流，输出 UI 状态。实时与历史走同一条路径，所以两者不可能不一致。

## 9. 单进程假设

`SessionStore` 是进程内字典。若用多 worker（例如 `uvicorn --workers 4`），
一次 `POST /api/message` 可能落在 worker A，而重连的 SSE 落到 worker B，B 看不到 A 的会话。

因此本项目限定**单 worker**：`dev.py`、Dockerfile、README 的启动命令都不带 `--workers`。
真实系统会把事件日志放进 Redis Stream / Kafka，并按 session 做一致性路由；这超出了演示范围。

## 10. 测试策略

`backend/tests/test_loop.py` 用极小的延时直接驱动 `AgentLoop`，覆盖：

- 正常完成；
- 修改后通过使用新 prompt；
- 拒绝不发 `generate_image`；
- 搜索阶段取消、生图阶段取消；
- 生图失败以 `error` 结束并输出致歉文本；
- 序号连续。

`backend/tests/test_api.py` 覆盖 409/404/422 等控制面规则；`test_placeholder.py` 覆盖 SVG 转义与颜色校验。
