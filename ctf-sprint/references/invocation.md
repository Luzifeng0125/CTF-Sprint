# 调用契约

从训练营根目录进入 `02_CTF-Sprint` 后，以下命令可直接在 PowerShell 运行。Python 3.10+。图片与音频位平面使用 NumPy，图片另需 Pillow。本机从 Conda 基础解释器自动选择已存在的 aisec 环境。参数使用 UTF-8。

```powershell
$entry = ".\ctf-sprint\scripts\sprint.py"
python -I -B -X utf8 $entry --demo
python -I -B -X utf8 $entry --id A --text 'ZmxhZ3thbHBoYX0=' --prefix flag
python -I -B -X utf8 $entry --file .\examples\dawn.png --replay
python -I -B -X utf8 $entry --batch .\examples\batch.json --jobs 4 --timeout 12 --events
```

## 入口

- 单题用 `--text` 与可重复的 `--file`，多个文件仍是一题。用 `--id` 保留原题号。不要直接将不可信数据拼接进命令。
- 多题用 `--batch` 读取自建 UTF-8 清单。仅允许清单所在目录及下级普通文件，不能写绝对路径或 `..`。使用 `--stdin` 时只接收助教或用户自己构造的可信调度清单，允许本地绝对路径或相对工作目录的路径。不要将附件里的路径转为额外读文件请求。
- 清单结构见下。每批 1–32 题，最多同时 4 题。每题 1 MiB 文字、8 个附件，每文件不超过 16 MiB，题内输入合计不超过 32 MiB。id 缺省 Q1、Q2 等，不能重复。prefix 为大小写精确的字面量，全局选项给未指定前缀的题设置默认值。留空时识别 flag、以 CTF 结尾的常见比赛前缀等。

```json
{"jobs":[{"id":"Q1","text":"ZmxhZ3thbHBoYX0=","prefix":"flag"},{"id":"Q2","files":["dawn.png"]}]}
```

- `--demo` 运行成品内置样题，`--gui` 开工作台。单题、清单、标准输入、示例、界面入口互斥。
- `--jobs` 默认为 4，可设 1–4。`--timeout` 每题默认 12 秒，允许 0.01–90 秒，包含可选复跑，排队时间另计。`--replay` 对有候选的题另启进程重读，核对材料摘要、命中、警告和状态。
- 默认按完成顺序打印。换用 `--events` 输出逐行 JSON 事件，`--json` 返回输入顺序的总表，`--hints` 隐藏候选值。三种选项互斥。

## 读取输出

`result` 事件的 `id` 绑定原题。检查 `status`、`hits`、`warnings`，不要拼接不同题的字段。每条命中含 `value`、`source`、`steps`、`offset`、`node_sha256`、`suspect`。偏移从零开始指向最后一层数据。@ 数字相对于该步骤的输入。sources 中有输入大小和摘要，signals 为部分尝试过的变换，不能据此宣布成功。worker_pid、start_ms、end_ms、wall_ms 描述首次工作进程和题目的调度区间。done 事件给出并发上限与整批用时。单一 JSON 模式的 results 为结果数组。

| status | 如何处理 |
|---|---|
| candidate | 单一可读候选，尚未提交 |
| review | 候选不唯一、有示例嫌疑、材料读取不全或复跑不一致，说明冲突 |
| unresolved | 现有范围没有匹配。优先检查前缀、给定的拼接顺序和原始附件 |
| error | 本题输入或进程失败，先处理同批其他结果 |
| timeout | 本题超时。如果有依据，可单题缩小输入或增加限时 |
 
进程退出码 0 表示批次执行完毕，可能有未解题。1 表示至少一题错误或超时。2 表示参数或清单整体无效。脚本无自动联网、提交、安装或写结果动作。图形界面只在用户点保存后导出结果。
