# 配置记忆

本文件作为 AI 代理的实时上下文缓冲区，记录系统配置当前状态、活跃任务与环境关键事实，确保会话间平滑交接
结构：最近动态 → 归档索引 → 设备 → 桌面环境 → 项目 → 安装与服务 → 已弃用/已删除 → 踩坑速查
维护约定：最近动态只留近一周与仍在进行中的条目，滚出窗口的整段原文搬进当年卷 `~/MEMORY-archive-<年份>.md`（分卷索引见 `~/MEMORY-archive.md`）

## 最近动态

- **一加 15T 跑通 Shizuku+ 与 Dhizuku 设 DO 的卡点 (2026-12-12)**:
  - **系统现状**：15T 已 OTA 到 `PLZ110_17.0.1.200(CN01)`（旧记 17.0.0.107 已过时），仍原厂未解锁，`ro.build.version.sdk=37`
  - **Shizuku+ 启动成功**：`af.shizuku.plus.api`（Shizuku+ 13.7.0.r3511，源自 thedjchi/Shizuku 分支）的服务器 `shizuku_plus_server` 已以 shell uid 常驻（pid 13511），logcat 标签 `ShizukuPlus:BinderSender` 可见各 App 取 binder，管理器本体 `u0_a514`
  - **启动手法**：先单独跑 `adb tcpip 5555`，**等 adbd 重启完**再单独跑 `adb shell LD_LIBRARY_PATH=<apk>/lib/arm64 <apk>/lib/arm64/libshizuku.so`（可加 `--tcp`）；**严禁 `adb tcpip 5555 && adb shell …` 串行**，adbd 重启会撕掉 USB transport，后者必报 `error: closed`（截图第一条报错的真因，不是 Shizuku 缺陷）
  - `--tcp` 仅配置 adbd 的 TCP 模式（读 `service.adb.tcp.port` / `persist.adb.tcp.port`）；shell 无权写 `persist.*`，故重启后 5555 不自留，需 PC 重跑 `adb tcpip 5555` 或用 App 的无线调试配对（无 Wi-Fi 不可用）
  - **Dhizuku 2.13.1 设 DO 两道闸**：① `several users`：ColorOS 预建 5 个 `android.os.usertype.profile.CLONE` 空壳用户 995~999（里面只有 gms/webview 等系统包），已用 `pm remove-user` 清掉，注意该命令会先回 `Error: couldn't remove user id` 再异步生效，必须轮询 `pm list users` 确认；② `some accounts`：AOSP adb 分支要求 `hasIncompatibleAccountsOnAnyUser()==false`，本机 6 个账户（Google/淘宝/GitHub/小红书/QQ邮箱/Twitter）都没带 `FEATURE_DEVICE_OR_PROFILE_OWNER_ALLOWED`
  - **走过的弯路**：单独 `settings put secure user_setup_complete 0` 无效（DPM 的 `updateUserSetupCompleteAndPaired` 一旦置真就单向锁定、忽略回写）；冻结 6 个账户 App 后**不重启**直接试 `dpm` 仍报 `some accounts`（DPM 的 `mHasIncompatibleAccounts` 是缓存，冻结不触发重算），社区口径「冻结+重启」本机未再验，因为已找到更干净的方案；`cmd account` 只有 instant-service 子命令，adb 无删账户 CLI
  - **最终解法（2026-12-12 20:20 完成，未删账户、未冻结）**：用 DPM 隐藏 binder 方法 `forceUpdateUserSetupComplete(int userId)` 把 `mUserSetupComplete` 缓存刷成 false，于是 `checkDeviceOwnerProvisioningPreConditionLocked` 里 `hasUserSetupCompleted()` 为假，用户数与账户两道检查整段跳过；该方法要求 `MANAGE_PROFILE_AND_DEVICE_OWNERS`，`com.android.shell` 恰好 `granted=true`；必须配合 `settings put secure user_setup_complete 0` 一起用（光改设置不生效）
  - **可复用工具**：`~/tmp/dpmbridge/src/com/shift/research/SetupStateBridge.java`（纯反射：`ServiceManager.getService("device_policy")` + `IDevicePolicyManager$Stub.asInterface` + `getMethod("forceUpdateUserSetupComplete", Integer.TYPE)`），用 `~/Android/Sdk/build-tools/36.1.0/d8 --min-api 31` 出 dex 推至 `/data/local/tmp/dpm_bridge.dex`；执行 `CLASSPATH=/data/local/tmp/dpm_bridge.dex app_process /system/bin com.shift.research.SetupStateBridge force-update 0`，**第二个参数是 userId 不是布尔值**（本喵误传 1 在 device_policy 里留了条 user 1 的脏数据，无实际用户、无影响）
  - **实跑序列**：`settings put secure user_setup_complete 0` → force-update 0 → `dpm set-device-owner com.rosan.dhizuku/.server.DhizukuDAReceiver` → 立刻 `settings put secure user_setup_complete 1` → force-update 0 还原；结果 `User 0: admin=com.rosan.dhizuku/.server.DhizukuDAReceiver,DeviceOwner`、`provisioningState=3`，`device_provisioned=1` 与 `user_setup_complete=1` 均已复原
  - **DO 副作用**：设 DO 时系统自动加 `no_add_private_profile` / `no_add_managed_profile` / `no_add_clone_profile` 三条用户限制（应用分身、新建用户、工作资料会被拦，免 Root 解不掉）；Dhizuku 进程 `u0_a522` 存活、provider `com.rosan.dhizuku.server.provider` 注册正常，PackageManager 甚至拒绝 suspend 它
  - **待办**：重启后验 Dhizuku DO 是否随开机可用（ColorOS 省电可能杀进程，必要时给 Dhizuku 加后台白名单）；若要恢复应用分身需解锁 root 后清 `no_add_clone_profile`
  - **Shizuku / DO 边界（2026-12-12 补）**：Shizuku 是 shell/root 身份中继，Dhizuku 是 DO 身份，两者不可互换，DO 执行不了命令/装包/读写文件，所以「只吃 shell 的软件」加 Dhizuku 后端也没用；Shizuku+ 的 device-admin XML（`res/pO.xml`）不含 `<support-transfer-ownership/>`，AOSP `DPM.transferOwnership` 必拒（截图里 `Provided target does not support ownership transfer` 的根因，`DeviceAdminInfo.supportsTransferOwnership()` 只认该空标签）；Shizuku+ 自带 `assets/compat.apk`（Compat Hub，包名 `moe.shizuku.privileged.api`，转发给 Shizuku+，本机**未装**，装它才能让只认原版包名的 Shizuku 软件识别 Shizuku+）与 `assets/dhizuku_compat.apk`（`af.shizuku.plus.dhizuku`，抢 `com.rosan.dhizuku.server.provider`，**不可与真 Dhizuku 同装**）
  - **DSH Go 1.8.2 后端**：`io.github.ccch1mneyyy.dsh_app` 三种 shell 后端：Shizuku、**Sui**（字符串「未检测到可用的 Shizuku / Sui 接口」）、**无线调试自配对**（`ShellAdbBackend` + `DshAdbPairing`，muntashirakon adb 库，带 `127.0.0.1` 回环回退；UI 文案「无线调试配对」「6 位配对码」「未连接本机 adbd」）；无 root 后端、无 Dhizuku；它还会 `adb shell pm grant` 给自己授 `WRITE_SECURE_SETTINGS`
  - **ColorOS 17.0.1.200 掐了 adb shell 的授权通道**：`pm grant`（连运行时权限 POST_NOTIFICATIONS 都拒）报 `grantRuntimePermission: Neither user 2000 nor current process has android.permission.GRANT_RUNTIME_PERMISSIONS`，`appops set` 报 `MANAGE_APP_OPS_MODES`；但 `dumpsys package com.android.shell` 里这两项都是 `granted=true`，且 `settings put` / `pm disable-user` / `pm remove-user` 全正常 → 依赖 Shizuku 预授权限或改 appops 的工具在这台机器上会失灵，别当成 App bug
  - **临时 shell 通道（无 Wi-Fi 时）**：PC 跑 `adb tcpip 5555` 后 adbd 在 `0.0.0.0:5555` 监听，未重启前本机任意 App 可连 `127.0.0.1:5555`（DSH Go 自连接 ADB 即可用，不需要 Shizuku 也不需要 Wi-Fi）；重启即失效，除非 Wi-Fi 无线调试或 root；root 后可用 Sui 让 DSH Go 免操作自启
  - **软件能力对照（实测）**：Dhizuku 生态——InstallerX Revived 有完整 `com.rosan.dhizuku.aidl.IDhizuku` 客户端、MT 管理器 2.26.7 有 `apk_installation_dhizuku` 安装后端、Hail/OwnDroid 支持 Dhizuku 冻结/停用；只吃 shell 的——DSH Go、MT 的 shell 操作、Termux rish，必须 ADB/root
  - **旁注**：Shizuku+ 自带 Dhizuku Mode（`DhizukuProvider` 给授权 App 代理 DO binder）与 `dhizuku_compat.apk`，但仍依赖 Shizuku 存活，解决不了重启后无 Wi-Fi；APK 内 `assets/knowledgebase/` 是作者文档（wireless_debugging_setup / terminal_rish_setup），拉包副本在 `~/tmp/shizuku-apk/`
  - **副作用**：清掉 5 个 MultiApp 克隆档后 ColorOS 应用分身暂无预建档（真要用时会重建），若 DO 已设成功则无影响

- **桌面自动化 skill 落地 (2026-12-12)**:
  - 新增跨 agent 共享 skill `~/.agents/skills/niri-desktop`（`SKILL.md` + `scripts/desk.py`、`uinput_mouse.py`、`x11_probe.c`；DSH / opencode / WorkBuddy 的 skills 目录均为指向它的软链），并在 `~/AGENTS.md` 增第 10 节写明强规则；AGENTS.md 与 MEMORY.md 均走 chezmoi 源文件再 apply，skill 目录不进 chezmoi（与 grill-me 一致）
  - **实测能力**: niri 26.04 广告 `zwlr_virtual_pointer_manager_v1 v2`、`zwp_virtual_keyboard_manager_v1 v1`、`zwlr_screencopy_manager_v1 v3`；`/dev/uinput` 为 666 且用户在 `input` 组，造虚拟鼠标可行（C 探针创建/销毁已验证）；XTEST（libXtst 1.2.6，走 XWayland `:0`）与 uinput 的 motion/click 均用自建靶子窗口 `scripts/x11_probe.c` 端到端验证通过（靶子收到 `BUTTON 1`），uinput 需 `UI_DEV_CREATE` 后等 250ms、销毁前留 350ms，否则末批事件被丢
  - **命令行记忆**: `desk.py verify|state|windows|focus|focus-ws|move-ws|shot|type|key|click|mouse-move|cursor|xwin`，全部带焦点守卫，`type`/`key`/`click` 必须给 `--app`
  - **踩坑**: IDEA 2026.3 把 Escape 改成发给 shell（回编辑器焦点改 `Shift+Escape`）/ `Alt+F12` 是聚焦-隐藏切换不是单纯显隐 / 编辑器字号 24pt 一屏 23 行且长行被裁 / niri JSON 的 `workspace_id` 是 id 不是 idx / `pkill -f` 会连自己一起杀
  - **待办**: `/dev/uinput` 收紧到 `660 root:input`（udev 规则 60-uinput.rules），需用户 sudo 执行

- **节奏医生帧数骤降根治 (2026-12-12)**:
  - **决定性修复**：Steam 774181 `Rhythm Doctor`（Unity 6.0.3 原生 Linux 版）开局帧数极低，Steam 启动选项加 **`-force-vulkan`** 后彻底恢复；根因是 Unity 6 在 Linux 默认落 OpenGL Core（`Player.log` 里 `kGfxThreadingModeClientWorkerNativeJobs is not supported on OpenGL Core`，丢掉新渲染线程模型），改 Vulkan 后正常；该 build 的 `strings UnityPlayer.so` 含 `force-vulkan` 与 `vkCreateInstance`，参数有效；Vulkan 下 Unity 仍把设备 0 选为核显（`deviceType=1 Intel ADL GT2`），未跨 GPU 拷贝
  - **首轮误判（留作判据）**：先怀疑 niri 全局规则的 `opacity 0.98` + `blur true`，实测核显 `gt_act_freq_mhz` 全程趴在 300MHz 最低档 → 帧不是 GPU 卡的，模糊并非元凶；但仍确认它是真漏项（见下）
  - **niri 漏项（已修）**：原生 Linux 移植的窗口类就是产品名本身（xwayland-satellite 日志 `wm_class: Some("Rhythm Doctor")`），旧豁免名单只有 `steam_app_.*` / `pbz[.]exe` / `OLGame.*` / `Outlast.*`，节奏医生整窗落进全局模糊；已在 `~/.config/niri/config.kdl` 全局规则加 `exclude app-id="Rhythm Doctor"`、游戏规则加同名 `match`，实测窗口 `tile=[1920,1080] win=[1920,1080] off=[0,0]` 为 1:1 全屏
  - **t87lightd 白烧一核（已修）**：键盘重新枚举后老 evdev fd 在 `select()` 里永久可读、`read` 抛错只 `continue` → 纯忙等 100% 单核（累计 CPU 23h55m/24h 开机时长）；`KeyReader._run` 改为读到空/报错即摘除并关闭该 fd、fds 全空则重新扫节点，重启后降到 ~5%
  - **待观察**：niri `frame_clock` 每天约 4.1 万条 `got a 2+ early VBlank`（今日 ERROR 计数里仅此一类），暂未定位，与 eDP-1 的 VRR 相关嫌疑，不影响游戏帧数

- **一加平板 2 Pro 升级 ColorOS 17 并恢复 Root (2026-12-09)**:
  - **包获取**：之前平板端 `pm disable` 停用了 `com.oplus.ota`、`com.oplus.romupdate`、`com.oplus.cota`、`com.oplus.upgradeguide`（已恢复启用）；官方正式通道对 `16.0.9.400` 仅推 `16.0.10.600`，通过 `roms.danielspringer.at/api/ota.php?model=OPD2413` 查得最新尝鲜全量包 `OPD2413_17.0.0.103(CN01)`（`OPD2413_11.F.33_2330_202611050127`，8568078658 字节，MD5 `e08a8f50a437f32f57a027c8d87969d3`），携带 `userId: oplus-ota|16001011` 从 OPPO CDN 直链拉取并校验通过，断网 + 清「软件更新」数据解锁「本地安装」后完成升级（活动槽位切至 `_b`）
  - **Root 恢复**：提取新版原厂 `boot.img`（96MB）与 `init_boot.img`（8MB）归档至 `~/刷机/一加平板2Pro/原厂备份/17.0.0.103/`；ColorOS 17 原厂内核仍为 `6.6.118-android15-8`；使用 `KowSU Pro v3.3.0-99` (`libksud.so`) 在 LKM 模式（`--kmi android15-6.6`）修补 `init_boot.img`，并用 `avbtool` 重建 8MB 合法 AVB 2.0 Hash Footer 产出 `~/刷机/一加平板2Pro/镜像准备/kowsu_init_boot_17.img`；通过 `adb reboot fastboot` 进入 `fastbootd` 刷入 `init_boot_b` 成功恢复 Root（保留原厂 `boot_b` 内核，暂未刷定制内核，故暂无 SuSFS）
  - **核验与待办**：`znctl status`（`android_sdk=37`, `enforce_denylist=0`, `KernelSU 35700`）、`ksud feature list`（`su_compat`/`kernel_umount`/`adb_root`/`selinux_hide`/`avc_spoof` 全开）、`android-hide-app -s c84b9192 -l`（`com.tencent.tmgp.dfm` 正常继承）、`zygisk_vector/service.sh` 已修正为 `unshare -m`、`service.d/*.sh` 执行位完好；`zygisk_vector`、`material_you_for_coloros`、`google_pixel_fonts` 保持 `disable` 暂关待逐一验兼容，确认系统稳定后可清理 `~/tmp/ota-dl/OPD2413_17.0.0.103_CN01.zip` 与平板 `/sdcard/Download/OPD2413_17.0.0.103_CN01.zip`（合计 ~16GB）

- **2v2 足球排位赛混合架构项目 Phase 0/1/2 进展与线上摸底 (2026-12-08)**:
  - 项目路径 `~/Projects/meow-soccer-2v2`，已初始化 Git 仓库与 Python 3.12 `.venv`（`numpy` + `torch==2.15.0+cpu`），官方 `kit/` 已通过 `build.py --init` 编译就绪；同时全局安装 `google-colab-cli`（v0.8.1，OAuth 已授权 `lanrhyme.qwq@gmail.com`）
  - **Phase 0 精确物理底座**：`src/features.hpp`（90 维特征，`build/libfeat.so` 已加 OpenMP 供 Python 位级对齐）、`src/physics_skills.hpp`（精确 `exact_tau` / `steer_in_steps`、`dt_ko=8` 开球狙击、`65` 步长球轨迹与 2 阶前瞻、防乌龙、反驻扎破笼、新增 `solve_best_shot`）及 `src/bot_phase0.cpp`
  - **Phase 1 云端 BC + Value 预训练与 BMP `int8` AVX2 导出**：抓取 Top-10 对局 22 场解析为 `data/bc_dataset.npz`（3,164 序列 × 64 步，202,420 有效帧）；在 Colab Tesla T4 上训完 177,198 参数 `HybridActorCritic`（40 轮 `val=0.4463`），导出 `dist/player_v1.cpp`（`CosSim >= 0.999915`）
  - **线上在役 Bot (`dist/bot_probe.cpp`, `b_4b5e1034527a` / `v_372f89218225`)**：单文件 32.9 KB 零堆分配物理搜索，1200 步本地 `vs baseline` `6W-0D-0L`（52:19）、`vs midfield` `2W-2D-2L`（35:35）、`vs sparring` `1W-1D-4L`（44:50）；线上 `tg_39c99e4fe0139d57` 对 `ai:soccer:sparring` `7:10`（裁判机实测 `p99=0.409ms`，余量 >95%），天梯 28 局 `#179 / 212`（`309.2 ± 127.7`，11W-0D-17L）
  - **Phase 2 PFSP 自博弈 MAPPO（2026-12-08）**：Colab T4 `POST /tun/m/assign` 三次超时后切回本机 i5-12450H（8 线程 `torch==2.15.0+cpu`）；修好 `train/model.py` 动作/`MSG` 对数概率解耦、`train/mappo_pfsp.py` `tanh` Critic 4x 奖励缩放、禁用 AMP fp16 与 PFSP `bc_v1` 锚点保留；12 分钟完成 257 updates（零 NaN，评估分 `-3.930 -> -1.730`）
  - **Phase 2 导出与基准测试 (`dist/player_v2.cpp`)**：`148,977` 字符 / `342,027` 字节，无警告静态过编，PyTorch/C++ 对齐 `CosSim >= 0.999954`，`--preflight` 通过（`0` 故障，`p99=0.077ms`）；1200 步 6 局换边均负：`vs baseline` `4:84`、`vs midfield` `5:94`、`vs sparring` `4:100`、`vs bot_probe` `4:83`（因 `bc_v1` 无搜索热启较弱、`ent_coef=0.008` 拉高持续方差且连续 PPO 仅 12 分钟），按准则未提交线上，仍保留 `bot_probe.cpp` 在役
  - **待办（下一步选择）**：路线 1（RL 加速）：用 `SoccerEnv.expert('sparring')` 做在线 DAgger 热启 + 收紧熵/方差调度再跑长程 PFSP；路线 2（物理搜索升级 `bot_probe_v2`）：利用线上 `p99=0.41ms / 10ms` 充足 CPU 余量做深搜、贴墙压制与协同传射冲击天梯前排
  - **2026-12-08 夜间冲榜（已覆盖上面的旧状态）**：现役版本换成 `dist/bot_v11.cpp`（`v_b06e73b6e2c6`），线上 **937.3 分 / #147**（起点 394.9 / #177）；`bot_probe` / `bot_v5` / `bot_v10` 均已被替换
  - 今晚上线三次，全部是「定位结构性漏口 + 一条条件规则」：v5 开球第一脚确定性化（留出 0.606→0.817）、v9 追球手不跟太深（→0.737）、v10 最后一人纪律（→0.783）、v11 修掉 v10 的谓词 bug（`pl[0]` 是自己，IDX=1 进程反向）+ 加推演搜索（→**0.916**）
  - **否决**：v6 运行时推演（输在叶子/对手代理保真度）、v7 开球开局库（现有开球已全局最优，解表样本内 +0.176 样本外仅 +0.014）、v8 反驻扎进攻（线上打不过天梯第 5 名弱陪练）
  - **过拟合纪律**：11 个冻结对手只做留出评测，永不调参；交替座位（座位偏差 +0.127）；400 局/臂；调参涨而留出不涨即拒绝
  - **回滚备胎**：`dist/bot_v12_fixonly.cpp`（只修 bug 不开搜索，留出 0.9055，累计 CPU ≤150 ms，比 v11 便宜约 17 倍）
  - **dsh 用法**：`dsh --profile headless --patch ~/.dsh/profiles/web/cordis.patch.yml --patch ~/tmp/dsh-cred.yml --approval-policy never "任务"`（前者提供 `opencode-go` 路由并把模型设为 `deepseek-v4.1-flash`，后者启用 headless 下被禁用的 `credentials` 插件）；老大要求只用 dsv4.1f
  - 完整作战日志 `~/tmp/soccer-opt/NIGHT-LOG.md`，各版本报告在同目录 `01`–`14`
  - 距前十门槛 2002.4 仍差约 1065 分，**前十未达成**

- **SDXL → QNN 转换 · 融合 kirostyle + FurryKemono + 哈气 (2026-12-06)**:
  - 管线在 `~/qnn`；底模 `indigo_kiro_v1.safetensors` 已含 kirostyle 1.0（原底模 `indigo_v10` 已删），本次叠融 卡通FurryKemono 0.8 + 表情包哈气 0.5 → `~/qnn/indigo_kiro_kemono_haqi.safetensors`，两个 LoRA 各 810 模块全命中零跳过
  - 融合脚本 `~/qnn/merge_lora_multi.py` 为自写：sd-scripts 的 `merge_lora.py` 遇 SDXL 双文本编码器会静默跳过 te1/te2；底模 TE2 是 OpenCLIP 命名（`conditioner.embedders.1.model.transformer.resblocks.N.mlp.c_fc` / `c_proj`），必须映射到 kohya 的 `mlp_fc1` / `mlp_fc2`
  - **消费端是 LocalDream（`io.github.xororz.localdream`）**：`contextLength()` 按提示词长度决定喂 77 还是 154（≤75 token 用 77 且**不应用补丁**，更长才 154 + 补丁）→ **`unet.bin` 必须是 77 上下文，154 靠 `154.patch` 现场长大**（App 用 `ZSTD_decompress_usingDict` 以 unet.bin 为字典解压 patch）。2026-12-06 那版把 UNet 原生导成 154 且没带 patch，短提示词直接喂 77 → 出噪声图，已作废
  - **正确的导出脚本是 77 版**：`export_onnx_sdxl_77.py`（由 `.bak77` 复制而来，与当前 `export_onnx_sdxl.py` 只差第 319 行 154 vs 77）；磁盘上的 `export_onnx_sdxl.py` 仍是 154 版，**给 LocalDream 用会再次踩坑**；校准要用 `input_list_unet_sdxl_77.txt` + `unet_input_raw_sdxl_77/`（从 154 数据截取前 77 token 得到）
  - **`154.patch` 的正确做法**：用 77 版 `unet.bin` 当字典压缩 154 版 binary（等价 `zstd --patch-from`），App 解压后即得 154 binary；系统 zstd 1.6.0 拒绝 >2GB 文件，必须用 Python `zstandard`（`DICT_TYPE_RAWCONTENT` + `stream_writer(size=...)` 保证 frame content size 已知），生成后校验解压 md5
  - **w16 权重位宽在 UNet 上走不通**：参数名是 `--weights_bitwidth`（复数）；VAE 上端到端能跑通，但 UNet 的 w16 DLC（5.2G）生成 context binary 时报 `couldn't insert overall len` → `Graph Finalize failure` → **SDK 2.28 下 UNet 权重位宽上限 8 位**
  - **converter 必须设 TMPDIR**：`qairt-converter` 会把 10G 外部权重 dump 到 `/tmp`，而 `/tmp` 是 16G tmpfs，写满即 `No space left on device`；续跑脚本里 `export TMPDIR=$HOME/tmp/qnn-tmpdir`
  - **earlyoom 会杀长任务**：本机 `earlyoom -r 3600 -n` 未带 `-s`，只看可用内存不看 swap；跑长转换前 `systemctl stop earlyoom`，本次另加 `/swapfile` 16G 与 `/swapfile2` 32G（btrfs 需 `chattr +C` 后 `dd` 填充）
  - **8 Elite Gen 5 (SM8850) = HTP v81 / soc_model 87，本地 QNN SDK 2.28 最高只支持 v79**；v79 二进制在 8e5 上实测可跑，只是用不到 v81 新特性；要出 v81 得换 QNN SDK 2.39 级别（需高通账号下载）
  - 转换 venv 的 torch 锁 CPU 版（`pyproject.toml`），出图必须另建 CUDA 环境；CPU 冒烟 512px 4 步约 65 秒一张，两张图正常出图、触发词生效、无触发词未被污染
  - **成品（2026-12-07 09:24）**：`~/qnn/pad/indigo_kiro_kemono_haqi_154p_v79.zip`（5.5G）与 `~/qnn/pad/pkg_kemono_haqi/`，14 个文件：unet.bin 2.66G（77 上下文 v79）、154.patch 2.17G、vae_encoder/decoder.bin、clip.mnn + clip_2.mnn(.weight)、pos_emb(_2).bin、token_emb(_2).bin、tokenizer.json、SDXL 与 npucustom 标记；配置 8 位权重 + 16 位激活 + per-channel + 全量 188 组 77 校准
  - 转换脚本 `~/qnn/convert_kemono_haqi*.sh`（part1–part7）；154 binary 备份 `~/qnn/pad/unet_154_v79.bin`；旧 kiro 版 8 位 v75/v79 在 `~/qnn/backup_kiro_build/`
  - **待办**：15T 未连接，需把 zip 推到 `/sdcard/Download/` 再在 LocalDream 里导入实测；遗留环境变更 —— `earlyoom` 仍 inactive、`/swapfile` 与 `/swapfile2` 为临时新增、`~/qnn/pad/154_from_pad.patch`（2G 损坏文件）与 `pkg154` / `indigo_kiro_154p.zip`（旧包）可删

- **换新机 · 一加 15T 接入 + PC 侧 Tailscale 登出待修 (2026-12-05)**:
  - 新手机识别为**一加 15T**（`ro.vendor.oplus.market.name`），型号 `PLZ110`、代号 `OP64DDL1`、USB 序列号 `3B162B005PT00000`，ColorOS 17.0.0.107(CN01) / Android 17 (SDK 37)，内核 `6.12.69-android16-6`（GKI 6.12），平台 `canoe`（骁龙 8 至尊版 Gen 5 / SM8850），槽位 `_a`，安全补丁 2026-09-01，/data 455G 已用 116G、内存约 15 GB
  - **完全原厂未解锁**：`ro.boot.flash.locked=1`、`ro.boot.verifiedbootstate=green`、`ro.secure=1`、`ro.debuggable=0`、`sys.oem_unlock_allowed` 为空、无 `su`、`/data/adb` 不存在 → 无 Root 无模块无 Zygisk 生态
  - **待办：深度测试申请审核中，7 天后（约 2026-12-12）才可解锁 Bootloader**；解锁前严禁任何刷机或解锁尝试，解锁后需按 Android 17 (SDK 37) 路线重做 Root（见踩坑速查）
  - 新机目前仅 USB 直连（`usb:3-6.3`），无 Tailscale Root 通道；`~/.local/bin/adb-autoconnect.sh` 只写死 K60 与平板两个 IP，Root 并部署 tailscaled 守护后需把新机 IP 补进去
  - **PC 侧 Tailscale 已登出**：`tailscale status` 报 `unexpected state: NoState` 与 `fetch control key ... unexpected EOF`，导致 K60 与一加平板的远程 adb 全部 offline、`adb-autoconnect.service` 空转；K60 本机仍在使用只是未连接，**不是退役**，设备章节保持原样

- **UU 远程黑屏回归修复 (2026-12-03, 已修复并实机验证)**:
  - 现象: 手机 UU 连入本机黑屏；根因是 10-18 老问题回归 —— 11-28 `uu-remote-bin` 0.1.19→0.2.68 升级把当年改过的 unit 覆盖回包版（`WantedBy=default.target` + 写死 `DISPLAY=:0`），linger 下服务早于 niri 登录启动（本次 12:06 启动 < X0 socket 12:09 创建），进程环境缺 `WAYLAND_DISPLAY`，fd 表无任何显示服务器连接，抓屏初始化落空
  - 0.2.68 二进制本身在 niri 正常: `desktop-video-probe` 带 `WAYLAND_DISPLAY` 即成功（wayland:native 1920x1080、libx264 5 帧 IDR 正常），仅去掉该变量即复现 `Wayland initialization failed (-1); requires screencopy...`；nvenc 探针失败自动回落 CPU 编码（cpu=ok）非致命；原生 wayland 引擎在 niri 26.04 实测可用（探针成功），无需 portal 后端
  - 修复: 用户级覆盖单元 `~/.config/systemd/user/uu-remote-native.service`（chezmoi 托管，提交 c063fc0），照 captive-portal-monitor 范式 `After+PartOf+WantedBy=graphical-session.target`；niri.service `BindsTo=graphical-session.target` 且 niri 先 import-environment 再拉起 target，故服务启动时管理器环境已含 Wayland 变量；disable 移除旧 default.target.wants 链接 → enable + restart，新进程 WAYLAND_DISPLAY/NIRI_SOCKET/XDG_CURRENT_DESKTOP 齐备、信令 CONNECTED/ready
  - 诊断手法: `uuremote-server doctor`（会话/后端/编码器/账号总览，注意它继承当前 shell 环境、不代表服务进程）、`desktop-video-probe`（抓屏+编码探针）、`--help` 列全部探针子命令；服务进程真实环境看 `tr '\0' '\n' < /proc/<pid>/environ`；journal 心跳噪音用 `grep -viE 'signaling|heartbeat|Device status'` 过滤；用户 journal 会滚动丢历史（本次只剩 3 小时）
  - 实机验证（22:34 手机连入）: wayland:native 1920x1080 抓屏、libx265 编码、音频 opus 48k 启动，Video receiver report lost=0 且序号持续增长，motion/button 输入正常落地；ICE 走 relay 中继（WAN 场景正常，RTT 42~175ms），TURN TCP 反射探测超时非致命；重启后若复发先查 `graphical-session.target.wants` 链接与服务进程环境

- **Lumo 装过又卸了 · 自研键盘灯效 t87light (2026-11-30)**:
  - 用户先要装 Lumo（lumo.show，第三方键盘实时灯效，只有 Windows/macOS 版）。Wine 方案能跑（.NET 8 自包含 + WebView2 109 固定版运行时 + `--disable-direct-composition --disable-gpu-compositing` 写 HKLM 策略 + Wine 虚拟桌面），但**窗口画面贴不上去**（Wine 的 dcomp 是空实现，WebView2 ≥110 直接 CHECK 崩 0x80000003），只能靠 CDP 驱动看不见的界面 —— 用户觉得别扭，要求卸载改自研
  - 已彻底卸载：`~/.local/opt/lumo`、`~/.local/share/lumo`（Wine 前缀 499M）、`~/.cache/lumo`、`~/tmp/lumo`、`~/tmp/proto` 及三个入口文件，chezmoi 源仓库同名文件与提交（`89c3255`）
  - **逆向得到的按键灯协议（狼途 T87 Ultra / 0C45:80A1，SONiX 方案）**：
    - 灯控接口：4 个 hidraw 中描述符含 `06 68 FF`（厂商页 0xFF68）且带 64 字节输出报告的那个（实测 `/dev/hidraw5`，另三个是键盘/多媒体/`06 67 FF` 输入页）
    - 帧报文 65 字节：`00 AA 32 38 <偏移lo> <偏移hi> 00 <末包则01> 00` + 14 × [LED 索引, 色A, 色B, 色C]；偏移 = 起始索引 × 4；112 个灯位分 8 包
    - 初始化：先写 65 个 `00`，再写 `00 AA 10 38`（设备信息查询，设备回 `00 55 10 38 …`），之后持续推帧；停止推帧约 10 秒后键盘自动回板载灯效（无需复位报文）
    - 抓包手法：`LD_PRELOAD` 拦截 hidraw 的 `write()` 与 `ioctl(HIDIOCSOUTPUT)`（gcc 编译 16KB 的 .so，用环境变量指定日志路径）；比 strace 省事，本机 ptrace_scope 会挡 ptrace
  - 新工具（纯标准库直写 hidraw，无 Wine、无 root）：
    - `~/.local/bin/t87light_core.py` 内核：设备探测（按厂商页 0xFF68 + 64 字节输出报告命中 `hidraw5`）、帧打包、**33 个灯效分 4 组**（算法思路参考 OpenRGBEffectsPlugin 与 WLED fx）——基础(关闭/常亮/呼吸/心跳/色相循环/渐变/彩虹/彩虹呼吸)、流动(彩虹流光/波浪/彗星/跑马灯/扫描线/追光/双色对流/扫光/光点往返/滚屏)、动感(流星雨/烟花/涟漪/闪电/气泡/抛球/星光闪烁/烈焰/等离子)、氛围(极光/日出/星空/流云/层叠/马赛克)；GUI 按 `GROUPS` 自动分组渲染
    - `~/.local/bin/t87light` 命令行版（effect/color + `-b` 亮度 `-s` 速度 `-f` fps `-d` 秒数，`t87light list` 列全部）
    - `~/.local/bin/t87light-gui` PySide6 图形界面 + `~/.local/share/applications/t87light.desktop`：莫兰迪配色直接读 `~/.config/noctalia/colors.json`（primary/surface 等键），左侧灯效卡片、右侧亮度/速度/帧率滑杆与配色选择、112 灯位实时预览，配置存 `~/.config/t87light/config.json`，空格开始/停止、Ctrl+Q 退出


    - 颜色字节序实测为 RGB（首字节是红），已固化在 core 的 ORDER
    - 插件系统：`~/.local/share/t87light/effects/*.py` 启动时自动加载（继承 `Effect`，类属性 name/label/needs_color/tint，`frame(t, dt)` 返回 112 个 RGB，`reset()` 可重复调用），界面自动多出「扩展」组；示例 `effects/example_helix.py`（双螺旋）
    - `~/.local/bin/t87light-check` 插件自检：判长度/越界/异常/同名冲突/平均帧耗时（1.5ms 预算），`t87light-check -v` 带首帧色值
    - 给其他 AI 写灯效的提示词已备好：`~/.local/share/t87light/EFFECT-PROMPT.md`（接口契约 + 硬件模型 + 质量要求），产出丢进 effects 目录即可用

    - **实测灯位布局（2026-12-01 与用户共同验证）**：主键区 0..86 是 **16 列行优先**（`x = i % 16`、`y = i // 16`，共 6 行，最后一行只有 7 颗）；87..111 是**方向键/功能键导航区**（25 个槽位含空位），不是侧灯带。验证手法：闪动 `(i//16)%2==0` 出现整齐隔行亮，再双区染色确认边界    - **实测灯位布局（2026-12-01 与用户共同验证）**：主键区 0..86 是 **16 列行优先**（`x = i % 16`、`y = i // 16`，共 6 行，最后一行只有 7 颗）；87..111 是**方向键/功能键导航区**（25 个槽位含空位），不是侧灯带。验证手法：闪动 `(i//16)%2==0` 出现整齐隔行亮，再双区染色确认边界
    - **导航区 87~111 的真面目（2026-12-01 实测照片确认）**：不是侧灯带，而是「右侧导航键 + 顶部短灯带」混合——87~99 这一组（红）点亮了 Print、四个方向键、以及顶部灯带的左半段；100~111 这一组（蓝）点亮了 Scroll/Pause、Ins/Home/PgUp/Del/End/PgDn、以及灯带右半段。底部的 LANGTU logo 条是**独立绿色**，不在这 25 个槽位里
    - 由此推出预览的近似映射：87=Print，88~91=↑←↓→，92~99=灯带左 8 格，100=Scroll，101=Pause，102~107=Ins/Home/PgUp/Del/End/PgDn，108~111=灯带右 4 格；精确逐位映射仍需逐灯校准
    - GUI 预览已改为**真实 TKL 布局**（无外壳）：主键区 73 键带键名与真实宽度（Esc/F1~F12/Bksp/Tab/Enter/Shift/Space 等），右侧导航区 + 顶部灯带，悬停显示灯位号与取色值    - GUI 预览已改为**真实 TKL 布局**（无外壳）：主键区 73 键带键名与真实宽度（Esc/F1~F12/Bksp/Tab/Enter/Shift/Space 等），右侧导航区 + 顶部灯带，悬停显示灯位号与取色值
    - **灯箱最终定论（2026-12-01，四轮实验）**：灯箱有独立灯珠（用户实测 Fn+右Alt 能单独改它颜色而不动 F 键），但**一旦上位机推帧，它就跟着按键走**（实测：按键全染绿时灯箱整体变绿；F 排红+导航蓝时灯箱左红右蓝）。即灯箱通道与特定按键通道并联/被固件映射，固件的「驱动模式」下会镜像按键，无法在推流时保持独立颜色    - **灯箱最终定论（2026-12-01，四轮实验）**：灯箱有独立灯珠（用户实测 Fn+右Alt 能单独改它颜色而不动 F 键），但**一旦上位机推帧，它就跟着按键走**（实测：按键全染绿时灯箱整体变绿；F 排红+导航蓝时灯箱左红右蓝）。即灯箱通道与特定按键通道并联/被固件映射，固件的「驱动模式」下会镜像按键，无法在推流时保持独立颜色
    - **按键反应（2026-12-01）**：core 有 `KeyReader`（evdev，多节点聚合：必须同时监听 `/dev/input/event13`（名字无后缀，148 键）和 event16，只监听 event16 收不到按键）、`USAGE_TO_LED`（85 键，来自官方配置 keyCode→value）、`apply_key_overlay`（白色余辉叠加）；雨效有 `spawn_at(led)` 在按下的键位落一颗小涟漪；参数「按键水花」控制强度    - **按键反应（2026-12-01）**：core 有 `KeyReader`（evdev，多节点聚合：必须同时监听 `/dev/input/event13`（名字无后缀，148 键）和 event16，只监听 event16 收不到按键）、`USAGE_TO_LED`（85 键，来自官方配置 keyCode→value）、`apply_key_overlay`（白色余辉叠加）；雨效有 `spawn_at(led)` 在按下的键位落一颗小涟漪；参数「按键水花」控制强度
    - **新光效（2026-12-01）**：`极光帘`（竖向帘幕，青绿到紫漂移）、`深海`（斜向涌浪光带 + 浮游光点）、`熔岩`（噪声等值线做裂缝 + 底噪余温）、`星云`（低频噪声云 + 星点闪烁），都在 `~/.local/share/t87light/effects/`，帧耗时 0.15~0.57ms    - **新光效（2026-12-01）**：`极光帘`（竖向帘幕，青绿到紫漂移）、`深海`（斜向涌浪光带 + 浮游光点）、`熔岩`（噪声等值线做裂缝 + 底噪余温）、`星云`（低频噪声云 + 星点闪烁），都在 `~/.local/share/t87light/effects/`，帧耗时 0.15~0.57ms
    - 光效口味结论（2026-12-01）：用户只认「暗底 + 亮纹 + 有机变化」这一路（熔岩、雨夜积水）；萤火/霓虹管/极光帘/深海/星云都被否掉，已删
    - 新增 `沙丘`（琥珀色斜向沙脊，脊线用高次幂锐化）与 `霜枝`（枝条沿键位生长、留轨迹衰减）；教训：在 87 个键的离散网格上做不出「细线」，噪声阈值化只会得到碎块，想要线条必须让线条沿键位行走
    - core 新增 `vnoise(x,y,t)` 三线性值噪声，写云/裂缝/星云直接用它
    - 注意：`gradient_icon` 兼容单色 tint（插件 tint 写单色元组时不能直接解包两色）
    - 踩坑：只监听名字带 Keyboard 的 event16 完全收不到按键；GUI 的 `_tick` 缩进与补丁不匹配导致叠加没生效过一次    - 踩坑：只监听名字带 Keyboard 的 event16 完全收不到按键；GUI 的 `_tick` 缩进与补丁不匹配导致叠加没生效过一次
    - **修好的第二坑（2026-12-01）**：evdev 键码 ≠ HID usage + 8，之前按住 `d` 会点亮 `u`、按 `w` 点亮 `f`。现改为从 `/usr/include/linux/input-event-codes.h` 解析标准 `KEY_*` 表生成 `EVDEV_TO_LED`（87 条），`KEY_D(32)→灯位51`、`KEY_W(17)→34`、`KEY_U(22)→39`，全部一一对应
    - 校准确认：Q=33 红、A=49 绿、Z=65 蓝、U=39 黄 全部正确，水花中心准确
    - 守护进程新功能：`key_react`/`key_color`/`key_fade`/`rotate_sec`（灯效轮播）；界面「高级」区可调
    - 排除过的路径：SET_LIGHT_BOX=43 扫 21 个模式号无反应；从偏移 448（索引 112）发完整 8 包帧会让整个键盘乱掉；26 个空位索引不驱动灯箱（其中有些会点亮官方表漏掉的 `'` 键）
    - 结论：推流时灯箱只能跟随按键，想让灯箱好看只能调亮它镜像的那几排（F 排 + 导航键，实测也受影响）
    - 官方配置 `T87Ultra-USB`（VID 3141 / PID 32929 = 0x80A1，来自 https://langtu.driveall.cn 的 JS）给出权威键位表：86 键 + 26 空位；关键键位 Enter=76、Bksp=92、\\=60、R-Ctrl=87、←88 ↓89 ↑90 →91、Print=99、Scroll=100、Pause=102、Ins=103、Home=104、PgUp=105、Del=106、End=107、PgDn=108
    - core 有 `KEY_INDEX`（87 键）、`SPARE_LEDS`、`LAYOUT`、`LED_POS`；GUI 预览与灯效共用
    - 官方配置 `T87Ultra-USB`（VID 3141 / PID 32929 = 0x80A1，来自 https://langtu.driveall.cn 的 JS）给出权威键位表：86 个键占 86 个索引，另有 26 个空位 [13,14,15, 29,30,31, 45,46,47, 59,61,62,63, 77,78,79, 93-98, 101, 109,110,111]；官方表漏了 `'` 键，实测点亮 13/14/15 会亮 `'`，故把 `'` 记在 13 号位（推测）
    - 关键键位：Enter=76、Bksp=92、\\=60、R-Ctrl=87、←88 ↓89 ↑90 →91、Print=99、Scroll=100、Pause=102、Ins=103、Home=104、PgUp=105、Del=106、End=107、PgDn=108
    - 之前「发 168 个包能点亮灯带」是越界写导致的固件混乱假象（伴随整机闪烁），不要再用
    - core 现在有 `KEY_INDEX`（87 键）、`SPARE_LEDS`（26 空位）、`LAYOUT`（含坐标）、`LED_POS`（112 个坐标，空位借 `'` 的位置）；GUI 预览与灯效共用；`rain_night` 用 `LED_POS` 做空间计算
    - 想让灯箱更亮只能提高 F 排/导航键亮度（会连带键帽变亮），没有独立通道
    - 关键键位：Enter=76、Bksp=92、\\=60、R-Ctrl=87、方向键 ←88 ↓89 ↑90 →91、Print=99、Scroll=100、Pause=102、Ins=103、Home=104、PgUp=105、Del=106、End=107、PgDn=108；表里没有 `'` 键（官方配置缺这颗）
    - 因此「灯带左段不亮」的真因是：那 26 颗藏在 0~86 里，我们只点 87~111 自然只亮右段；**不需要多发 168 个包**（那个实验会闪，是误区）
    - 官方驱动的灯箱命令是独立的 `SET_LIGHT_BOX=43`（24 字节：mode,RGB,colorMode,brightness,speed），但这型号固件没实现（GET 恒回全零、SET 无反应），页面路由里也没有 lightBox —— 所以官方驱动确实不能调灯带颜色，只能用 Fn 快捷键
    - 协议细节（从 JS 提取）：包格式 `00 AA <cmd> <size> <addrLo> <addrHi> 00 <last> 00 <data...>`，回包 `55 <cmd> ...`；SET_LED_EFFECT=35（16 字节），GET_LED_EFFECT=19 可读回当前灯效
    - core 新增 `KEY_INDEX`（86 键）、`BAR_LEDS`（26 颗灯带）、`LAYOUT`（含坐标的完整布局）、`LED_POS`（每颗灯中心坐标），GUI 预览与灯效共用同一份；`rain_night` 已改用 `LED_POS`，灯带现在也参与水面反光
    - 结论：**Lumo 本身也只驱动 112 位**（当年抓包：每帧固定 8 包、偏移 0~392，命令只有 10 38 与 32 38，从没碰过 112 之后），所以灯带左段不是"我们没做"，而是生态里根本没人做
    - 另外两个厂商接口：`hidraw5`=FF68 输出 64 字节（灯效数据，当前在用）、`hidraw6`=FF67 带一个巨大的输出报告（可能是固件升级/命令通道，**未做过任何写入，有变砖风险，勿乱试**）
    - Windows 分区里没有装狼途官方驱动（Program Files / D 盘都搜过），无法从官方软件取信息
    - 若以后要继续：安全路线是用用户态 .NET SDK 反编译 Lumo 的 `LangtuT87Boards` 类看它的灯位表；危险路线是探测 FF67 接口（不建议）
    - 雨主题灯效 `effects/rain_night.py`（雨夜积水）：涟漪型无雨丝、圆形扩散（`d = √(dx² + (1.35·dy)²)`）、主键区被水淹没底噪 30%、导航区延迟 0.35 秒极暗反光、每 20~40 秒一次远雷、细雨 1~2 秒一滴最多 3 个涟漪、颜色跟随色盘
    - 离线调效法：写脚本把 112 灯按 16×6 网格渲染成 PNG 检查（不必真机久坐），再上机确认
    - 界面 v2（2026-12-01）：预览横跨整宽置顶，按实测布局画键盘（主键区 16×6 圆角键帽 + 导航区 25 格条 + 说明行）；下方左灯效卡片、右参数栏
    - 参数体系：`Effect.params = [{key,label,lo,hi,default}]`，效果里读 `self.p[key]`；界面按当前灯效**动态生成滑杆**并按灯效名持久化到 `~/.config/t87light/config.json` 的 `params` 段；已内置参数的灯效：呼吸(深度)/波浪(波数)/彗星(拖尾)/跑马灯(亮块·周期)/烈焰(火势)/等离子(浓度)/雨夜积水(雨量·涟漪·水亮度·雷频·导航区)    - 参数体系：`Effect.params = [{key,label,lo,hi,default}]`，效果里读 `self.p[key]`；界面按当前灯效**动态生成滑杆**并按灯效名持久化到 `~/.config/t87light/config.json` 的 `params` 段；已内置参数的灯效：呼吸(深度)/波浪(波数)/彗星(拖尾)/跑马灯(亮块·周期)/烈焰(火势)/等离子(浓度)/雨夜积水(雨量·涟漪·水亮度·雷频·导航区)
    - 常驻守护（2026-12-01）：`~/.local/bin/t87lightd` + `~/.config/systemd/user/t87light.service`（enabled，登录自启）。守护进程按配置持续推帧，界面只是遥控器；界面打开时写锁 `/run/user/1000/t87light-gui.lock`（内容为自己的 PID），守护进程检测到存活进程就让路，界面关闭后 1 秒内自动接管
    - 配置热加载：改 `~/.config/t87light/config.json`（灯效/颜色/亮度/速度/fps/params/running）会被守护进程 1 秒内捡起；`running:false` 即停止推帧让键盘回板载灯效
    - 实测接力：守护进程单独跑 CPU 86ms/4s、界面开着时降到 20ms（让路）、关窗后回到 93ms
    - 系统托盘（2026-12-01）：`t87lightd` 现在是 Qt 应用，通过 StatusNotifierItem 注册到 noctalia（宿主 `org.kde.StatusNotifierWatcher`，本进程实例名 `:1.9x`）。菜单：状态行（灯效·播放中）/ 打开界面… / 停止·开始 / 亮度 30·60·100 / 退出；tooltip 带帧率，实测稳定 31 fps、CPU ≈2.5%
    - 托盘不可用时（无 Wayland/SNI 宿主）自动降级为纯后台推帧；`ensure_wayland_env()` 会自己从 `/run/user/1000/wayland-*` 猜 WAYLAND_DISPLAY，因为 systemd 用户服务里没有这个变量
    - 托盘验证手法：`busctl --user get-property org.kde.StatusNotifierWatcher /StatusNotifierWatcher org.kde.StatusNotifierWatcher RegisteredStatusNotifierItems` 看有没有本进程实例；菜单项可用 `busctl --user call <实例> /MenuBar com.canonical.dbusmenu Event isvu <id> clicked v s "" 0` 模拟点击
    - 颜色跟随色盘的坑：`_base_s` 曾有两处饱和度下限（0.72 与 0.6），会把白色强行染成蓝紫/暖橙，用户反馈"调不出偏白"；已改为完全跟随色盘，另加 `_white = 1 - s*1.2` 让低饱和色额外提亮（白水在 31% 亮度下会显灰）
    - 导航区（87..111）已升级：不再是暗角，有自己略浅一档的水面（v≈0.205）与稀疏独立雨滴（3~6 秒一颗，一维扩散），主键区倒影延迟 0.50 秒、幅度 0.42
  - 环境坑（沿用）：`/mnt/WindowsC` 的 ntfs3 把文件 `stat` 报成 0 块，`cp` 走 SEEK_HOLE 会抄出全零文件，跨盘复制必须用 `cat` 或 `tar`

- **ReveriePaint v1.11.4 发布收尾 (2026-11-29, 已完成)**:
  - Antigravity 会话 `ReveriePaint Relay Nodes Addition` 在提交 `16fa3c43` / 标签 `v1.11.4` 后因 429 配额中断，剩余「监控 release.yml 并更新 Release 说明」由本会话接续
  - release.yml 运行 `46238651287` 已 success，两枚 APK 正常上传；Release 正文原为 GitHub 自动生成的 What's Changed，已按 v1.11.3 惯例改成 `## English` + Discord 邀请链接 + Features/Bug Fixes/Improvements + `## 简体中文` 的镜像文案，内容逐条对齐 `CHANGELOG.md` / `CHANGELOG_ZH.md`
  - 草稿文件 `~/tmp/reveriepaint-v1.11.4-release-notes.md`，用 `gh release edit v1.11.4 --notes-file` 写入；仓库 `~/Projects/ReveriePaint-native` 工作区干净，main 与 origin 同步

- **sherlock 用户名侦查工具安装 (2026-11-27, 已完成)**:
  - 用户要求装 `github.com/sherlock-project/sherlock`（按用户名跨社交平台查账号，内置 482 个站点）
  - 路径选择: AUR 有 `sherlock` 0.16.2-1（维护者 dfimium499，已审查 PKGBUILD —— 仅从官方 tag tarball 解包 + `python -m build --wheel --no-isolation` + `python -m installer`，无 .install 钩子、无 patch、无自定义网络请求与权限变更，干净），但本机 `sudo -n` 要密码，代理无法代跑 root 安装，故改走用户空间 `uv tool install --python 3.14 sherlock-project`
  - 落点: venv 在 `~/.local/share/uv/tools/sherlock-project`，入口软链 `~/.local/bin/sherlock`（已在 PATH），PyPI 包名是 **sherlock-project** 不是 sherlock，依赖 pandas 2.3.3 / numpy 2.5.5 / openpyxl / stem / requests-futures 全部有 cp314 wheel
  - 实测: `sherlock lanrhyme --site GitHub --site Reddit` 正常返回 2 条命中；唯一的噪音是启动时 `A problem occurred while checking for an update: 'tag_name'` —— 0.16.2 的版本检查写在 `__main__` 里**无条件执行**（`requests.get(api.github.com/.../releases/latest)` 再取 `tag_name`），没有任何命令行开关能关（不存在 `--no-version-check`，别记错），报错仅因出口 IP 134.195.101.74 被 GitHub 未认证 40 次/小时限流，不影响搜索，嫌噪音只能改包源码或忽略
  - 如需系统级: `paru -S --noconfirm sherlock`（需 sudo 密码），会与 uv 版撞同名命令，先 `uv tool uninstall sherlock-project`

- **AUR 三包构建失败定位与本地修包 (2026-11-22, 已构建待安装)**:
  - 现象: `sudo pacman -Syu` 之后 `paru` 报 `未能构建的软件包: mark-shot-0.2.0-1 uu-remote-bin-0.2.64-1 wechat-universal-bwrap-4.1.13.26-3`，三个包根因互不相同
  - `uu-remote-bin`: AUR 0.2.64-1 的 PKGBUILD 仍从 `contrib/desktop/` 取 svg 与两个 desktop 文件，上游 v0.2.64 已把它们挪到 `packaging/common/desktop/`（systemd/udev 同样挪进 `packaging/common/`），`install: 调用 stat 失败` 直接中断；本地只把 3 处路径改成 `packaging/common/desktop/`，产物 `~/tmp/aur-fix/uu-remote-bin/`
  - `wechat-universal-bwrap`: 校验和不符并非文件被污染 —— dldir1v6 的版本无关地址 `WeChatLinux_x86_64.deb` 在 2026-11-20 已换成 4.1.13.29（deb 内 `control` 的 `Version: 4.1.13.29`），AUR 仍停在 4.1.13.26；本地把 pkgver 提到 4.1.13.29 并写入实际 sha256 `d5b21c6e21186a58b2c2fd41712a4ef90f9452735931a6b8500e85c5b0913b0b`，图标尺寸与 `libwxtrans.so` / `vlc_plugins` 布局均未变
  - `mark-shot`: 两个独立问题 —— ① 0.2.0 的 `scripts/packaging/collect_licenses.sh` 去 `raw.githubusercontent.com/microsoft/onnxruntime/<sha>/LICENSE` 抓许可证，该路径现在 404，上游 `44edb04` 已改成读仓库内 vendored 的 `release/onnxruntime-notices.tar.xz`；② 链接期 `rust-lld: undefined symbol spa_format_parse_libspa_rs` 是 CachyOS `makepkg.conf` 的 `OPTIONS=(lto)` 往 CFLAGS 追加 `-flto=auto`，`libspa-sys` 经 cc crate 编出只含 `.gnu.lto_*` 段的 GCC slim-LTO 对象，rust-lld 不加载 GCC LTO 插件故符号全丢，上游 v0.2.3 已在 `build_linux.sh` 顶部 `export CFLAGS="${CFLAGS:-} -fno-lto"` 修掉，故直接把 `_commit` 前移到 v0.2.3 `a0745d7edcc9d5e7e365f49259b91360b55ea63f`
  - 产物: `~/tmp/aur-fix/` 下三个 `.pkg.tar.zst`（uu 13M / 微信 306M / mark-shot 30M），依赖已用 `pacman -T` 核对齐备；安装需 `sudo pacman -U`，本机 sudo 要密码，代理无法代跑
  - 后续: AUR 追上后不会误降级（本地 4.1.13.29-1、0.2.3-1 都高于 AUR 现版），只有 uu 因版本号相同（0.2.64-1）不会自动重建，需要时 `paru -S --rebuild uu-remote-bin`；paru 缓存里的 PKGBUILD 改动会在下次 `git pull` 被覆盖，补丁另存 `~/tmp/aur-fix/*.patch`

- **GitHub 主页统计卡片改为仓库内静态生成 (2026-11-20, 已完成)**:
  - 现象: 主页两张卡片挂图，`github-readme-stats-eight-theta.vercel.app` 的 `/api` 与 `/api/top-langs` 均返回 `402 DEPLOYMENT_DISABLED`（Vercel 部署被停用），这是同一处第三次换实例（前两次见提交 `fbad640`、`1b07a63`）
  - 方案: 仓库 `~/Projects/LanRhyme` 新增 `scripts/gen-cards.py`（纯标准库，GraphQL 取星标/贡献仓库/语言体积占比，search API 取 PR 与 Issue 总数，逐年 `contributionsCollection` 累加提交数含 `restrictedContributionsCount`）+ `.github/workflows/cards.yml`（每日 04:12 UTC、手动触发、脚本改动触发；`secrets.METRICS_TOKEN` 才有私有贡献；带 concurrency 去重与三次 pull-rebase 重试推送）
  - 产物 `assets/stats.svg`、`assets/top-langs.svg` 提交入库，README 用相对路径 `./assets/*.svg` 引用（GitHub 解析成 `/raw/main/...`），彻底脱离第三方实例
  - 约束: 卡片 SVG 只用内联表现属性（无 `<style>`、无脚本、无外链），尺寸 467×195 与原卡片一致（`height="170"` 时两张并排不换行，495 宽会挤成上下堆叠），两张之间用 `&nbsp;` 留间距
  - streak 卡片已并入（同日第二批）: 同一脚本产出 `assets/streak.svg`（总贡献 / 当前连续 / 最长连续，数据来自逐年 `contributionCalendar` 按日累加），README 三张卡片全部走相对路径，`github-readme-streak-stats-eight-theta.vercel.app` 已从页面移除，主页统计区零第三方便利，仅剩 Metrics 与 snake 两个 GitHub 自家 workflow
  - **版式二次返工（同日第三批，用户指出「样式和之前不一样」）**: 不再自创卡片，改按 GRS 原始几何逐项复刻 —— stats 卡 467×195（标题 (25,35) 18px/600、五行行距 25、图标 16×16 Octicons 原路径、标签 x=50 值 x=219.01 14px/700、右侧 rank 环 r=40 含 20% 底环 + 80% 进度弧按 percentile 走 dashoffset、rank 字母 24px/800 用 GRS 的 exponential_cdf + log_normal_cdf 权重算法算出）；top-langs compact 卡 300×165（顶部 250×8 圆角遮罩堆叠进度条、两列各 3 行、行距 25、11px 正文、百分比按前 6 语言重新归一）；streak 卡 495×195（三栏 x=165/330 分隔线、左右数字 #6b7e4f、中间数字 #e8f0d8 + r=40 火焰环 + #FB8C00 标签）
  - 与原卡的两处有意偏差: ① streak 左右两侧标签原实例渲染成 #151515（几乎看不见，属对方 bug），本机改用 #e8f0d8 可见；② 提交数/贡献仓库改为全历史（原卡写 last year），故标签去了 (last year) 后缀；rank 仍算出 A，与原卡一致
  - 排名新增数据源: `totalPullRequestReviewContributions` 按年累加（GRS rank 公式里 reviews 权重 1，缺它会把 A 算成 A-）

- **Mine in Abyss 汉化模组 mia-zh (2026-11-18, 首版完成、待进服验证)**:
  - 实例: `/mnt/WindowsD/MC/.minecraft/versions/Mine In Abyss Modpack 1.4.2`（MC 1.21.11 / Fabric Loader 0.18.4 / 40 个纯客户端性能 mod）
  - 关键结论: MIA 内容全在服务端，物品名是 `setData(DataComponentTypes.ITEM_NAME, itemName.miniMsg())` 的字面量组件，服务端仓库无 `locale` / `i18n` / `<lang:`；自带资源包仅 26 个有效条目（按钮贴图、全景、`splashes.txt`、一个 ogg），**0 个 lang/fonts/models 条目** → 常规汉化资源包路线在 MIA 无效
  - 方案: 自研客户端 Fabric mod（`~/Projects/mia-zh`），Mixin 拦截 `ItemStack#getName/getTooltip`、`Entity#getDisplayName`、`Screen#getTitle`、`ChatHud#addMessage`、`InGameHud#setTitle/setSubtitle/setOverlayMessage`、`BossBar#getName`、`ScoreboardObjective#getDisplayName`、`Team#getPrefix/getSuffix/decorateName`，按离线词典（精确 + 正则）替换字面文本，不联网
  - 工程要点: Loom 1.19 需要 JVM 25 且对 1.21.11 拒绝 `officialMojangMappings()`，故改用 **Loom 1.11.8 + Gradle 8.14.3 + Yarn 1.21.11+build.6 + JDK 21**（插件 id 用旧的 `fabric-loom`），mixin 需显式 `compileOnly net.fabricmc:sponge-mixin:0.17.0+mixin.0.8.7`；JDK 25 落在 `~/.local/opt/jdk-25`
  - 词典: `tools/build_dict.py` 合并 `tools/vanilla_en_zh.json`（en_us/zh_cn 按 key 对齐的 2776 条名词）与 `tools/mia_glossary.json`（MIA 物品 223 / 生物 66 / 界面），产出 3077 词条 + 29 条正则；运行时 `config/mia-zh/{dict,user}.json` 热重载，`harvest.txt` 记录未命中英文
  - 验证: jar 已装进实例 `mods/`，实机启动日志 `[mia-zh] 自检通过 5/5`（炭沙锭 / 巨颚鳞片 / 伤害：12 等），8 个 Mixin 全 apply（required=true 未崩即证明）
  - **v0.2.0 修订（2026-11-18 下午）**: 首轮实测 harvest 暴露出三个问题并已修 —— ① 服务端物品名用 `Cooked X` / `Roasted X` 语序且写 `Corpse-Weeper` 带连字符，与 wiki 的 `X Cooked` / 空格写法不符，词典加了两侧别名，条数 3077 → 6054；② lore 是**逐行字面英文句子**（含被拆成碎片的跨行句），已补 93 条常见描述，并让记录逻辑改为记录整行而非碎片；③ **真 bug**：重建组件时用 `Text.empty()` 当新父节点，子节点丢掉了从父级继承的 `font`/颜色，MIA 自定义字体图标会变成原始占位符（`[mineinabyss:ui/prefixes/layer/layer_2@gui]` 等），这正是「材质包 UI 错乱」的最可能原因，已改为 `MutableText.of(content).setStyle(原style)` 且仅在有子节点真被替换时才重建；同时对占位符与 § 颜色码做了放过与剥离处理；词典改用内容指纹判断，jar 内词典一升级就覆盖磁盘 `dict.json`，用户改动仍写 `user.json`
  - **顺带查出的真问题**: 客户端连不上任何 MC 服务器（Hypixel 同样「连接中断」）。证据：`survive.mineinabyss.com` 真实 IP `144.76.219.79`、mcsrvstat 显示在线、ICMP 253 ms 通；但经 TUN 与经 7890 CONNECT 的 TCP 均「连上但 0 字节」，portquiz 的 80/8080/12345/25565 全 0 字节、明文 HTTP 被节点回 403 → **当前节点只放行 TLS，裸 TCP 全掐**。已修：在活动订阅 `profiles/357383640134455296.yaml` 的 `rules:` 顶部插入 `DOMAIN-SUFFIX,mineinabyss.com,DIRECT` 与 `IP-CIDR,144.76.219.79/32,DIRECT,no-resolve`，重启 FlClash 后 status 探测拿到 `Velocity 1.7.2-26.3`、9/250 在线，客户端日志出现 `Connecting to survive.mineinabyss.com` 并进到登录阶段（假 token 才停在断线界面）；订阅更新会覆盖 profile，重打用 `~/Projects/mia-zh/tools/patch_flclash_rule.py`（幂等、自动备份、自动重启），本次备份在 `~/tmp/flclash-backup-mia-20261118-125742`

- **Antigravity 长流掉线根因定位 (2026-11-18, 定位完成、待换节点验证)**:
  - 现象: Antigravity 对话中途模型掉线，客户端重试循环二十多分钟不恢复
  - 直接证据: `~/.config/Antigravity/logs/language_server.log` 里 6 次连续失败全为 `Post .../v1internal:streamGenerateContent?alt=sse: local error: tls: bad record MAC`，反推流存活约 160 ~ 255 s 后被斩，客户端重试是整条重来（退避 4 → 57 s），所以体感是「一直掉线」
  - 排除项: 同域名短 RPC（`loadCodeAssist` / `fetchAvailableModels`）在崩溃期间穿插全成功；TLS 握手正常；50 MB 下载 ×2 经 7890 与经 TUN 都 sha256 一致；170 s 慢速流零错误 → 不是节点宕、不是限流、不是普遍乱码；main.log 里的 429/503 是时间戳与端口号的数字巧合，非真实错误
  - **链路修正（重要，早期判断错了）**: 一度认为「IDE 拿不到 http_proxy 所以硬走 TUN」，实测推翻 —— `pgrep -f language_server` 后读 `/proc/<pid>/environ` 确认该进程带着 `https_proxy=http://127.0.0.1:7890`，`ss -tnp` 也显示 7 条 ESTAB 连向 `127.0.0.1:7890`，因此 Antigravity 一直走 7890 代理口，**与 TUN 无关**，后续排查不要再往 TUN / MTU 方向走
  - 病灶: 当前节点 `🇺🇸美国ai-0.1倍率` 为 `vless + flow: xtls-rprx-vision + REALITY`（`server: 134.195.101.76`，伪装 SNI `cdn-dynmedia-1.microsoft.com`，`client-fingerprint: ios`），与 `google-antigravity/antigravity-cli#1096` 报告者环境逐字相同（大陆 + VLESS + REALITY + xtls-rprx-vision + 美国节点）；XTLS Vision 的 TLS-in-TLS 拼接在「静默思考 + 突发大帧」形态下易失步，表现为内层 TLS 记录校验失败
  - **TUN 参数实验结论（踩坑，勿重犯）**: 曾把 `tun.stack` 改 `system` 并加 `mtu: 1360`，重启后 **TUN 彻底不转发**（连 baidu 都 10 s 超时，仅 7890 代理口正常），已回滚 `gvisor` 并验证恢复（gstatic 0.56 s、30 MB 跑 3.36 MB/s）；`system` 栈在本机（niri + wlan0）不可用；且 FlClash GUI 的配置模型不含 `mtu` 字段（二进制里 `FlClash` 0 处匹配、`FlClashCore` 40 处），`patchClashConfig.tun.mtu` 会被渲染阶段直接丢弃，界面与配置文件两条路都设不了 TUN MTU
  - 保留的唯一改动: `keep-alive-interval` 30 → 15（压缩 NAT 空闲回收窗口，无害）；备份在 `~/tmp/flclash-backup/`；该文件不由 chezmoi 管理（只有 `~/.config/autostart/flclash.desktop` 在管）
  - 下一步: 换非 vision 节点验证 —— 46 个节点里 11 个 vision、35 个非 vision，优先试 hysteria2 的 `🇺🇸美国ai解锁-0.1倍率` / `🇭🇰香港家宽专线` / `🇯🇵日本专线-0.1倍率`，或 vless+ws 的 `🇺🇸美国1号-0.1倍率`

- **磁盘清理与软件卸载 (2026-11-18, 已完成)**:
  - 主因: `~/.cache/Shelly/db/sync/` 被 shelly AUR 助手泄漏 19583 个 `.db.part.*` 半途下载碎片，占 48.2 GB（真正的 sync 库只有 8 个文件 15 M），已全删只留 `.db`
  - 用户级清理: `~/.cache/uv` 15 G、`~/.cache/paru` 6.1 G、bettbox 数据 65 M 与构建缓存 89 M、`~/.config/BetterDiscord` 孤儿（Discord 早已不在）、`~/.local/share/baloo` 1.6 G（`baloo` 包根本没装，前任 KDE 死索引，niri 下从未运行）
  - root 级清理（已跑 `~/tmp/cleanup-root.sh`）: paccache -rk1 把 pacman 缓存 44 G → 17 G；卸 `bettbox-bin`（`/usr/share/Bettbox` 与 `Bettbox.desktop` 一并消失）、`clash-verge-rev-bin`（含无主 unit `/etc/systemd/system/clash-verge-service.service`）、`neofetch`；清孤儿包 13 个
  - **误伤提醒**: 重算孤儿时 `xdotool`、`zip`、`python-tqdm` 也被判为孤儿并删掉，`zip` 已用 `pacman -S --needed zip` 补回（AUR 打包/解压依赖它），`xdotool` 经查 0 处引用未补回
  - 软件卸载: 旧版 `splayer_ba7680d8...`（~/Applications 下 158 M，配 appimagekit 启动器，已删；`splayer-next-bin` 保留完好）、`mimo-desktop`（包 + `/opt/Xiaomi MiMo` 942 M + `~/.config/Xiaomi MiMo` 709 M）、`shelly`（包 + 缓存 3.9 G + 图标 54 M + `shelly-notifications.service`，该单元 enabled+active 但二进制随包已删，靠 `Restart=on-failure` 每 5 s 空转，已 stop/disable/删单元）
  - NyanoMuse/nanoMuse 应用层全清: `~/.local/opt/nyanomuse{,-desktop,.bak-20261101}` 共 3.4 G、`~/.config/nyanomuse-desktop` 842 M 与 `nanomuse-desktop` 24 M、`~/.local/share/applications/nyanomuse-desktop.desktop`、autostart `nanomuse-desktop.desktop`、`~/.local/bin/{nanomuse-desktop,nanomuse-bridge,nyanomuse-bridge,nanomuse.bak-20261101,nanomuse-mobile-sync.sh}`、用户单元 `nyanomuse-cloud.service`（已 stop/disable/删）、`~/.config/environment.d/nyanomuse.conf`（内含 `NYANOMUSE_RELAY_URL` / `NANOMUSE_CLOUD_URL=https://nyanomuse.lanrhyme.top`）
  - **源码已推送后删除**: `~/Projects/NyanoMuse` 8.8 G —— 本地 main 曾领先 origin **27 个未推送提交**，已 `git push origin main`（`afad1368..c6a5f919`）并用 `git ls-remote` 确认远端 HEAD 与本地一致后删除，恢复方式 `git clone https://github.com/LanRhyme/NyanoMuse.git`
  - 家目录残留一并清理: `~/.nyanomuse`（含 goals / memory / reminders / triggers 四个 sqlite）、`~/.nanomuse`（指向 `~/.nyanomuse` 的符号链接）、`~/nanoMuse`（soul-sync，19 M）、空目录 `~/NyanoMuse`；删除前已打包备份 `~/tmp/nyanomuse-data-backup-20261118_122439.tar.gz`（5.6 M）
  - **特意保留未删**: `~/Projects/dsh-go-plugin/node_modules/dsh-go-nyanomuse-memory` 是指向 `../packages/memory` 的符号链接，属独立的 dsh-go-plugin 项目源码；各 `~/Projects/*/.git/mimocode-project-id` 为 1 字节项目标记
  - 小米 MiMo 的 CLI 版一并删除: `~/.mimocode`（180 M，`@mimo-ai/plugin`）、`~/.config/mimocode`、`~/.local/share/mimocode`、`~/.local/state/mimocode`、`~/.cache/mimocode`、空的 `~/XiaomiMiMoProjects`，合计 417 M
  - 结果: 占用 80% → **68%**，可用 142 G → **232 G**
  - AUR 助手剩 `paru 2.2.0` 与 `yay 13.1.0`，按 AGENTS.md 规范日常用 paru

- **Tailscale PC 侧掉线根因与自愈看门狗 (2026-11-17, 已完成)**:
  - 现象: 本机在控台显示 offline、控台同步失败，journal 里 `controlhttp: failed dialing` 约 195 次/小时且持续 2 小时不自愈，当天 12:36 与 15:18 各掉一次
  - 根因: `/etc/systemd/system/tailscaled.service.d/proxy.conf` 把 tailscaled 钉在 `127.0.0.1:7890`，而 Tailscale 受限 DNS 解析器拒绝 IP 字面量代理地址（`dnscache: unexpected hostname "127.0.0.1" doesn't match expected "controlplane.tailscale.com"`），DialPlan 拨号路径永远失败只剩回退路径，FlClash 换节点或重载配置切断长连接后即长期退避
  - 修复: `tailscale down && tailscale up`，operator 权限即可完成，重注册返回 `machineAuthorized=true` 不需重新登录，netmap 立刻恢复
  - `proxy.conf` 不能删: 直连实测 TCP 能握手但 TLS 被切断，属 GFW 特征，控制面与 DERP 必须走 7890 代理
  - 链路现状: 两端只能走 DERP 中继（K60→hkg、平板→nue），RTT 650-900ms，原因是 Clash TUN 代理了 tailscaled 的 UDP 使 P2P 打洞失败
  - 看门狗: `~/.local/bin/tailscale-watchdog.sh` + `tailscale-watchdog.service`（enabled），每 60s 判一次、连续 2 次命中才动手，动手前先验 7890 与 controlplane 可达，600s 冷却，`BackendState` 非 Running 一律不干预，空跑用 `TS_WATCHDOG_ONCE=1`
  - serve 现状: `:443 → 127.0.0.1:8787`、`:5000 → dufs(127.0.0.1:5000)`，访问用 `https://cachyos.tail1d48f3.ts.net:5000/`
  - **11-18 二次故障: 代理没开机自启 (已修)**: 10:26 重启后 FlClash 没起，tailscaled 全程 `proxyconnect ... connection refused`（225 次），控台连不上一直卡到 10:40 手动打开代理；根因是 `~/.local/share/com.follow.clash/shared_preferences.json` 里 `autoLaunch:false` 而 `autoRun:true`，已加 `~/.config/autostart/flclash.desktop`（systemd 的 xdg-autostart generator 已生成 `app-flclash@autostart.service`），开机自动拉起并自动连 TUN
  - **看门狗 v2（11-18 升级）**: 同类日志 600s 节流（原来 24 小时刷了 270 行）、自愈后改为每 5s 轮询最多 45s 才判定成败（原来只等 5s，17 号两次「自愈后仍失联」都是误报，实际两分钟内就恢复了）、代理不通与机场不可达时发桌面通知说明原因

- **DSH 与插件升级 (2026-11-17, 打包已完成、安装待执行)**:
  - `deepseek-harness-bin 0.2.2rc.1-1` 已审查 PKGBUILD 并构建打包（来源官方 npm `@deepseek-ai/dsh@0.2.2-rc.1`），归档于 `~/tmp/deepseek-harness-bin/` 与 `~/.cache/paru/clone/deepseek-harness-bin/`，**当前系统里装的仍是 0.2.0rc.2-1**，升级命令 `sudo pacman -U ~/.cache/paru/clone/deepseek-harness-bin/deepseek-harness-bin-0.2.2rc.1-1-x86_64.pkg.tar.zst`
  - 新装 `ds-harness-remote@0.6.5`（P2P/WebRTC 端到端加密远程接入），写入 `~/.dsh/profiles/web/package.json` 的 dependencies 与 bundles，移除旧 `dsh-remote`
  - 修复 `dsh-dream-skin` 切 npm 官方包 `^11.16.0`、`dsh-opencode-zen` 补 `cordis.patch.yml`、`dsh-better-sidebar` 升 0.31.1 并保留 0.2.0-rc.2 兼容豁免；同轮升级 modlens 3.27.5 / modsearch 5.10.14 / agy-link 0.6.29 / turn-fold 0.7.3 / pocket 2.13.1 / context 0.85.1 等
  - 清理 `cordis.patch.yml` 里 18 项废弃插件补丁，禁用未安装的 codex/cursor/acp 告警消除红色刷屏；`~/.local/bin/dsh` 包装脚本无参默认走 `web` profile，已入 chezmoi
  - 配置备份 `~/tmp/dsh-web-backup-20261117081034/`

- **完美主义打分器交付并线上化 (2026-11-12, 已交付)**:
  - 代码 `~/Projects/perfectionism-scorer`，零 npm 依赖无构建；完整 v2-v13 迭代细节、DO 钉死旧代码的坑、反引号 heredoc 事故都在 `~/MEMORY-archive.md` 同名条目
  - 大陆生产 `http://47.95.242.43:8890/`（阿里云，systemd 单元 `perfectionism-scorer`，运行用户 `scorer`，`THINK_SCALE=0.8`），Cloudflare 独立版 `https://scorer.lanrhyme.top/`，两套数据不互通，现场用大陆（e2e p50 582ms 对 CF 的 1131ms）
  - 现场放映走 `/present` 一页到底 14 页放映稿，空格翻页，揭底 15 步约 30 秒；`/admin` 揭底与导出、`/board` 大屏、`/ppt` 旧版
  - v13 压测: 大陆 80 并发 714 次提交 100% 成功（p95 663ms）、120 并发 1077 次成功（p95 658ms），CF 60 并发 534 次成功（p95 1062ms），双端数据均已清零
  - 这台机器上 `wrangler` 早就 OAuth 登录过（`~/.config/.wrangler/config/default.toml`），部署直接 `npx wrangler deploy`

- **K60 桌面拦截第三方 app 钉小组件 (2026-11-10, 处理中)**:
  - 真因是 OplusLauncher 自己的白名单不是权限: `AddItemActivity.isAllowedAddWidget()` 只放行系统应用、可卸载预装、持 `oplus.permission.OPLUS_COMPONENT_SAFE`、`WidgetControlHelper.isInWhiteList`，否则弹「请长按桌面后到卡片-插件添加」并 finish
  - 白名单来自 RUS 云配置 `app_nebula_fwk_widget_wl`，本机该 provider 不存在且 APK 里没有同名 asset → 白名单恒空；总开关 `FeatureOption.isSupportWhiteListControl()` 国内机型恒 true
  - 绕行方案按代价排序: LuckyTool 已启用的「移除组件添加请求白名单」/ 自写 LSPosed hook `WidgetControlHelper.isInWhiteList` 返回 true / 系统化到 `/system_ext/priv-app` 走 isSystemApp 分支（副作用是该 app 不能正常更新）
  - 排查备忘: 桌面布局在 `/data/user_de/0/com.android.launcher/databases/launcher.db` 的 `singledesktopitems_draw` 表（widget itemType=5、卡片 itemType=100），**没有 favorites 表**；中间产物在 `~/tmp/k60-launcher/`

### 归档索引

`~/MEMORY-archive.md` 是索引，条目原文按年份分卷存放（当前只有 `MEMORY-archive-2026.md`，93 条，2026-09-12 ~ 2026-11-12），最近一次整理 2026-11-17
- 2026-11（5 条）：打分器 v2-v13 完整迭代、QQNT 琉璃主题、Zen 拿不到代理、逃生汉化与星语猫娘桌宠
- 2026-10（85 条）：noctalia 5.4 切换与 v5 配置分层、polkit 缺失、Steam 大屏模糊、盖世小鸡手柄、影之刃零优化、鼠标卡顿 PRIME offload、10-26 平板通信共享掉线与 Tailscale 双端自愈、10-18~10-25 ReveriePaint-native 六项与 K60 ColorOS 16.1 脏刷、10-19~10-23 NyanoMuse 四十余项、10-18~10-19 nanoMuse 全端部署与 UU 远程被控端
- 2026-09（3 条）：设备刷机与备份、MicYou 迁移、Bettbox 切换、Dufs+Cloudflare、ReveriePaint v1.4.0

## 设备

### Redmi K60 (mondrian / ed3fdd92)
- 系统：ColorOS 16.1 / Android 16（ROM: ClearSkys 移植版，基底 OnePlus Ace 6，内核 5.10.246-AetherKernel），SukiSU Boot root
- 底层备份：位于 `~/刷机/k60/原厂备份/`（EFS/基带 `modemst1/2`、`fsg/fsc`，校准 `persist/persistbak`，`devinfo`，HyperOS 4 双槽位全套原厂镜像）
- 模块链：YABP、Zygisk Next (匿名内存模式，enforce-denylist 保持 0)、Vector (service.sh 修正为 unshare -m)、Tricky Store + TS Enhancer Extreme (内置 keybox)、HMA-OSS Zygisk、Material You for ColorOS、magic_mount_rs
- 激活 Xposed：LuckyTool v1.3.4、CorePatch v4.9、InxLocker（已启用并绑定 android/0，配套 InstallerX Revived 锁定默认安装器）、WeType-Kaomoji、WeTypeHook、couiexpressive、soulfrog
- 授权机制：轻量主板 ID 验证（本机 ID `0x0000043bfce1db8a`），授权凭据位于 `/mi_ext/product/etc/security/verificationlist.bin`（SHA-256 Token）；补丁包采用 Zip 伪加密，消除中心目录标志位后卡刷成功
- adb 要点：操作前核对 `dumpsys window mCurrentFocus`；用户使用手机时切勿抢占操作
- 远程接入链（root 守护，不走 Tailscale App）：二进制与状态在 `/data/adb/tailscale/`（`tailscaled --state=... --socket=... --tun=tailscale0 --netfilter-mode=off`），开机由 `/data/adb/service.d/tailscaled.sh` 拉起并自带 30s watchdog（uidrange 0-0 出口规则 + 控制面连续不可达自愈），`/data/adb/service.d/adbd-tcp.sh` 设 `service.adb.tcp.port=5555`，PC 侧 `~/.local/bin/adb-autoconnect.sh` 每 10s 自动 `adb connect`
- 血泪坑 (2026-11-10)：KernelSU 只执行 `/data/adb/service.d/` 下带 +x 的脚本，文件被重新落盘掉执行位后开机静默跳过（日志 `ksud::module: /data/adb/service.d/xxx.sh is not executable, skip`），表现为 tailnet 里 lastseen 停在数天前且 5555 不通；排查顺序 `logcat -d -b events | grep KernelSU` → `ls -la /data/adb/service.d/` → 修复 `chmod 755` 后手动 `sh /data/adb/service.d/tailscaled.sh`，平板侧同款脚本未掉位则照常运行

### 一加平板2 Pro (OPD2413 / c84b9192)
- 硬件规格：骁龙 8 至尊版 (SM8750P / sun 平台)，Wi-Fi 版开发者选项 OEM 解锁后 Fastboot 物理音量键确认秒解
- 系统内核：ColorOS 17 (`OPD2413_17.0.0.103(CN01)` / Android 17 / SDK 37，槽位 `_b`)，原厂 GKI 内核 `6.6.118-android15-8-gc4127a25dcf3-ab15863337-4k`，KowSU Pro v3.3.0-99 (`35700` / UAPI=2) LKM 模式修补 `init_boot_b`（`kowsu_init_boot_17.img`，暂未刷 SuSFS 定制内核）
- 原厂备份：位于 `~/刷机/一加平板2Pro/原厂备份/`（ColorOS 16：`stock_boot.img` 96MB、`stock_init_boot.img` 8MB；ColorOS 17：`17.0.0.103/boot.img` 96MB、`17.0.0.103/init_boot.img` 8MB）
- 模块链：YABP、Zygisk Next 1.5.0 (匿名内存, `enforce_denylist=0`)、Tricky Store v1.4.1 + TS Enhancer Extreme v1.0.0、HMA-OSS Zygisk oss-166、magic_mount_rs、nanomeow-rootd；`zygisk_vector` (v2.2, `service.sh` 已改为 `unshare -m`)、`material_you_for_coloros`、`google_pixel_fonts` 升 ColorOS 17 前已标停待兼容验证 (JamesDSP 因 Android 16 AIDL 架构不兼容已移除)
- 激活 Xposed：LuckyTool v1.3.4、CorePatch v4.9、fuckbiliads、InxLocker（已启用并绑定 android/0，配套 InstallerX Revived 锁定默认安装器）
- 游戏防检测 (三角洲行动 com.tencent.tmgp.dfm)：
  - 内核层：KernelSU `kernel_umount`、`selinux_hide`、`avc_spoof` 特性全开并持久化保存
  - 属性伪装：TS Enhancer Extreme 伪装 `green` 与锁 bootloader；Tricky Store `target.txt` 纳入名单；Vector Xposed 白名单机制对游戏零注入
  - 应用列表隐藏：HMA-OSS 直写双路径配置（`/data/misc/hide_my_applist_aimdadlejpdcwkeh/config.json` 属主 `system:system` 600 与 `/data/user/0/org.frknkrc44.hma_oss/files/config.json` 属主 `u0_a346:u0_a346` 600），屏蔽 KowSU Pro、Vector、LuckyTool、CorePatch、fuckbiliads、HMA-OSS
  - 运维脚本：`~/.local/bin/android-hide-app`（`android-hide-app [-l] [-r] <包名>`），自动维护双路径与 Tricky Store 名单，全静默执行无触摸交互
- 禁忌红线：严禁刷入第三方 Recovery；严禁跨版本/降级刷机触发 ARB 熔断；严禁使用手机端防误触或手写笔旁路模块（`patch-trackmotion`、`disable-stylus-blocker`）以保护平板原生防误触与手写笔功能
- 联网拓扑（关键）：Wi-Fi 版无蜂窝，日常靠手机的「通信共享」取网 —— 平板侧 `ovnet1 192.168.250.254/24` + `bt-vnet 192.168.199.1/24`，默认路由经 `bt-vnet` 链路本地网关指向手机（手机侧对应 `bt-vnet 192.168.199.2/24`）；共享链路一断平板立刻整机断网，表现为 tailnet 里先 `offline`（控制面 long-poll 超时）再彻底 ping 不通，而手机自身始终在线

### 一加 15T (PLZ110 / 3B162B005PT00000)
- 硬件规格：骁龙 8 至尊版 Gen 5 (SM8850 / canoe 平台)，MemTotal 约 15 GB，/data 455G（当前已用 116G）
- 系统内核：ColorOS 17.0.1.200(CN01) / Android 17 (SDK 37)，内核 `6.12.69-android16-6`（GKI 6.12），槽位 `_a`，安全补丁 2026-09-01，构建 `PLZ110_17.0.1.200(CN01)`
- 免 Root 权限链：Shizuku+ `af.shizuku.plus.api` 13.7.0.r3511 服务器 `shizuku_plus_server` 已跑通；Dhizuku 2.13.1 已设为 Device Owner（2026-12-12，未删账户，方法与副作用见最近动态）
- 当前状态：**完全原厂未解锁**（`ro.boot.flash.locked=1` / `verifiedbootstate=green` / `ro.secure=1` / `ro.debuggable=0` / `sys.oem_unlock_allowed` 为空 / 无 `su` / 无 `/data/adb`）
- 解锁进度：深度测试申请审核中，**约 2026-12-12 后才获得解锁资格**；在此之前不得做任何解锁尝试或刷机动作
- 接入方式：目前只有 USB（`usb:3-6.3`，序列号 `3B162B005PT00000`）；未 Root 故无 Tailscale 远程 adb 通道
- 禁忌红线：未解锁期间严禁任何 fastboot 刷写；骁龙 8 至尊版 Gen 5 同享 ARB 硬件熔断风险，禁止降级与第三方 Recovery
- 待办：解锁后先归档原厂 boot/init_boot 至 `~/刷机/一加15T/原厂备份/` 再修补刷入；按 Android 17 (SDK 37) 路线搭建 Root 生态（Zygisk Next `enforce_denylist=0`、Vector `service.sh` 用 `unshare -m`）；Root 并部署 tailscaled 守护后把新机 IP 补入 `~/.local/bin/adb-autoconnect.sh` 与 `adb-autoconnect.service`

### 盖世小鸡 启明星2 (GameSir Nova 2 Lite)
- 识别特征：VID `3537` (Zikway/GameSir)，接收器按手柄平台模式换身份 —— Xbox 平台 `045e:028e`(本机枚举失败)+ 备用 `3537:1098`，Switch 平台 `057E:2009`，PS4 平台 `054c:09cc` DualShock 4
- 组合键：【X+HOME】2.4G 接收器（绿灯）·【B+HOME】蓝牙（蓝灯）·【A+HOME】安卓（黄灯）· 长按 Home 5 秒关机 ·【Home+截图键】3 秒强制配对 ·【菜单键+视图键】切回绿灯
- 现状：**PS4 平台模式 + 2.4G 接收器** 为已验证可用配置（USB 呈现为 `054c:09cc`，hid-playstation 接管，`ps-controller-battery-*` 电量可读）；Xbox 平台模式下 dongle 的 `045e:028e` 身份在本机 xHCI 口上会枚举超时，无线不可用
- 官方文档：`https://doc.xiaoji.com/zh/n2lite/`（手柄）与 `https://doc.xiaoji.com/zh/n2litedongle/`（接收器）

## 桌面环境

- 显示管理器：`greetd` + `noctalia-greeter`，壁纸与多显示器布局依赖 Noctalia 设置 → Shell → 安全 → Sync Now；`/etc/greetd/config.toml` 的 default_session 为 `/usr/bin/noctalia-greeter-session`（user greeter），initial_session 为 `niri-session`
- 提权通道：`polkit-kde-agent` **至今未安装**（`pacman -Q` 为空），niri autostart 里 spawn 的 `/usr/lib/polkit-kde-authentication-agent-1` 因此不存在，`pkexec` 直接报 `Error creating textual authentication agent`；需要时装 `sudo pacman -S polkit-kde-agent`（依赖基本就位），在此之前提权只能由用户在交互终端执行 sudo，旧记录里的 `~/tmp/switch-greeter.sh` 已随 tmp 清理不复存在，greeter 仍是 `noctalia-greeter-git 1.0.0.r168` 未替换；`sshd` 常开可作远程兜底，`getty@tty2` 默认关闭
- 主题引擎：`~/.config/noctalia/morandi-gen.py` 统一生成莫兰迪配色（含 write_ghostty/write_fastfetch/write_fcitx5/write_pi/write_bilibili_danmaku/write_hyprland/write_idea/write_antigravity_ide）；新应用主题化必须扩展此脚本，严禁直改应用配置；Wine 应用与 Krita 不走主题引擎
- Noctalia：官方源 `5.4.1-1.1`，运行期实际读写 `~/.local/state/noctalia/settings.toml`（chezmoi 托管），`~/.config/noctalia/settings.json` 是 v4 遗留、运行时不读；5.4 起调色板键名 `surface_variant`→`surface_container`、`outline`→`outline_variant` 但主题生成时新旧双写，`morandi-gen.py` 无需改；Luau 沙箱**不提供 `io` 库**，读文件用 `noctalia.readFile(path)`；重启顺序必须先 `pkill -P $(pgrep -x noctalia)` 清 runStream 子进程再杀主进程，否则复制通知会重复
- Niri：动画 stiffness 180-220 / damping-ratio 0.8 弹性轻柔滑行（cfg/animation.kdl）；窗口间距 8px（cfg/layout.kdl）；全局 opacity 0.98 + blur true（`draw-border-with-background false` 必设防聚焦实心边框）；全局规则排除 Krita/Loupe/Kando/SPlayer/cs2/gamescope/steam 与全部游戏窗口类（`steam_app_.*`、`pbz[.]exe`、`OLGame.*`、`.*[Oo]utlast.*`），**排除必须在全局规则里写 exclude，补专属规则不生效**；游戏专属规则给 `open-fullscreen true` + `variable-refresh-rate true` + 关模糊
- Ghostty：输入法修复依赖 wrapper `~/.local/bin/ghostty`（`env -u GTK_IM_MODULE` 解决不转发 key release 导致 fcitx5 状态机异常）；term_bg 公式 `max(l_b+0, 4)`；集成 Master GLSL 光标着色器与连字支持
- Fcitx5：bamboo-dark 皮肤（morandi-gen 注入），竖排候选，rime_ice（雾凇拼音）；支持 niri ext-background-effect 候选框模糊
- Fastfetch：write_fastfetch 全量生成 config.jsonc；源码中 ≥U+F0000 码点必须使用 8 位 `\U000FXXXX` 转义
- OBS：屏幕采集依赖 mesa EGL 核显渲染（强制覆盖 desktop Exec：`env -u __NV_PRIME_RENDER_OFFLOAD -u __GLX_VENDOR_LIBRARY_NAME __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json obs`）；编码器使用核显 QSV（`obs_qsv11_v2`）；B 站推流插件位于 `~/.config/obs-studio/plugins/bilibili-stream-for-obs/`（含 PR #27 扫码登录补丁）
- Caelestia KDE Shell：KWin 6.7.4 + caelestia-shell 2.4.0 精简安装，配置位于 `~/.config/quickshell/caelestia/`，会话 `~/.local/bin/start-kwin-caelestia.sh`；缩略图依赖 PipeWire，nvidia.conf 严禁设全局 PRIME offload 变量防黑屏
- 显卡策略：默认全部走核显，严禁在 `environment.d/nvidia.conf` 或 niri `environment` 段设全局 PRIME offload（面板与合成器都在核显，全局强制独显会让每帧跨 GPU 拷贝并吃掉 144Hz 帧预算）；需要独显用 `prime-run` 前缀，桌面项覆盖见 `~/.local/share/applications/` 下的 blender / org.kde.krita / DaVinciResolve / com.lunarclient.LunarClient
- Zen 浏览器 (Flatpak)：已用 `flatpak override --user --unset-env` 去掉三个 NVIDIA 变量改走 Mesa 核显；user.js 仍启用 `layers.dmabuf.disable=true` 防止 2D canvas 合成失效；D-Bus portal 授权只读访问 fcitx5 目录；**代理必须写死在 user.js（手动 127.0.0.1:7890）**，沙箱内没有 dconf 模块，系统代理对它有等于无
- SPlayer-Next：AUR `splayer-next-bin`，二进制 `/opt/SPlayer-Next/SPlayer-Next`，命令 `/usr/bin/splayer-next`
- slugcatpet 桌宠：`~/Projects/slugcatpet`，GTK3 窗口必须设为 Layer.TOP；GTK3 桥按 Qt 侧 `_dirty_rect` 算好的脏矩形做 `queue_draw_area` 局部重绘，禁止退回每帧整屏 `queue_draw`（全屏透明面整屏重绘会把合成器整屏混合负载拉满）

## 项目

### perfectionism-scorer 打分器 — `~/Projects/perfectionism-scorer`
- 心理汇报《完美主义》开场游戏：扫码后 120 秒内反复改一句话拿分，结尾揭穿「分数有刻度，只是它量错了东西」
- 零依赖 Node 服务（无 npm 依赖无构建）+ SSE 实时推送 + 每 400ms 原子写 `data/state.json`；状态机抽在 `lib/game.mjs` 纯函数，Node 与 Durable Object 共用一份
- 分数模型：基准 72..88（单次可掉 4 涨 3）+ 个人偏移 ±3 + 内容项 0/2/5 → 全场 69..96；内容项只认字数/标点种类/分句数；同句同分靠「文本 FNV 哈希 → 分数」memo，否则改回旧版本分数会变、两次就被试穿
- 二维码 `lib/qr.mjs` 自研（v1-10 字节模式、掩码按惩罚分择优），`npm run check:qr` 用 zbarimg 验证
- 路由：`/`→play、`/board` 大屏、`/admin` 揭底与 CSV 导出、`/present` 放映稿、`/ppt` 旧版
- 工具：`tools/seed.mjs` 造数、`tools/stress.mjs` 压测、`tools/shot.mjs` CDP 截图（复用 playwright 缓存里的 chromium，服务与截图必须在同一次 bash 调用里起）

### MoClock 墨钟 — `~/Projects/MoClock`
- Material 3 风格安卓桌面时钟小部件（Compose 主界面 + Jetpack Glance 小部件，包名 `io.github.lanrhyme.moclock`），5 种版式（数字/表盘/文字/双城/日历）+ 30 余项配置 + 7 套预设
- 工具链：AGP 8.7.3 / Gradle 8.11.1 / Kotlin 2.1.0 / Compose BOM 2024.12.01 / Glance 1.1.1，compileSdk 35、minSdk 26；依赖解析需阿里云镜像兜底（mavenCentral 的 repo1 会 403）
- 配置双写：DataStore `moclock_settings`（app 内列表用）+ Glance Preferences 状态（小部件渲染真实来源，写入即触发重组，顺带解决时间不刷新）；state 里 cfg/dark/dynamic/seed/tick 五键
- 排版纯函数在 `design/`（Metrics 尺寸、ClockText 文案、Palette 取色、AnalogFace 画表盘、MonthGrid），Glance 渲染器与 Compose 预览共用同一份，保证预览≈桌面
- Glance 1 没有 rotate/Canvas：表盘用 android.graphics 画成 Bitmap 再交给 `Image(ImageProvider(bitmap))`
- 刷新：AlarmManager 整分对齐，开秒且亮屏时 1s 一次，息屏降回整分；TIME_SET/TIMEZONE/DATE/BOOT/MY_PACKAGE_REPLACED 均重排
- 构建：`./gradlew :app:assembleDebug`（release 走 R8，2.1MB）；验证机 emulator-5554 与平板 100.107.36.2:5555
- **视觉口径**：Pixel 排版——大数字 sans-serif-light、冒号与数字同色、日期紧跟时间下方（`dateSize=0.26*timeSize` clamp 12–18）、内边距 18dp、时间上限 96dp；表盘为 `DialStyle.PIXEL` 素盘（12 短刻度 alpha195 + 圆头锥形指针 + 中心双点），默认关秒针
- 装机：K60 `100.127.72.106:5555` 已装 release APK（versionName 0.1.0）；注意 Tailscale 上 `adb install` 会卡死（stream install 挂住），可靠做法是 `adb push` 到 /data/local/tmp 再 `pm install -r`，`adb kill-server` 后需要 `adb connect` 重连
- **未完成验证**：桌面侧无法自动化加小部件（Pixel Launcher 上 `requestPinAppWidget` 返回 false，根因见最近动态的 OplusLauncher 白名单条目），真实 Glance 渲染尚未在真机确认；`app/src/debug` 里有 `DebugHostActivity` 可用 AppWidgetHost 直连渲染，需先拿到 BIND_APPWIDGET
- 副作用记录：曾为跑截图用 `emulator -avd Medium_Phone_API_36.1 -wipe-data`，该 AVD 原有数据已被清空

### MiuiCamera-Fix — `~/Projects/MiuiCamera-Fix`
- 小米澎湃OS移植包相机机型与版本校验不匹配强退修复 Xposed 模块（Java + Xposed API 82，目标包 `com.android.camera`，测试机 ed3fdd92）
- 包名：`io.github.lanrhyme.camerafix`
- 机制：Hook `G6.c.w()` 返回 `false`，Hook `G6.e.g()` 修正 `f2302a = Boolean.FALSE`，Hook `ActivityBase` Handler 丢弃 Message 11 退出消息
- 仓库：`https://github.com/LanRhyme/MiuiCamera-Fix`（Release Tag `v1.0.0`）
- 构建：`./gradlew assembleRelease` + `adb install -r app/build/outputs/apk/release/app-release.apk`

### WeType-Kaomoji — `~/Projects/WeType-Kaomoji`
- 微信键盘表情面板颜文字注入与分类增强 Xposed 模块（Kotlin + LibXposed API 102，目标包 `com.tencent.wetype` 3.5.3，测试机 ed3fdd92）
- 包名：`io.github.lanrhyme.wetypekaomoji`
- 机制：`w.C` 注入分列数据，`a1.b0`/`a1.a0` 移除推荐表情并将颜文字置首；`x.getItemViewType` 隔离独立复用池类型 88；`ImeEmojiBoardView` 注入胶囊分类栏；内置 250+ 萌系颜文字
- 仓库：`https://github.com/LanRhyme/WeType-Kaomoji` 与官方模块源 `Xposed-Modules-Repo/io.github.lanrhyme.wetypekaomoji`（Release Tag `1-1.0.0`）
- 构建：`./gradlew assembleRelease` + `adb install -r app/build/outputs/apk/release/app-release.apk` + `adb shell pkill -9 -f com.tencent.wetype`

### pi-web / pi-neostudio — `~/Projects/pi-web`
- 基于 agegr/pi-web 的 pi agent Web UI（Next.js 16 + React 19 + Tailwind 4，端口 30141），独立语义化版本发布（npm 包 `pi-neostudio` + GitHub Release）
- 上游同步：选择性移植（带 postinstall 空 bgColors 守卫）；`npm run dev` 运行；构建需注意生产环境变量覆盖，发布走 GitHub Actions matrix
- 发布鉴权：npm 需使用 Granular Access Token（绕过 2FA 进行发布）

### ReveriePaint-native — `~/Projects/ReveriePaint-native`
- 笔刷与手势引擎绘画软件（Kotlin + C++/Krita 核心，包名 `com.reverie.paint`，测试机 ed3fdd92）
- 笔刷：KisBrushOp::paintLine + KisFakeRunnableStrokeJobsExecutor 同步驱动异步管线；静态注册 kritadefaultpaintops_static 防 DSO 段错误；ScratchpadCanvas 试画栏改用 awaitEachGesture 零延迟捕获单击打点与笔画起点并读取 historical 高频采样点，按弧长均匀插值步进 dabs，解决线条断裂成点阵虚线问题
- 图层架构：手势消费仲裁与 combinedClickable 共存；列表级长按接管拖拽；松手冻结 pendingOrder 存层名防索引错位；向下合并解除源层剪裁通道限制并原子化事务与图层移除
- 快捷键与外接键盘：StylusDriver 与手写笔 Adapter 增加 isStylusKeyEvent 判定；keyEventToString 兼容 Meta 与 Ctrl 统一映射；handleKeyEvent 引入长按连发节流与单次触发限制
- 手势与拾色：解除 canEyedrop 对 !penOnlyMode 的限制，单指长按画布吸色与手写笔吸色并存；ACTION_MOVE 增加长按容差检测；双指捏合平移触发时立即执行 cancelPendingShapeGesture 回滚首指误落节点
- 渲染引擎与投影管线：renderToBuffer 在后台异步调度器活跃时强制 waitForDone 阻塞等待合并完成，空闲时才由 compositeLayersRange 毫秒级同步合成笔画与预览脏区，杜绝多线程并发读写 projection 瓦片导致的 KisTiledExtentManager SIGABRT 闪退
- 崩溃诊断引擎：接入 ReverieCrashHandler (C++) 信号安全拦截器与 128KB 独立信号备用栈，捕获 48 帧 Native 符号栈与寄存器状态；Java 层集成 Thread.UncaughtExceptionHandler；双端搭载容量 25 条的 Breadcrumbs 环形操作轨迹；启动阶段弹出 Morandi 诊断弹窗
- 构建：`scripts/build_native.sh`（QT_ANDROID_DIR=/opt/Qt6/6.6.3/android_arm64_v8a，纯 Kotlin 改动直接 assembleDebug）

### Horizon — `~/Projects/Horizon`
- 现代化 Android 平板浏览器（GeckoView + Mozilla Android Components + Rust Firefox Sync，前台 Jetpack Compose，针对一加平板 2 Pro 定制）
- 应用名 `Horizon`，包名 `top.lanrhyme.horizon`
- 架构特色：Zen / Arc 风格三态可折叠侧边栏、多工作区（Spaces）、同屏双开分屏（Split View）、WebExtensions 插件生态、全量 Firefox 跨端同步、Morandi 与 Material You 双轨动态色彩

### Krita 插件套件
- 源码位于 `~/.local/share/krita/pykrita/`（FolioLayers v1.2.1、AdvancedColorPicker v1.1.0、SimpleHSVSliders v1.0.1、MorandiUI、InfiniteCanvas v1.0.0、GmicFilters）
- 关键规范：打包 zip 根目录必须含 `<name>.desktop`（`ServiceTypes=Krita/PythonPlugin` 且 `X-Python-2-Compatible=false`）；Docker 必须继承 KisMainWindow 的 DockWidget；G'MIC 面板滤镜参数必须带显式参数并用 `-o[0]` 指定输出

### 其他项目
- **threejs-dragon-flight**：`~/Projects/Tests/threejs-dragon-flight`，3D 巨龙空域自由翱翔飞行模拟器，Three.js + 骨骼动画 + 云海粒子与音效
- **threejs-pistol-disassembly**：`~/Projects/Tests/threejs-pistol-disassembly`，3D 手枪机械结构拆解与精密爆炸图交互系统
- **voxel-jrpg-village**：`~/Projects/Tests/voxel-jrpg-village`，日式幻想体素村落 JRPG 网页，Three.js + Web Audio 程序化和弦合成
- **Pi Codex GUI**：`~/Project/pi-codex-gui`，Tauri 2 + bridge.js（RPC 模式下事件转发格式必须为 `{ ...ev, type: 'ui_request' }`）
- **bilibili-pixel-danmaku**：`~/Projects/bilibili-pixel-danmaku`，PySide6 弹幕助手，莫兰迪配色经 morandi_colors.json 热更新，启动项由 chezmoi 托管
- **Pi Agent TUI**：`~/.pi/agent`，zentui/open-tui 扩展，morandi-gen 的 write_pi 同步配色
- **Krita-MobileUI**：`~/Projects/Krita-MobileUI`（暂停中）

## 安装与服务

- **Tailscale (PC)**：`tailscale 1.104.5-1.1`，系统服务 `tailscaled`（drop-in `proxy.conf` 强制走 7890 代理，不可删）；`OperatorUser=lanrhyme`，常规操作免 root；自愈看门狗 `tailscale-watchdog.service`（enabled）；出网依赖 FlClash，已配 `~/.config/autostart/flclash.desktop` 开机自启；serve 配置见最近动态
- **nanoMuse / NyanoMuse**：已于 2026-11-18 完全删除（桌面端、CLI 链接、cloud 服务、源码仓库全部清除，详见「已弃用/已删除」）；手机上若仍装有 `io.github.nanomuse.app` 需另行 ADB 卸载
- **网易 UU 远程被控端 (uu-remote-bin 0.2.68)**：社区原生 Rust 被控端 `/usr/bin/uuremote-server`（构建特性 wayland,portal,engine-plugins，引擎库 `/usr/lib/uu-remote-linux/libuu-{wayland,portal}.so`）；用户服务 `uu-remote-native.service` 为 chezmoi 托管的**用户级覆盖版**，挂 graphical-session.target 随桌面启动（包版单元挂 default.target 会早于 niri 启动致黑屏，详见最近动态 12-03）；依赖 `/dev/uinput`（包带 udev 规则）；凭据在 `~/.config/uuremote/config.json`；自带 `doctor` / `desktop-video-probe` 等诊断子命令；包内另有 uu-virtual-desktop.service（Xvfb 虚拟桌面，未启用）
- **Antigravity 星语猫娘桌宠**：已于 2026-11-22 关闭（`~/.gemini/config/config.json` 的 `plugins["star-pet"].enabled=false` + 数据目录 `settings.json` 的 `enabled=false`，宿主重启后不再拉起 sidecar，页内 `#star-pet-host` 也不再注入；插件目录仍由 chezmoi 托管，想恢复把 enabled 改回 true 再重启）；插件位于 `~/.gemini/config/plugins/star-pet/`（main.mjs 编排 + layer.mjs Shadow DOM 图层），控制入口 `~/.local/bin/star-pet status|on|off|scale|state|log`，改的是插件数据目录的 `settings.json`（sidecar 每 2 秒重读）；皮肤只铺当前壁纸不覆盖主题变量，遮罩取宿主 `var(--background)` 默认 0.4；宿主重拉 sidecar 约 45 秒，识别新代码看 `pet.log` 里是否有新的 `injected layer`
- **FlClash（主力，Bettbox 已弃）**：AUR 包 `flclash-bin 0.8.93-1`，数据位于 `~/.local/share/com.follow.clash/`，mixed-port 7890，开机自启由 chezmoi 托管的 `~/.config/autostart/flclash.desktop` 拉起；TUN 设备名 `FlClash`，栈与 mtu 见最近动态；`~/.cache/Shelly` 曾泄漏大量 `.db.part` 碎片需定期清；`bettbox-bin` 已于 2026-11-18 弃用并卸载（原 mixed-port 同为 7890，谁先起谁占，BettboxCore 内置 SUID root 免密启 TUN）；`clash-verge-rev-bin` 同期卸载，7897 / 9097 早已无监听
- **Xiaomi MiMo（桌面版 + CLI）**：已于 2026-11-18 卸载，包与 CLI 目录全部清除；历史踩坑备忘：官方包漏打 `node-machine-id` 会导致登录缺 `deviceId`，曾于 PKGBUILD 补丁改读 `/etc/machine-id` 修复 `app.asar`
- **Dufs (WebDAV) & Cloudflare Tunnel**：AUR 包 `dufs-bin 0.46.0-2`；数据根目录 `~/WebDAV`（含 `reader/`、`backup/`）；监听 `127.0.0.1:5000`（全私有 Basic 认证，用户 `lanrhyme`，绑定必须留在 loopback 否则会抢 tailscale serve 的 5000）；配置 `~/.config/dufs/config.yaml`（权限 600）；搭配 `cloudflared-webdav.service` 绑定 `https://webdav.lanrhyme.top/`；systemd user 服务常驻自启（开启 linger）
- **MicYou**：本地包 `micyou 2.0.0.alpha.1-1`；Noctalia 插件开源于 `lanrhyme/micyou`；手机端安装于 K60；ufw 放行 8554/tcp、8555/udp、8443/tcp、5353/udp
- **企业微信**：deepin Wine 版 `com.qq.weixin.work.deepin`，容器位于 `~/.deepinwine/Deepin-WXWork`，启动脚本 `/opt/apps/com.qq.weixin.work.deepin/files/run.sh`
- **Waydroid**：Android 16 (LineageOS 23.2)，开启 Intel iGPU/GBM 加速；依赖 UFW 规则 `sudo ufw allow in on waydroid0`；脚本位于 `~/tmp/a16/`
- **DeepSeek Harness**：已装 `deepseek-harness-bin 0.2.0rc.2-1`（`/usr/bin/dsh`），`0.2.2rc.1` 已打包待装；Superpower 预设位于 `~/.dsh/.agent-presets/superpower/`；LLM 路由在 `~/.dsh/settings.yaml` 的 `llm-pi-ai.providers`（密钥只存 `~/.dsh/.credentials.yaml`）；接入 WFClub 中转 `https://api.wfclub.fun/v1`（route `openai`，默认模型 `deepseek-ai/DeepSeek-V4.1-Flash`，须显式加 `input: [text, image]` 才开识图）
- **Antigravity**：已升到 `antigravity 2.37.0-1`（Electron 44.9.1，2026-12-06，AUR 构建于 `~/tmp/aur-antigravity-237/antigravity/`，安装包 `antigravity-2.37.0-1-x86_64.pkg.tar.zst` 保留原处；2.36.0 没有留回滚包，要回滚得从 AUR git 历史重建，旧 2.35.1 包仍在 `~/tmp/antigravity-pkgbuild/`）；装包与重启脚本 `~/tmp/antigravity-update-20261206.sh`（退出旧窗 → sudo pacman -U → pulse / prism 各自安装器 → 按独显参数 relaunch）；网络直连易超时，依赖 FlClash TUN 透明代理正常连通；CLI 为 `~/.local/bin/agy`；**坑：`/usr/bin/antigravity --version` 不支持该参数，会直接拉起一个 GUI 实例并挂住脚本**，查版本看 `pacman -Q antigravity` 或 `main.log` 里 language_server 的 `--override_ide_version`；`pkill -f` 收窗口时模式别写进自身命令行（会被自己匹配掉，用 `register_loader[.]js` 这类字符类绕过）；`www.gstatic.com` 经当前节点 TLS 报 `unexpected eof while reading`，`--resolve www.gstatic.com:443:<真实IP>`（真实 IP 用 `dns.google` DoH 查，实测 142.251.156.120 可用）直连即可下载；pacman 事务里 snapper pre/post 钩子会报 `创建快照失败` / `无效的快照 '--type'`，属既有环境问题，不阻断安装
- **Antigravity Antigrative Dashboard（antigravity-pulse）**：源码 `~/Projects/antigrative-dashboard`（v0.9.24，MIT），插件目录 `~/.gemini/config/plugins/antigravity-pulse`；升级/安装统一走 `python3 manage.py install`（生命周期：`status` / `enable` / `disable` / `uninstall`，源目录必须保留），装完需整窗退出重开宿主；`manage.py status` 是排查首选（会报宿主版本、debug 参数配置、`inlineIntegration.state=mounted`；在 2.37.0 上实测 mounted 正常）；内嵌条在有对话的 composer 旁出现，0.9.24 起首页也会挂出「概览 / 模型 / 模型配额」用量面板；三图标紧凑态表示窄宽度（速度/缓存/上下文）；旧版备份在 `~/tmp/antigravity-pulse-0.8.8-backup`、`~/tmp/plugin-backup-20261126/` 与 `~/tmp/plugin-backup-20261206/`
- **Antigravity Obsidian Prism（黑曜棱镜）**：源码 `~/Projects/obsidian-prism`（v1.0.8，GPL-3.0，`git checkout v1.0.8` 处于 detached HEAD；上游 tag 已到 `v1.0.9-beta.4`，插件 config 里 `updateChannel=stable`、`autoUpdate=off`，所以只跟 stable 走），插件部署于 `~/.gemini/config/plugins/obsidian-prism`（`npm run install:plugin` 安装／`node tools/install-plugin.cjs --uninstall` 卸载／`npm run remove` 仅摘注入；项目无第三方依赖，不需要 npm install）；宿主以自带 Electron 运行时（`ELECTRON_RUN_AS_NODE`）拉起 sidecar `main.mjs`，日志同目录 `daemon.log`；注入通道为 CDP `~/.config/Antigravity/DevToolsActivePort`（宿主 2.33.0 起调试口必须显式带 `--remote-debugging-port=0`，安装器只维护 Win/mac 快捷方式；Linux 已自建家目录覆盖 `~/.local/share/applications/antigravity.desktop`，Exec 带该参数，已在 chezmoi 管理并由 dotfiles 仓库提交）；页内校验 `html[data-ag-prism]`（值即插件版本）与 `ag-prism*-css` 样式节点（1.0.8 把原来的单个 `#ag-prism-css` 397KB 拆成 7 个节点共约 84KB，所以 `~/tmp/ag-page-check.mjs` 里 `prismCssBytes` 读 0 属正常，改用 `~/tmp/ag-prism-css-check.mjs` 列节点 id/字节并顺带截图）；1.0.8 装完会弹「后台内存与对话库守护提醒」（主对话 100% 保留，零删除）；备份在 `~/tmp/plugin-backup-20261206/`；主题由插件自带四套（obsidian/warm/crystal/alabaster）接管，不读 morandi-gen 写入的 `customThemeSeeds`，本机 palette=warm、motionLevel=ultra；检测到 `antigravity-pulse` 时遥测自动避让；`sidebarStudio` 默认来自 config.example 是开启的（会把侧栏切成 Chat 空间、藏掉项目列表），本机当前为 on，恢复工程模式改 off；安装器会备份并保留用户 config.json
- **Antigravity 其余插件**：`gdrive` 走官方市场，当前 0.0.12；**坑：`agy`（CLI）的市场缓存 `~/.gemini/antigravity-cli/cache/marketplaces/` 落后于桌面端 `~/.gemini/antigravity/cache/marketplaces/`，直接 `agy plugin install gdrive@antigravity-plugins-official` 会把桌面端已装的 0.0.12 降级回 0.0.11**，恢复办法是照桌面端 marketplace.json 里的 archive url 下载、sha256 校验、解压成目录后 `agy plugin install <目录>`（install 不接受 .zip 也不接受 URL）；`lean-ctx` 是 local-install 插件，插件目录里只有 hooks.json（四个 hook 都调 `/usr/bin/lean-ctx hook observe`）与 mcp_config.json，真正能力由 AUR 包 `lean-ctx-bin` 提供，plugin.json 的 3.9.13 只是当初安装时的戳，查真实版本用 `lean-ctx --version`（2026-12-06 已升到 3.12.11，脚本 `~/tmp/lean-ctx-update.sh` 走 paru）；`star-pet` 保持停用；插件全景用 `agy plugin list`（列版本、来源、组件），启停用 `agy plugin enable|disable <name>`，升级第三方插件本质是 `git checkout <tag>` + 各自安装器再重启宿主
- **独显渲染（Antigravity / Zen）**：本机 Intel UHD（ADL GT2，renderD128）+ RTX 3050 Mobile 4G（renderD129），会话跑在 niri/Intel 上；Antigravity 默认入口已改为 XWayland + PRIME 卸载（`~/.local/share/applications/antigravity.desktop`：`env __NV_PRIME_RENDER_OFFLOAD=1 __VK_LAYER_NV_optimus=NVIDIA_only __GLX_VENDOR_LIBRARY_NAME=nvidia /usr/bin/antigravity --ozone-platform=x11 --remote-debugging-port=0`，核显备用入口 `antigravity-igpu.desktop`，两者均 chezmoi 托管）；**关键坑：原生 Wayland 下强制 NVIDIA EGL 会让 GPU 进程以 `--use-gl=disabled` 起、整窗退化成软件渲染，必须同时 `--ozone-platform=x11`**；页面自查 `WebGL UNMASKED_RENDERER` 是否为 NVIDIA；Zen 是 Flatpak（`app.zen_browser.zen 1.21.3b`），沙箱要 NVIDIA 必须装与驱动版本完全匹配的运行时（当前 `org.freedesktop.Platform.GL.nvidia-580-196-07`，Flathub 只保留 615/620 等新分支，旧版本按确切断名仍可装），override 里加 `__NV_PRIME_RENDER_OFFLOAD=1`、`__GLX_VENDOR_LIBRARY_NAME=nvidia`、`__EGL_VENDOR_LIBRARY_FILENAMES=<沙箱内 GL/nvidia-580-196-07/glvnd/egl_vendor.d/10_nvidia.json>`（原来这几个变量被显式 unset，改前备份在 `~/tmp/zen-override-app.zen_browser.zen.bak`）；沙箱内无 DISPLAY 与 X11 socket，所以 `MOZ_ENABLE_WAYLAND=0` 会让 Zen 起不来，只能保持 Wayland 原生；沙箱内 EGL 探针实测 vendor=NVIDIA 已生效；**实测两台应用切独显后帧时与核显持平（GPU 并非瓶颈，卡顿来自 language_server 长会话与整窗持续重绘）**
- **CodeBuddy IDE**：AUR 包 `codebuddy-ide-cn 4.12.0.37847260-1`，腾讯云代码助手独立桌面客户端，命令 `codebuddy-ide-cn`
- **WorkBuddy**：Electron 44 架构，`~/.workbuddy/app/gpu-crash-info.json` 软链接至 `/dev/null` 切断 GPU 降级死锁；`electron44-flags.conf` 配置 Ozone Wayland 原生 GPU 合成
- **OnlyOffice**：cachyos 官方源 `onlyoffice-bin`
- **Discord**：官方仓库包 `discord 1:1.0.173-1`（2026-12-10 装）；Arch 包只带 bootstrap，首次启动才从 Discord 官方服务器下载完整客户端到 `~/.config/discord/app-1.0.173/`（约 120M，窗口标题先 `Discord Setup` 下载进度、完成后才变 `Discord` 登录页）；Electron 44 默认起原生 Wayland（`--ozone-platform=wayland`，niri 下 `app_id=discord`）；可选依赖 libpulse / libappindicator-gtk3 / xdg-utils 均已装；未做莫兰迪注入（Electron 无配置级配色入口，要改只能走 BetterDiscord 类注入）；装包前刷新了 pacman 库，系统自 11-28 起积压 291 个待更新包仍未 `-Syu`
- **Hyprland**：`hyprland 0.56.2-1` + `hyprexpo`（Super+Z 概览，Alt+Tab 窗口切换）；莫兰迪配色经 `write_hyprland` 注入
- **mark-shot**：AUR `mark-shot 0.1.49-1`（`/usr/bin/mark-shot`），快捷键 `Mod+Print`；系统 FFmpeg soname 升级时需重新源码构建

## 已弃用/已删除

- **Sunshine 串流服务**：`app-dev.lizardbyte.app.Sunshine.service` 已停止并禁用，释放端口与 GPU 编解码资源，全面由原生网易 UU 远程取代
- **PiDeck**：已完全卸载
- **COSMIC Desktop**：试用后已完全卸载清理
- **Denial**：Flutter + Rust Wayland 合成器，因 Impeller 渲染微卡顿与 CJK 候选生态不完善已清理
- **lpigui**：已弃用，由 pi-web 取代
- **Krita-MorandiTimeline**：已删除，备份于 `~/tmp/Krita-MorandiTimeline-backup-20260803.tar.gz`
- **Alacritty**：已全面弃用并由 Ghostty 替代
- **kde-material-you-colors**：用户单元已停止并禁用，unit 文件与遗留配置目录一并删除（备份 `~/tmp/disabled-units/`），KDE 配色统一由 `morandi-gen.py` 提供；日后若重装该 AUR 包需先确认不会与 morandi-gen 争抢同一批配色写入
- **Bettbox / Clash Verge / Shelly（2026-11-18 卸载）**：`bettbox-bin`、`clash-verge-rev-bin`、`shelly` 三个包全部卸除，代理客户端只保留 `flclash-bin`；`shelly` 卸载后其 `shelly-notifications.service` 会因二进制消失而空转，已一并 stop/disable/删除
- **旧版 SPlayer 3.1.1（2026-11-18 删除）**：`~/Applications/splayer_ba7680d8...`（158 M AIO 二进制 + appimagekit 启动器）已删，播放器统一用 `splayer-next-bin`
- **Xiaomi MiMo Desktop + CLI（2026-11-18 卸载）**：桌面版 `mimo-desktop` 包、`/opt/Xiaomi MiMo`、`~/.config/Xiaomi MiMo` 全清；CLI 版 `~/.mimocode`（`@mimo-ai/plugin`）与 `mimocode` 的 config/share/state/cache 目录、空目录 `~/XiaomiMiMoProjects` 一并删除
- **NyanoMuse / nanoMuse（2026-11-18 完全清除）**：`~/.local/opt/nyanomuse*` 3.4 G、`~/.config/nyanomuse-desktop` + `nanomuse-desktop`、autostart、`nyanomuse-cloud.service`、`~/.local/bin` 下四个相关链接、`environment.d/nyanomuse.conf`、`~/.nyanomuse` 数据目录（goals/memory/reminders/triggers 四个 sqlite，已备份 `~/tmp/nyanomuse-data-backup-20261118_122439.tar.gz`）、`~/nanoMuse`、空目录 `~/NyanoMuse` **以及源码仓库 `~/Projects/NyanoMuse`**（8.8 G，删除前已将 27 个未推送提交 push 到 GitHub 并核验）；恢复源码用 `git clone https://github.com/LanRhyme/NyanoMuse.git`，`~/Projects/dsh-go-plugin` 里的 `dsh-go-nyanomuse-memory` 属另一个项目未受影响
- **LiteLoaderQQNT + 琉璃主题（2026-11-28 卸载）**：已移除 `~/.local/share/LiteLoaderQQNT`（含 `plugins/liuli-dsh-theme`）、`~/.local/share/qqnt-patch`、`~/tmp/qqnt-liuli` 及 chezmoi 托管的 `~/.local/bin/linuxqq`、`~/.local/bin/qqnt-liteli-setup`、`~/.local/share/applications/qq.desktop`，恢复 `/usr/bin/linuxqq` 与 `/usr/share/applications/qq.desktop` 原版启动

## 踩坑速查

- **UU 远程黑屏先查服务启动时序**：对比服务进程环境（`tr '\0' '\n' < /proc/<pid>/environ`）与 `systemctl --user show-environment`，缺 `WAYLAND_DISPLAY` 即服务早于 niri 启动；AUR 包升级会覆盖 /usr/lib 下的定制 unit 让老问题回归，用户级覆盖单元（`~/.config/systemd/user/` 同名文件）不受包升级影响；抓屏链路验证用 `uuremote-server desktop-video-probe`（注意探针继承当前 shell 环境，模拟服务环境要 `env -u WAYLAND_DISPLAY`），总览用 `doctor`
- **AUR 报「未能构建的软件包」先分三类**：`install: 调用 stat 失败` 是上游目录漂移（改路径即可）；`一个或多个文件没有通过有效性检查` 先别怀疑投毒，用 `bsdtar -xOf <pkg>.deb ./control.tar.* | tar -xO ./control` 看真实版本，腾讯/网易这类版本无关下载地址会静默换包，AUR 滞后就会校验失败；`rust-lld: undefined symbol` 见下一条 LTO
- **CachyOS 上编 Rust 包（经 cc crate 编 C 源码）报 rust-lld 找不到符号**：`/etc/makepkg.conf` 的 `OPTIONS=(lto)` 会让 `/usr/share/makepkg/buildenv/lto.sh` 往 CFLAGS 加 `-flto=auto`，`libspa-sys` 之类产出只含 `.gnu.lto_*` 段的 GCC slim-LTO 对象，而 rustc 1.90+ 默认用 rust-lld、它不加载 GCC LTO 插件，静态库里的符号在链接期全部丢失；判据 `readelf -SW <obj> | grep -c gnu.lto` 非 0 即中招；处理是 PKGBUILD 加 `options+=(!lto)`，或让构建脚本末尾追加 `-fno-lto`（GCC 后者覆盖前者），上游已修就优先前移 `_commit`
- **本地修好 AUR 包之后别指望 paru 自动跟上**：pacman 只按版本号比较，本地手搓的包版本高于 AUR 就不会降级；版本号相同（只修 PKGBUILD 的 pkgrel 未变）则永远不会重建，要 `paru -S --rebuild <pkg>`；paru 缓存目录 `~/.cache/paru/clone/<pkg>/` 是 git 仓库，手改的 PKGBUILD 下次 `git pull` 会被覆盖，补丁务必另存
- **Tailscale 卡死不可自愈**：开机后就掉线先 `nc -z 127.0.0.1 7890` 查代理在不在（FlClash 自启已配，但代理本身没连上时 tailscaled 完全出不去，日志为 `proxyconnect ... connection refused`）；确认代理正常后判据是本机在 `tailscale status` 里显示 offline 且 `journalctl -u tailscaled` 里 `controlhttp: failed dialing` 持续出现（≥6 次/3 分钟），处理一律 `tailscale down && tailscale up`（operator 权限即可，不需要 root）；不要因此删 `proxy.conf`，直连 TLS 是被切断的；根因是 Tailscale 受限 DNS 解析器拒绝 IP 字面量代理地址
- **布尔判定的 jq 陷阱**：`jq '.X // true'` 在 `.X` 为 `false` 时会返回 `true`（`//` 把 false 当空值），判布尔一律直接取 `.X` 再与字符串 `"false"` 比较
- **Steam 游戏掉帧三件套**：先 `nvidia-smi --query-compute-apps` 看游戏进程有没有图形上下文，再 `grep -c -i nvidia /proc/<pid>/maps` 判断到底跑在哪块 GPU（原生 Linux 移植版窗口类不是 `steam_app_*`，是 exe 名本身），`journalctl --user | grep xwayland-satellite` 能直接打出窗口类；最后核对 niri 全局规则有没有把游戏窗口圈进 blur（规则先匹配先生效，必须 `exclude`），Proton/DXVK 会把 DISCRETE_GPU 排到最前，切 Proton 往往同时解决独显与中文
- **Unity 游戏 Linux 帧数低先试 `-force-vulkan`**：Unity 6 在 Linux 默认落 OpenGL Core，丢 `kGfxThreadingModeClientWorkerNativeJobs`，连 2D 游戏都能卡成幻灯片；判据 `Player.log` 里 `Renderer: Mesa ...` + `GLES: 0` 即走 GL，加启动选项后日志应出现 `[Vulkan init]` 且 `Renderer` 变为 Vulkan 设备；改前先 `strings UnityPlayer.so | grep force-vulkan` 确认该 build 支持
- **判断到底是不是 GPU 瓶颈（不装 intel-gpu-tools）**：`/sys/class/drm/card1-eDP-1/device/gt_act_freq_mhz` 是核显实际频率，满帧渲染必然离开 300MHz 最低档；**全程钉在 300MHz 就说明 GPU 闲着**，别再往画质 / 模糊 / 合成器方向查，转去看游戏单线程占用与 present 等待；出帧率可用进程每秒 `voluntary_ctxt_switches` 增量粗估（每帧阻塞等 present 一次）
- **`pgrep -f` 抓 Steam 游戏进程要锚定路径**：`pgrep -f "steamapps/common/<游戏>/<游戏>"` 会先命中 Steam 的 `reaper` 壳进程（cmdline 里带整条路径、CPU 恒为 0），测出来全是 0 就是踩了它；改用 `pgrep -f "^/home/lanrhyme/.local/share/Steam/steamapps/common/<游戏>/<游戏>"` 锚定行首
- **第三方汉化补丁跑法**：用 `bwrap --unshare-net` 加独立 `WINEPREFIX` 关笼子，只 bind 游戏目录其余全只读，汉化器多数会自动完成；Steam「验证游戏文件完整性」是通用回滚手段，自动更新也会把汉化冲掉；手工把 exe 挂进游戏目录会在卸载后留下 0 字节同名文件
- **Wayland 合成器掉帧与鼠标卡顿排查**：先 `niri msg outputs` 确认刷新率与 VRR，再 `nvidia-smi` 看有没有不该出现的图形上下文；判据用「鼠标静止 vs `ydotool mousemove` 高频注入移动」两种状态下 niri 的 CPU 与 `/proc/<niri>/fdinfo/*` 里 `drm-engine-render` 的增量，移动时翻倍即帧预算已满；常见放大器是全屏透明 layer 面按固定间隔整屏重绘、全窗口 `blur true` 与 `opacity` < 1
- **网络（FlClash fake-ip 间歇性 TLS 失败）**：curl/git/gh 可用 `--resolve` 直连真实 IP（github.com=20.205.243.166, api.github.com=20.205.243.168, uploads.github.com=20.205.243.161）+ `http.version=HTTP/1.1`；AUR 遇网络超时改下载 snapshot tarball 手动 makepkg；TUN 静默掉线时在 FlClash 界面开关一次网卡重启
- **长流 TLS `bad record MAC` 排查顺序**：先分辨是 `local error: tls: bad record MAC`（记录完整性失败，属数据被弄坏）还是 `i/o timeout` / `EOF`（属断链）；第一步必须先确定进程**实际**走哪条路，别靠 .desktop 的 Exec 猜，直接 `pgrep -f <进程名>` 后读 `/proc/<pid>/environ` 看 http_proxy，再用 `ss -tnp | grep pid=<pid>` 看是连 `127.0.0.1:7890` 还是走 TUN 接口；第二步查当前节点的传输特征，**`flow: xtls-rprx-vision` + REALITY 是长流下的头号嫌疑**（TLS-in-TLS 拼接易失步，短请求与连续大流量都正常，只有「静默数分钟 + 突发大帧」会炸），换 hysteria2 或 vless+ws 节点即可验证；Antigravity 日志在 `~/.config/Antigravity/logs/language_server.log`，其 `language_server` 实测走 7890 不走 TUN，不要再按 TUN 方向排查；**不要把 FlClash 的 `tun.stack` 改成 `system`**，本机实测会把 TUN 整个弄死（连国内站点都超时），只能保持 `gvisor`，且 FlClash GUI 配置模型不含 `mtu` 字段，TUN MTU 无法设置
- **提权**：pkexec 在 niri 下因 polkit 弹窗缺失卡死（polkit-kde-agent 未装），需由用户在交互终端直接执行 sudo；`pkexec pacman -U` 必须使用绝对路径
- **Git**：`git tag -f` 重打注释 tag 必须带 `-m` 或 `-F` 防 vi 卡死；覆盖发布采用删远程 tag 重新 push 并重建 GitHub Release
- **adb 与多层 shell**：`su -c` 内嵌复杂变量与转义时写成本地脚本 push 后执行；抓取日志前必须 `logcat -c` 清除缓冲区防历史日志干扰
- **Hindsight 残留处理**：`uvx daemon start` 异常退出会遗留孤儿进程锁定 `.cache/uv/.lock`，kill 后需手动删 lock 文件
- **systemd 用户单元失控重启与沙箱内驱动**：默认 `StartLimitIntervalSec=10s` / `StartLimitBurst=5`，`RestartSec=3` 永远凑不满 5 次/10 秒，限流不会触发，坏单元会通宵重启，必须手动 `disable` 收口；DSH 的 bwrap 沙箱里 `systemctl --user` 连 `/run/user/1000/systemd/private` 会在 AUTHENTICATING 阶段报 ENODATA，改用 `busctl --user call`，`StopUnit` 签名 `ss`、`DisableUnitFiles` 签名 `asb`、`ResetFailedUnit` 签名 `s`；需要真正联动用户单元时申请 danger-full-access 跑 `systemctl --user`
- **Android 17 (SDK 37) 与 KernelSU-Next / Zygisk Next / Vector 保留 Root 更新要点**：
  - 1. **Root 镜像注入**：OTA 后若 LKM 签名不匹配或被 Seccomp 拦截，需从官方底包提取 `boot_a.img`，利用 `android12-5.10` KMI 与当前内核版本号注入 KernelSU-Next LKM 驱动与专属签名后 Fastboot 直刷
  - 2. **Zygisk Next 黑名单排查**：若应用无法加载模块，核对 `/data/adb/ksu/bin/znctl status` 中的 `enforce_denylist`，必须执行 `znctl enforce-denylist disabled`（置 0）防跳过注入
  - 3. **Vector 守护进程**：若 `cli status` 报 Socket Failure，检查 `service.sh` 中是否残留 toybox 不支持的 `unshare --propagation slave`，统一修正为 `unshare -m`
  - 4. **Xposed 模块兼容性**：旧模块若写死 `SDK_INT <= 36` 会抛 NPE（如 Thanox），需停用或改 smali 限制在 36 并做判空保护；相机等 OEM 应用小版本更新可能变更混淆字段名，需同步反编译更新 Hook 点
