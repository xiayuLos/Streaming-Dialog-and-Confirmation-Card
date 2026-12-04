# AI 会话记录（可读转写）

> **工具**：Claude Code（Anthropic 官方 CLI，VSCode 扩展内运行）
> **模型**：deepseek-v4-pro / deepseek-v4-flash
> **会话方式**：多次会话（搭建 → 收尾 → 重建，共 5 个会话文件）
> **说明**：本文件是会话的可读转写，用于快速了解 AI 在开发中的参与过程与产出。
> 原始 `.jsonl` trace 因包含任务文档原文，按保密要求**未上传**（详见 `ai-logs/README.md`）。

## 一、概览

本 demo 由 Claude Code 辅助完成：从读懂需求、设计事件协议与状态机，到实现后端、前端、
测试、容器化与文档，再到按提交规范重建仓库。下面按时间线记录每个阶段
「用户提示 → AI 动作 → 产出 → 对应提交」。

## 二、会话清单

| 会话 | 主要内容 |
| --- | --- |
| `854712ec-….jsonl` | 读题、环境准备、骨架验证（`/health`、SSE 递增序号、SVG 占位图） |
| `8316aa26-….jsonl` | 主体开发：后端 → 测试 → 前端 → 容器化 → 文档 |
| `aba86b5c-….jsonl` / `dd34f7de-….jsonl` | 收尾：用量说明与 README 调整 |
| `0a0e4f49-….jsonl` | 重建新仓库、按批次提交并逐次推送 |

## 三、开发时间线

### 阶段 A · 读题与架构（提交 `a4b8ea9`）

- **提示**：阅读 requirements，梳理必做项与演示脚本。
- **AI 动作**：拆解为事件协议、轮次状态机、断线补发、取消、确认卡片、调试面板；
  确定「事件日志为唯一事实来源」的架构；先写 README，明确事件列表、状态流转图与三条规则。

### 阶段 B · 后端（提交 `fec476a` / `bf10378` / `99391fa`）

- **提示**：实现会话/轮次/事件模型、agent loop、SSE 接口与占位图。
- **AI 动作**：
  - `session.py`：`Session` / `Round` / `SessionStore`，`emit` 加锁递增 `seq`；
  - `events.py`：事件常量与 SSE 序列化；
  - `agent.py`：search → confirm → generate_image → 流式回复，协作式取消；
  - `main.py`：`/health`、`/api/message`、`/api/confirm`、`/api/cancel`、`/api/sse`、`/api/history`、`/api/placeholder`；
  - `placeholder.py`：SVG 占位图（颜色白名单 + 文本转义）。
- **提示**：补充单元测试。
- **AI 动作**：`test_loop.py`（正常/修改/拒绝/取消/失败/序号连续）、`test_api.py`（409/404/422）、`test_placeholder.py`。

### 阶段 C · 前端（提交 `3284d28` / `5a3277e` / `9918b83` / `f25ab6b`）

- **提示**：搭 Vite + TS 骨架与类型；实现 SSE/REST 客户端、事件 reducer、聊天界面与调试面板。
- **AI 动作**：
  - `types.ts` 事件类型；`sse.ts` 基于 fetch 的 SSE 客户端（支持 `last_seq`、可干净 abort）；
  - `api.ts` REST 调用；`reducer.ts` 纯函数事件归约（实时与历史复用同一条路径）；
  - `main.ts` 聊天界面、确认卡片、调试面板、断线 3 秒自动重连、刷新从 history 恢复。

### 阶段 D · 容器化与文档（提交 `cd95c44` / `30545bc` / `fe06e4c` / `a773711`）

- Dockerfile + docker-compose + `dev.py` 一键启动；设计文档；7 场景演示文档；AI 记录索引。

## 四、关键决策与取舍

| 决策 | 取舍 |
| --- | --- |
| 事件日志为唯一事实来源 | SSE 只是「补发 `seq>last_seq` 再追尾」的视图 → 重连/刷新天然不丢不重 |
| fetch 自写 SSE 客户端（非 EventSource） | 支持自定义 `last_seq`、可干净断开 |
| 协作式取消（不 `task.cancel()`） | 取消时能先补 `tool_end(error=cancelled)` 再 `round_end(cancelled)` |
| 单进程内存会话 + 单 worker | 换取重连一致性；代价是不持久化 |
| 生图失败直接结束本轮 | 不自动重试、不追问，保持可复现 |
| 单会话同时一个 loop（新消息 409） | 状态机线性、可预测 |

## 五、验证

- 后端单元测试：`pytest` 15 项全部通过。
- 前端构建：`tsc --noEmit` + Vite 构建通过。
- 端到端：`/health`、SSE 推送、断线重连补发经手动冒烟验证。

## 六、记录完整性说明

- 本文档为可读转写；原始 `.jsonl` trace 因包含任务文档原文，按保密要求**未上传**，保留在本地（见 `ai-logs/README.md`）。
- 唯一允许的修改为把密钥替换为 `[REDACTED]`（本次未发现真实密钥）。
