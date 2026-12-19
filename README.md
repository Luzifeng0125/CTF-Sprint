# CTF-Sprint

离线 CTF 训练解题助手。可一次并行分析 1 到 4 道本地训练题，返回候选 flag 和可复核出处。工作台不调用大模型，也不需要 API 密钥。

## 能做什么

- 识别常见编码、压缩包、图片文本块与最低位、明文抓包中的候选
- 按题隔离输入和证据，支持提示模式与复跑核对
- 提供命令行、Windows 图形工作台，以及可给聊天助教使用的技能说明

处理范围是你指定的离线训练材料。程序不连接目标、不运行题目附件、不做攻击或自动交旗。

## 环境

- Python 3.10 或更高版本
- 图片与音频位平面需要 `Pillow` 和 `NumPy`

```powershell
python -m pip install -r requirements.txt
```

## 马上使用

在本仓库根目录运行：

```powershell
python -I -B -X utf8 .\ctf-sprint\scripts\sprint.py --demo
python -I -B -X utf8 .\ctf-sprint\scripts\sprint.py --id A --text "ZmxhZ3thbHBoYX0=" --prefix flag
python -I -B -X utf8 .\ctf-sprint\scripts\sprint.py --file .\examples\dawn.png --replay
python -I -B -X utf8 .\ctf-sprint\scripts\sprint.py --batch .\examples\batch.json --jobs 4 --timeout 12 --events
```

Windows 也可双击 `start.cmd` 打开四题并行工作台。

## 目录

| 路径 | 作用 |
|---|---|
| `ctf-sprint/` | 技能说明、调用约定与分析脚本 |
| `examples/` | 四道自制练习题 |
| `tests/` | 自动检查、计时与答案表 |
| `start.cmd` | Windows 工作台入口 |
| `研究与使用手册.md` | 完整使用说明、调研与实测记录 |

更细的参数、返回值和边界见 [调用说明](ctf-sprint/references/invocation.md) 与 [研究与使用手册](研究与使用手册.md)。
