# niri 桌面操控

本机 GUI 自动化三条腿：`niri msg`（窗口/工作区）+ `grim`（画面）+ 注入（键盘 `wtype`，鼠标优先 wlr 虚拟指针绝对坐标）
脚本在 `scripts/`，先体检再动手

```bash
S=~/.dsh/skills/niri-desktop/scripts
$S/desk.py verify        # 环境 + niri 能力 + 虚拟指针编译自检
```

## 存放位置（跨 agent 共享）

本体在 `~/.agents/skills/niri-desktop`（chezmoi 管理，源在 `~/.local/share/chezmoi/dot_agents/skills/niri-desktop`，改源再 `chezmoi apply`），各工具用软链指过来

| 工具 | 软链路径 |
|---|---|
| DSH | `~/.dsh/skills/niri-desktop` |
| opencode | `~/.config/opencode/skills/niri-desktop` |
| WorkBuddy | `~/.workbuddy/skills/niri-desktop` |

## 能力矩阵

| 需求 | 命令 | 通道 | 覆盖 |
|---|---|---|---|
| 截图 | `desk.py shot out.png [--crop x0,y0,x1,y1] [--cursor] [--scale N] [--output NAME]` | `grim` | 全输出 |
| 列窗口/输出 | `desk.py windows [--app X] [--json]` / `desk.py outputs [--json]` | niri IPC | 全部 |
| 切窗口/工作区 | `desk.py focus --id N` / `focus --app X` / `focus-ws N` | niri IPC | 全部 |
| 搬窗口不打断用户 | `desk.py move-ws N --id M [--no-follow]` | niri IPC | 全部 |
| 绝对移动/点击 | `desk.py mouse-move X Y --app A [--id N]` / `click X Y --app A [--id N] [--button left\|middle\|right]` | `zwlr_virtual_pointer_manager_v1` v2 | Wayland 原生 + XWayland |
| 拖动 | `desk.py drag X1 Y1 X2 Y2 --app A [--id N] [--button left\|middle\|right] [--steps N]` | 虚拟指针按下移动松开 | 全部 |
| 截图选项定位 | `option_circles.py IMAGE [--x0 N --x1 N --y0 N --y1 N] [--json]` | PIL + numpy 像素检测 | 截图内的单选圈/多选方框 |
| 滚轮 | `desk.py scroll N --at X,Y --app A [--id N]` | 同上 | 全部 |
| 打字（ASCII） | `desk.py type "text" --app A [--id N] [--enter]` | `wtype` | 全部 |
| 中文/任意文本 | `desk.py paste "中文" --app A [--id N] [--enter]`，type 遇非 ASCII 自动走这条 | `wl-copy` + Ctrl+V | 全部 |
| 快捷键 | `desk.py key ctrl shift F10 --app A [--id N] [--repeat N]` | `wtype` | 全部 |
| 光标位置 | `desk.py cursor`（上次 commanded）/ `cursor --source x11` | 状态文件 / XQueryPointer | 见下 |
| X11 窗口几何 | `desk.py xwin [--match 名称]` | Xlib | 仅 XWayland |
| 备用相对鼠标 | `uinput_mouse.py move DX DY / click / scroll N` | uinput | 全部，无守卫且落点不准 |

`X Y` 为全局逻辑坐标，与 1920x1080 全屏截图原像素一一对应，多输出按 `outputs` 的逻辑几何自动换算

## 硬规则

1. **注入必须带焦点断言**，`type`/`paste`/`key`/`click`/`mouse-move`/`scroll` 都要求 `--app` 或 `--id`，`desk.py` 每次注入前查 `focused_window()`，id 或 app_id 不符直接 abort 且不发送任何事件；确需裸跑才加 `--force`
2. **未经用户明确同意，不动光标不点任何窗口**，验证鼠标只打自起的靶子或空工作区
3. **优先键盘**，坐标需要截图确认；快捷键配合窗口校验可断言
4. **截图前把目标窗口搬到专用工作区**，避免把用户聊天/密钥/隐私拍进产物；**grim 默认不拍光标**，要确认指针外观加 `--cursor`
5. **一次只做一件事**，每步之间截图确认状态，不靠 sleep 猜
6. **提交/删除/支付类按钮只点一次**，点完先看画面，超时或没变化禁止自动重复提交
7. **收工恢复现场**（工作区、窗口位置、光标位置）

## 配方

```bash
# 1. 目标窗口搬专用工作区再截图（不打断用户正在看的那个）
$S/desk.py move-ws 4 --id 10
$S/desk.py focus --id 10
$S/desk.py shot ~/tmp/page.png
$S/desk.py shot ~/tmp/btn.png --crop 1300,640,1480,720 --scale 2

# 2. 点网页按钮（坐标从全屏截图读，先确认焦点是浏览器）
$S/desk.py state
$S/desk.py click 1385 677 --app app.zen_browser.zen
# 指针没把握时带光标截图核对
$S/desk.py shot ~/tmp/after.png --cursor

# 3. 键盘输入
$S/desk.py click 600 400 --app app.zen_browser.zen   # 先聚焦输入框
$S/desk.py type "abc123" --app app.zen_browser.zen --enter
$S/desk.py paste "中文答案" --app app.zen_browser.zen  # 非 ASCII 走剪贴板粘贴
$S/desk.py key ctrl a --app app.zen_browser.zen       # 全选后 paste 可替换旧内容

# 4. 中文网页表单
# 选项/勾选点之前先截图看当前状态，避免把已勾的取消
# 下一题用滚动或 Ctrl+F 定位，页面缩放 Ctrl+0 / Ctrl+plus
# 浏览器快捷键：ctrl f 查找、alt left 后退、ctrl t 新标签

# 5. 整卷预览作答（超星等考试页）
# 右上「整卷预览」能一次显示多题并直接勾选，答案与主卷同步
$S/desk.py shot ~/tmp/paper.png
python3 $S/option_circles.py ~/tmp/paper.png   # 输出每组的 y 坐标与选中态 0/1
$S/desk.py scroll -3 --at 1000,600 --app app.zen_browser.zen  # 一次约翻 2-3 题，滚完重新检测 y
# 交卷前看右侧题号面板: 蓝色=已作答，白色=未作答
# 交卷确认框提示「还有未做完的单选题」时先取消，按面板白块找漏题补上

# 6. 手动点 xwin 标的 X11 窗口（如 IDEA）
$S/desk.py xwin --match 项目名
$S/desk.py click 640 400 --app jetbrains-idea
```

## 坑

- **XQueryPointer 在 Wayland 原生命中时失真**：Zen/ghostty/QQ 等窗口上 `desk.py cursor --source x11` 会停在旧值，不要拿它算位移；用 `desk.py cursor` 的 commanded 记录或 `shot --cursor`
- **wtype 打不了中文等非 ASCII**：keymap 里没有的字符会失败；desk.py 的 type 自动改走 `wl-copy` + Ctrl+V，粘贴后尽量恢复原文本剪贴板，非文本剪贴板不会恢复
- **虚拟指针按输出映射**：坐标是输出内局部坐标，extent 传输出逻辑宽高，niri 用 `x*width/extent` 换算，`x==extent` 会落到屏幕外，desk.py 已拒绝越界
- **多输出/缩放**：desk.py 按 `niri msg --json outputs` 的逻辑矩形选输出并换算，只支持 transform Normal
- **虚拟指针销毁后光标留在最后位置**，但每次点击仍显式发送绝对坐标，不依赖缓存
- **niri 滚轮顺序**：26.04 需要 `axis_discrete` → `axis_source` → `frame`，先发 axis_source 可能丢事件（wlr_pointer.c 已按此实现）
- **uinput 相对位移不可靠**：有 libinput 加速，旧代码还有分步 int 截断丢像素（已修为累计差分），只作备用
- **用户点别的窗口会切走工作区**：DSH 聊天窗一被点，焦点就离开浏览器，注入前的守卫会拦住，重新 focus 目标窗口再继续
- **wl-copy 会覆盖剪贴板**且触发 clipse 记录，含隐私文本时注意
- **niri JSON 的 `workspace_id` 是 id 不是 idx**，`focus-workspace` 用 idx，两者不等
- **`pkill -f 关键词` 会匹配到自己这条命令行**，用 `pgrep -f "x[m]essage"` 这类括号技巧
- **Wayland 原生窗口的鼠标只能走虚拟指针/uinput**，XTEST 只对 XWayland 客户端有效

- **多选题点击选项文字区域更稳**：点圆圈偶尔丢事件，点完用 `option_circles.py` 或截图确认选中态再翻页，已选的不要再点
- **滚动步长不固定**：每滚一次先重新截图检测 y 坐标，别沿用上一屏坐标，本喵在考场就那样误点过一题
- **wl-copy 会 fork 并持有 stdout/stderr 管道**：Python 用 `capture_output=True` 等 EOF 会永久卡住，必须把子进程输出接 `/dev/null`（desk.py paste 已按此实现）
- **中文粘贴后要核对输入框**：`wl-copy` + Ctrl+V 在浏览器里可用，但替换旧内容依赖 Ctrl+A 全选，粘贴后看一眼画面再提交
- **交卷前查未作答**：题号面板白色=未作答，预览与主卷同步，确认框警告未做完时先取消补漏

## 构建与依赖

- `scripts/wlr_pointer.c` + `scripts/wlr-virtual-pointer-unstable-v1.xml`（来自 wayland-protocols-wlr，MIT）
- 首次运行自动用 `wayland-scanner` + `gcc` 编译到 `~/.cache/niri-desk/`，依赖 `wayland-client` 开发包
- 需要 `grim`、`wtype`、`wl-copy`/`wl-paste`、`niri`、`python3`（裁剪才用 PIL）
- 2026-12-23 实测：niri 26.04 广告 `zwlr_virtual_pointer_manager_v1 v2`，绝对定位 (640,360) 误差不到 1px，真实网页（超星考试）上 click/drag/scroll/勾选走通，ASCII 输入在 GTK Wayland 靶窗通过，中文粘贴通道已接 wl-copy（修掉管道等待卡死），提交前用截图核对文本

## 安全检查清单

- `/dev/uinput` 本机是 0666，任何同用户进程都能造虚拟鼠标，属安全口子，建议 `chmod 660` + `input` 组
- 截图与注入都不弹授权窗，agent 的边界靠审批策略与 `AGENTS.md` 规则守
- 敏感操作（提交试卷、删除、支付）单次发送并人工核对页面结果
