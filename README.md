# Streaming Dialog and Confirmation Card

一个最小可运行的 agent 对话演示。用户发一句话，后端按固定脚本执行
**search → confirm → generate_image → 流式回复** 四步，全程用 SSE 把带递增序号的事件推给前端。
前端支持断线重连、取消、响应确认卡片、刷新恢复，并提供一个可以手动触发各种异常情况的调试面板。

> 说明：本仓库不调用任何真实大模型。agent 的「思考」由写死的脚本 + 简单规则模拟，
> 目的只是把事件协议、状态机、重连补发、取消等工程问题演示清楚。

## 目录结构与阅读顺序

建议按下面顺序阅读：

| 顺序 | 路径 | 内容 |
| --- | --- | --- |
| 1 | `README.md` | 本文件：启动方式、事件协议、状态流转、三条规则、演示脚本 |
| 2 | `docs/design.md` | 设计文档：会话/轮次模型、事件日志、重连补发、取消、幂等 |
| 3 | `docs/demo.md` | 演示场景文档：7 个场景的逐步操作、预期界面与事件序列 |
| 4 | `backend/` | 后端（Python 3.11+，FastAPI + SSE） |
| 5 | `frontend/` | 前端（Vite + TypeScript，无框架，事件归约渲染） |
| 6 | `backend/tests/` | 后端单元测试，覆盖 loop 状态流转 |
| 7 | `ai-logs/` | 本次任务使用的 AI 工具会话与 trace 记录 |

后端关键文件：

- `backend/app/main.py` — HTTP 路由（health / message / confirm / cancel / sse / history / placeholder）
- `backend/app/session.py` — 会话、轮次、事件日志、订阅者
- `backend/app/agent.py` — 模拟 agent 的 loop（search / confirm / generate / 最终回复）
- `backend/app/events.py` — 事件类型常量与 SSE 序列化
- `backend/app/placeholder.py` — 输入文字 + 颜色返回 SVG 占位图

前端关键文件：

- `frontend/src/main.ts` — 启动、SSE 生命周期、调试面板
- `frontend/src/reducer.ts` — 把事件流归约为 UI 状态（刷新/重连复用同一套逻辑）
- `frontend/src/sse.ts` — 基于 fetch 的 SSE 客户端（可控断开/重连/补发）
- `frontend/src/api.ts` — REST 调用

## 快速开始

### 方式一：一条命令（Docker，推荐给评审）

```bash
docker compose up --build
```

然后打开 <http://localhost:8000>。前端构建产物由后端在同一个端口提供，因此只有一个地址。

### 方式二：本地开发（不装 Docker）

需要 Python 3.11+ 与 Node.js 20+。

```bash
# 1. 安装依赖
pip install -r backend/requirements.txt
cd frontend && npm install && cd ..

# 2. 一条命令同时启动前后端
python dev.py
```

- 后端：<http://localhost:8000>
- 前端：<http://localhost:5173>（Vite 会把 `/api`、`/health` 代理到 8000）

也可以分别启动：

```bash
# 终端 A
cd backend && python -m uvicorn app.main:app --reload --port 8000

# 终端 B
cd frontend && npm run dev
```

### 测试

```bash
cd backend && python -m pytest -q
```

## 事件协议

所有事件都是同一条 SSE 流里的 JSON，公共字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `seq` | int | 会话内递增序号，从 1 开始，永不重用 |
| `ts` | float | 服务器时间戳（秒） |
| `round_id` | string | 所属轮次 |
| `type` | string | 事件类型，见下表 |

| 事件类型 | 额外字段 | 什么时候发 |
| --- | --- | --- |
| `user_message` | `content` | 用户消息被接受、轮次创建后立即发 |
| `tool_start` | `tool` | 工具开始执行（`search` / `generate_image`） |
| `tool_end` | `tool`, `ok`, `result` 或 `error` | 工具结束；取消时 `ok=false, error="cancelled"` |
| `confirm_request` | `prompt` | 需要用户确认待生成图片的 prompt 时发 |
| `confirm_response` | `action`, `prompt` | 用户回应确认卡片（`approve` / `modify` / `reject`）后发，写进历史 |
| `text_delta` | `delta` | 最终回复逐字流式输出，每个字符一条 |
| `round_end` | `reason`, `final_text` 或 `error` | 本轮结束；`reason ∈ {completed, cancelled, rejected, error}` |

SSE 连接：

```
GET /api/sse?session_id=<id>&last_seq=<n>
```

- 连接建立后，先补发事件日志里所有 `seq > last_seq` 的事件，再推送实时事件。
- 因此前端重连时只要带上自己最后处理过的 `seq`，就不会丢、不会重复。
- 每 15 秒没有新事件会发一条 SSE 注释作为 keepalive。

## 状态流转

```
                新消息
  idle ──────────────────────────► searching
                                     │  搜索结束
                                     ▼
                              awaiting_confirm
                               │            │
                    approve/modify          reject
                               │            └──────────────► rejected ──► round_end(rejected)
                               ▼
                          generating
                       │              │
                 成功  │              │  失败（调试开关）
                       ▼              └──────────────────► error ──► 致歉文本 ──► round_end(error)
                   finalizing
                       │  逐字流式输出完
                       ▼
                   completed ──► round_end(completed)

  任意进行中状态 ──(用户取消)──► cancelled ──► round_end(cancelled)
```

同一会话同一时刻只允许一个进行中的轮次（loop）。

## 三条规则

**1. 确认卡片挂着的时候，用户直接发新消息，旧卡片怎么处理？**

新消息会被拒绝：后端返回 HTTP `409`（`a round is already running`），前端弹出提示。
旧卡片保持 `pending`，不会被自动关闭或自动拒绝。用户必须先点「通过 / 修改后通过 / 拒绝」，
或者点「取消」结束本轮，才能发下一条消息。这样保证一个会话里状态机始终线性、可预测。

**2. 生图失败后，agent 是重试、问用户，还是直接结束本轮？**

直接结束本轮。失败时 `tool_end` 带 `ok=false, error="image generation failed"`，
agent 流式输出一句致歉文本，然后发 `round_end(reason="error")`。
不做自动重试、也不额外追问，保持演示可复现。用户可以直接再发一条消息重来。

**3. 刷新页面后，页面怎么恢复到当前状态？**

- 前端把 `session_id` 存在 `localStorage`，刷新后用同一个 id。
- 加载时先 `GET /api/history?session_id=...` 拉取完整事件日志，用**与实时推送完全相同的 reducer**
  重放一遍，得到和刷新前一致的 UI（包括进行中的轮次、已完成的轮次、历史消息）。
- 然后用 `last_seq = 已处理的最后一个序号` 连接 `/api/sse`，继续接收实时事件。
- 本实现里**所有事件（包括 `text_delta`）都会写进事件日志并可从历史重放**，
  不存在「只在实时推送里出现、刷新后丢失」的内容。SSE 只是「事件日志 + 实时追加」的统一出口。

## 演示脚本（讲解顺序）

逐场景的操作步骤、预期界面、预期事件序列与现场排查见 [docs/demo.md](docs/demo.md)。

1. **正常走完一轮**：输入一句话发送 → 观察 search 工具执行 → 确认卡片 → 通过 → 生图 → 最终回复逐字出现。
2. **修改后通过**：在确认卡片里改 prompt，点「修改后通过」→ 生成的 SVG 里显示的是改过的 prompt。
3. **生图过程中取消**：进入 generating 后点「取消」→ 工具停止，本轮 `round_end(cancelled)`。
4. **流式回复中断线**：最终回复逐字输出时点调试面板的「断开连接」→ 几秒后自动重连 → 文字不丢不重。
5. **生图失败**：打开调试面板「下一次生图失败」→ 走一轮 → 观察生图失败与 `round_end(error)`。
6. **loop 进行中再发一次**：轮次进行中点调试面板「再发一次」→ 收到 409 提示。
7. **确认卡片挂着时发新消息**：卡片未处理时直接发送 → 收到 409 提示，旧卡片仍在。

## 调试面板

页面右侧的调试区包含：

- **断开连接**：主动断开 SSE，3 秒后自动用当前 `last_seq` 重连。
- **下一次生图失败**：打开后，下一次确认通过时后端把生图标记为失败。
- **再发一次**：在 loop 进行中再发一条消息，用来演示 409 规则。
- **连接状态**：显示 `connected / connecting / disconnected`。

## 配置

环境变量（都有默认值）：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `SEARCH_DELAY` | `1.4` | 模拟搜索耗时（秒） |
| `GENERATE_DELAY` | `4.0` | 模拟生图耗时（秒） |
| `CHAR_DELAY` | `0.03` | 最终回复每个字符的间隔（秒） |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | 允许的跨域来源 |
| `STATIC_DIR` | 空 | 若设置，后端把该目录作为静态站点提供（Docker 中使用） |

不涉及任何密钥；`backend/.env.example` 列出了可用变量。会话保存在进程内存中，重启后清空。

## 已知限制

- 会话与事件日志保存在**单个进程内存**里，因此后端必须以单 worker 运行（默认如此，Dockerfile 也如此）。
  多 worker 会导致重连落到没有该会话的进程。
- 没有持久化存储，进程重启即丢失历史。
- 不调用真实模型，所有 agent 行为是脚本模拟。

## 使用的 AI 工具

- **Claude Code**（Anthropic 官方 CLI）：用于读需求、生成后端/前端/测试代码、撰写文档与执行提交。
- 所有由 AI 生成的内容都按普通代码提交，未做特殊标注。
- 完整会话与 trace 见 `ai-logs/`（导出方式见 `ai-logs/README.md`）。
- 未提供 Agent 用量热力图：本次任务使用**公司账户**，离职后无法查询该公司账户的 token 使用量，故无法导出并上传热力图（说明见 `ai-logs/README.md`）。

