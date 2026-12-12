---
name: niri-desktop
description: 在 niri/Wayland 桌面上截图、切工作区、搬窗口、注入键盘与鼠标，用来驱动图形界面应用（IDEA、浏览器等）或产出 GUI 截图证据；纯命令行任务不要用它
whenToUse: 需要 GUI 截图、需要在 IDE 或浏览器里点按/输入、需要把窗口搬到独立工作区再截图、需要验证键鼠注入是否真的到达客户端时
metadata:
  author: nanoMuse
  version: "1.0.0"
---

# niri 桌面操控

本机 GUI 自动化只有三条腿：`niri msg`（窗口） + `grim`（画面） + 注入（`wtype` 键盘、XTEST/uinput 鼠标）
所有脚本在 `scripts/`，先体检再动手

```bash
S=~/.dsh/skills/niri-desktop/scripts
$S/desk.py verify        # 环境 + compositor 能力 + 光标位置
```

## 存放位置（跨 agent 共享）

本体在 `~/.agents/skills/niri-desktop`，各工具用软链指过来，改一处全部生效

| 工具 | 软链路径 |
|---|---|
| DSH | `~/.dsh/skills/niri-desktop` |
| opencode | `~/.config/opencode/skills/niri-desktop` |
| WorkBuddy | `~/.workbuddy/skills/niri-desktop` |

新工具接进来只要一条 `ln -sfn ~/.agents/skills/niri-desktop <它的 skills 目录>/niri-desktop`
Qoder / Trae / Antigravity 这类没有 skills 目录的，靠 `~/AGENTS.md` 第 10 节找到这条路径

## 能力矩阵

| 需求 | 命令 | 通道 | 覆盖 |
|---|---|---|---|
| 截图 | `desk.py shot out.png [--crop x0,y0,x1,y1]` | `wlr-screencopy` | 全输出 |
| 列窗口/找 id | `desk.py windows [--app 名字]` | niri IPC | 全部 |
| 切窗口/工作区 | `desk.py focus --app X` / `focus-ws N` | niri IPC | 全部 |
| 搬窗口不打断用户 | `desk.py move-ws N --id M --no-follow` | niri IPC | 全部 |
| 打字 | `desk.py type "文本" --app X [--enter]` | `zwp_virtual_keyboard` | 全部 |
| 快捷键 | `desk.py key ctrl shift F10 --app X` | 同上 | 全部 |
| 鼠标（X11 客户端） | `desk.py click X Y --app X` / `mouse-move` | XTEST | 仅 XWayland，motion+button 实测通过 |
| 查 X11 窗口坐标 | `desk.py xwin [--match 名称]` | Xlib | 仅 XWayland |
| 鼠标（Wayland 原生） | `uinput_mouse.py move DX DY / click / scroll N` | uinput | 全部，move+click 实测通过（scroll 未测） |

`zwlr_virtual_pointer_manager_v1` v2 本机已广告，是协议层的正规鼠标通道，但系统没有现成 CLI，当前用上面两条替代

## 硬规则

1. **注入必须带焦点断言**，`desk.py` 的 `type`/`key`/`click` 都要求 `--app`，焦点不符直接 abort，绝不盲打
2. **没拿到用户明确同意，不动光标不点任何窗口**，验证鼠标只能打自己起的靶子（`scripts/x11_probe.c`）或空工作区
3. **优先键盘**，坐标不可断言，快捷键 + 窗口标题校验可以断言
4. **截图前切到专用工作区**，否则会把用户的聊天、密钥、隐私拍进产物
5. **一次只做一件事**，每步之间截图确认状态，不要靠 sleep 猜
6. **收工恢复现场**，工作区、窗口位置、光标位置要还原

## 配方

```bash
# 1. 把目标窗口搬到专用工作区，再切过去截图（不打扰用户正在看的那个）
$S/desk.py move-ws 3 --app jetbrains-idea --no-follow
$S/desk.py focus-ws 3
$S/desk.py shot ~/tmp/shot.png
$S/desk.py focus-ws 1        # 切回用户原来的工作区

# 2. 键盘驱动（以 IDEA 为例）
$S/desk.py focus --app jetbrains-idea
$S/desk.py key alt F12 --app jetbrains-idea          # 开/聚焦终端
$S/desk.py type "java src/Main.java" --app jetbrains-idea --enter

# 3. 鼠标点 X11 客户端（先拿坐标）
$S/desk.py xwin --match 我的窗口
$S/desk.py click 640 400 --app jetbrains-idea

# 4. 鼠标点 Wayland 原生窗口（相对位移，先看光标在哪）
$S/desk.py cursor
$S/uinput_mouse.py move 120 -40
$S/uinput_mouse.py click

# 5. 鼠标自检靶子（点中会打印 BUTTON 事件）
gcc -O2 -o /tmp/x11_probe $S/x11_probe.c -lX11
/tmp/x11_probe 500 360 &        # 另开终端
$S/desk.py xwin --match dsh-mouse-probe
$S/desk.py click <center> --force
```

## 驱动 IDEA 拍截图（实战踩过的）

- `idea <文件>` 在已运行实例里开文件，之后轮询 `desk.py windows --app jetbrains` 的标题出现类名再做下一步，别用固定 sleep
- 终端：`Alt+F12`；清屏 `Ctrl+L`；回文件头 `Ctrl+Home`；运行 `java src/x/Y.java`（JDK 17 单文件源码启动，不用先 javac）
- 回编辑器焦点用 `Shift+Escape`（隐藏工具窗）

## 坑

- **IDEA 2026.3 改了 Escape 语义**，Escape 发给 shell 不再回编辑器，按老语义写会把命令打进源码
- **`Alt+F12` 是"聚焦↔隐藏"切换**，不是单纯显隐，连按两次会把终端关掉
- **编辑器字号 24pt** 时一屏只有 23 行，超长行右侧会被窗口裁掉，长文件截图必然不全
- IDEA 的背景图会从编辑器透出来，截图会带上（属用户主题，不要改他的设置）
- **niri JSON 的 `workspace_id` 是 id 不是 idx**，`focus-workspace N` 用的是 idx，两者不等
- **`pkill -f 关键词` 会匹配到自己这条命令行**，把自己杀掉，用 `pgrep -f "x[m]essage"` 这类括号技巧
- `ydotool` 装了但 `ydotoold` 没起，用不了；要就用 `uinput_mouse.py`
- **uinput 设备有生命周期**，`UI_DEV_CREATE` 后要等 ~250ms 才能收事件，销毁前还要留 ~350ms，否则 compositor 会丢掉最后一批事件（点不动就是这么来的）
- **点前必须再确认一次目标可见**，niri 的工作区可能在几秒内被用户切走，靶子不在前台时点击会打到用户的窗口上（本喵踩过两次，靠截图查目标像素 `all(c>235)` 才守住）

## 安全检查清单

- `/dev/uinput` 本机是 `crw-rw-rw-`，任何同用户进程都能造虚拟鼠标，属安全口子，建议 `chmod 660` + `input` 组
- 截图与注入都不弹授权窗，agent 的边界靠审批策略与 `AGENTS.md` 规则守
