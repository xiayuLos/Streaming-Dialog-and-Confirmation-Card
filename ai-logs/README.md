# AI 会话与 trace 记录

## 使用的工具与模型

| 项目 | 说明 |
| --- | --- |
| 工具 | Claude Code（Anthropic 官方 CLI），在 VSCode 扩展内运行 |
| 模型路由 | 会话元数据显示为 deepseek-v4-pro / deepseek-v4-flash |
| 用途 | 阅读需求、编写后端与前端、编写测试、撰写文档、执行 git 提交 |
| 会话方式 | 单次连续会话（从搭建到提交） |

## 目录

- `claude-code/` — Claude Code 的完整会话记录：
  - `*.jsonl`：工具自身记录的原始会话与每次工具调用（读取/修改的文件、执行的命令及结果）。
  - `session-export.md`：在对话中执行 `/export` 导出的可读 Markdown。

## 导出方法（Claude Code）

1. 复制本项目的会话 `.jsonl`：

   ```bash
   # macOS / Linux
   cp ~/.claude/projects/<project-folder>/*.jsonl ai-logs/claude-code/
   ```

   ```powershell
   # Windows（路径示例）
   Copy-Item "$env:USERPROFILE\.claude\projects\<project-folder>\*.jsonl" ai-logs\claude-code\
   ```

2. 进入 Claude Code 对话，执行 `/export`，把导出的 Markdown 另存为
   `ai-logs/claude-code/session-export.md`。

3. 唯一允许的修改是把密钥（API key、token、密码）替换成 `[REDACTED]`，其余保持原样。

> 说明：原始 `.jsonl` 是工具自己写的 trace，包含每次工具调用与结果；请以文件为准，不要摘要或挑选。

## 会话与提交的对应关系

| 阶段 | 大致内容 | 对应提交 |
| --- | --- | --- |
| 第 1 段 | 读需求、确定架构、写 README | `add project README ...`（首次提交） |
| 第 2 段 | 后端数据模型、事件日志、SSE、agent loop | `add session model and event log` 等 |
| 第 3 段 | 后端测试 | `add backend state machine tests` |
| 第 4 段 | 前端事件客户端与 UI | `add frontend event reducer and chat UI` 等 |
| 第 5 段 | 容器化、启动脚本、设计文档、AI 记录 | `add docker and dev launcher` 等 |

## 关于任务说明文本

本仓库**不包含**任务说明文档本身。导出会话时，如果工具 trace 中出现了任务文本，
请在提交前按保密要求处理（例如不放入公开仓库），或只保留与实现相关的对话。
这与「不要把题目文档副本上传到公开仓库」的要求一致。

## 用量热力图

任务要求提供「至少包含 3 个月」的 Agent 用量热力图。本次任务使用的是**公司提供的账户**；
本人已从原公司离职，离职后无法查询该公司账户的 token 使用量，因此无法导出并上传用量热力图。
