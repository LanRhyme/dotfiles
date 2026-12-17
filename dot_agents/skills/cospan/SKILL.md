---
name: cospan
description: 在用户明确要求多端协作、三方讨论、互审或交给 Codex、AGY、DSH 中其他客户端处理时使用，普通单端请求不触发
---

# 三端协作

当前会话负责拆题、派活、转达意见和验收，遵循用户指定分工，默认 Codex 负责架构与排错，AGY 负责交互与视觉，DSH 负责测试与边界条件，当前端自己完成对应部分

只在用户授权范围内派给其他端，派发前说明分工和影响，按 AGENTS.md 确认授权，避免发送密钥、隐私和无关文件，说明将使用各自模型额度

在目标项目目录执行，保持目录一致，使用绝对路径 ~/.local/bin/cospan，派发只读任务并明确要求接收方不要再转派，收到后台任务时直接回答

```sh
~/.local/bin/cospan send --to agy --restricted --readonly --timeout 5m --stdin <<'TASK'
仅分析，不修改文件，不再转派
在这里写具体问题、必要上下文和交付要求
TASK
```

目标可选 agy、codex、dsh，同一轮独立任务先分别派发，用返回的任务 ID 收集结果，避免使用 --last

```sh
~/.local/bin/cospan wait "$id"
~/.local/bin/cospan result "$id"
~/.local/bin/cospan continue --id "$id" --restricted --wait --timeout 5m --stdin <<'TASK'
转述另一端的关键异议，请结合上轮结论复核，只读且不再转派
TASK
```

按需转达分歧，默认最多两轮，记录新的任务 ID，超时先用 status 和 observe 检查，避免重复派发

汇总各端结论、证据和未决问题，如有失败如实说明，写入、安装、提交等操作留给主会话按用户授权执行
