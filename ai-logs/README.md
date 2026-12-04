# AI 会话与 trace 记录

## 使用的工具与模型

| 项目 | 说明 |
| --- | --- |
| 工具 | Claude Code（Anthropic 官方 CLI），在 VSCode 扩展内运行 |
| 模型路由 | 会话元数据显示为 deepseek-v4-pro / deepseek-v4-flash |
| 用途 | 阅读需求、编写后端与前端、编写测试、撰写文档、执行 git 提交 |
| 会话方式 | 多次会话（搭建、收尾、重建，共 5 个会话文件） |

## 目录

- `claude-code/session-export.md` — 可读转写：按时间线记录「提示 → AI 动作 → 产出 → 提交」。
- 原始 `*.jsonl` trace **未上传**：它包含任务文档原文，按保密要求保留在本机（见「关于任务说明文本」）。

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

本仓库**不包含**任务说明文档本身。Claude Code 的原始会话 trace 中必然包含任务原文
（因为开发时读取了任务说明），因此这些原始 `.jsonl` 按保密要求**不放入公开仓库**，
仅在本机保留；仓库内只提交 `claude-code/session-export.md` 这份可读转写。
这与「不要把题目文档副本上传到公开仓库」的要求一致。

## 用量热力图

任务要求提供「至少包含 3 个月」的 Agent 用量热力图。本次任务使用的是**公司提供的账户**；
本人已从原公司离职，离职后无法查询该公司账户的 token 使用量，因此无法导出并上传用量热力图。
