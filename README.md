# Harmony-鲲鹏服务器（ARM64 鸿蒙 7 云服务器救活与直进桌面脚本集）

> **说明**：由于 GitHub 仓库路径仅支持 ASCII 字符，仓库 URL 为 `Harmony-Kunpeng-Server`，对应项目名 **Harmony-鲲鹏服务器**。本仓库仅包含**修复脚本、补丁工具与排障文档，不包含任何华为固件镜像或闭源二进制文件**。

本项目记录并封装了在 **ARM64（鲲鹏 / aarch64，4K 页，Ubuntu 24.04）云服务器** 上基于 Padmony（`msh` + `padmony-host` + Mesa Lavapipe）运行 **HarmonyOS 7（MateBook Pro `HAD 7.0.0.105 SP10`）** 时，解决以下 5 个核心卡点的全套可复用脚本与底层排障思路：

1. **黑屏无画面 / 原生 DDGR 渲染崩溃**（`vulkan.lvp.so` 空指针段错误导致 `render_service` 连续崩溃 4 次触发 `ExecReboot panic` 清场）；
2. **有画面但鼠标/触控/键盘完全点不动**（容器缺少 `/sys/dev/char/13:64~67` 与 sysfs `uevent` 节点，导致 `libinput` 丢弃 `event0~3`）；
3. **开机向导卡在联网页、无跳过按钮**（缺少虚拟 Wi-Fi 配置 `/dev/msh/wifi` 且虚拟网卡 `eth0` 默认未拉起）；
4. **底部按钮被裁切出界点不到**（`display_manager_config.xml` 写死真机 `304 DPI`，在 `1280×720` 下逻辑高度仅 `378 vp`）；
5. **开机激活页卡死**（云容器缺少华为真机 TEE 芯片证书，触发 `Dcm attestIds to hdi failed`，需改写 `settingsdata.db` 跳过 OOBE 直进桌面）。

---

## 一、环境要求

- **CPU 架构**：`aarch64` / ARM64（如华为鲲鹏云服务器、RK3588、树莓派 5 等）
- **内核页大小**：`4096` 字节（`getconf PAGESIZE` 应输出 `4096`）
- **推荐配置**：`4~8` 核 CPU / `8 GB+` 内存 / `40 GB+` 磁盘
- **前提条件**：已按 Padmony 标准流程在 `/opt/padmony/container` 初始化好容器根文件系统（本仓库不含固件镜像与 `padmony` 闭源/第三方包）
- **防火墙**：放行入站 TCP `6080`（内置 Web 远程桌面）

---

## 二、目录结构

```text
.
├── README.md
└── scripts/
    ├── apply_all_fixes.sh        # 一键串联执行全部修复（输入 + Vulkan 补丁 + 虚拟 Wi-Fi + 3:2 DPI + 跳过 OOBE）
    ├── fix_input_sysfs.sh        # 补齐 /sys/dev/char/13:64~67 及 input0~3 sysfs 节点
    ├── patch_vulkan_lvp.py       # 给 vulkan.lvp.so 打空指针保护补丁（支持 --verify / --restore）
    ├── setup_virtual_network.sh  # 创建 /dev/msh/wifi（Padmony-WiFi 开放热点），可选拉起容器内 eth0
    ├── set_display_profile.sh    # 调整 display_manager_config.xml 的 DPI 以匹配 3:2 比例
    ├── skip_oobe.py              # 修改 settingsdata.db（含从库）跳过 OOBE 激活直进桌面
    ├── start_harmonyos7.sh       # 后台安全启动鸿蒙 7（默认 1920x1280 @ 192 DPI, 30Hz, :6080）
    ├── stop_harmonyos7.sh        # 干净停止鸿蒙 7 容器（避免误杀当前终端）
    └── check_health.sh           # 启动后一键体检（显示通道、崩溃日志、FD/内存、输入句柄、网卡）
```

---

## 三、快速使用

### 1. 一键应用全部修复（需在容器停止时执行）

```bash
git clone https://github.com/Dabing-0x19d/Harmony-Kunpeng-Server.git
cd Harmony-Kunpeng-Server
chmod +x scripts/*.sh scripts/*.py

# 停止正在运行的旧容器（如有）
sudo ./scripts/stop_harmonyos7.sh

# 一键应用全部 5 项修复（默认容器路径 /opt/padmony/container）
sudo ./scripts/apply_all_fixes.sh /opt/padmony/container
```

### 2. 启动鸿蒙 7 并验证健康状态

```bash
# 后台启动（默认 1920x1280 @ 192 DPI，MateBook Pro 3:2 等效视野）
sudo ./scripts/start_harmonyos7.sh /opt/padmony/container

# 等待 30~60 秒完成首次引导后执行体检
sudo ./scripts/check_health.sh /opt/padmony/container
```

浏览器访问：

```text
http://<你的服务器公网IP>:6080/
```

如果重启后 `com.huawei.hmos.hwstartupguide` 仍有进程遮挡桌面，直接清理一次即可（`device_provisioned=1` 生效后不会再自启）：

```bash
sudo ./scripts/skip_oobe.py --kill-running
```

如需在运行态额外拉起容器内虚拟有线网卡 `eth0`：

```bash
sudo ./scripts/setup_virtual_network.sh --eth0 <宿主机内网IP>
```

---

## 四、5 大核心问题底层原理剖析

### 1. 黑屏根因：`vulkan.lvp.so` 空指针段错误 → `ExecReboot panic` 清场
- **现象**：外层 `padmony-run.sh`、`msh -d`、`padmony-host`（`:6080`）和 `/bin/init` 仍在运行，但浏览器打开是纯黑屏。
- **根因**：
  1. 华为原生 2D 渲染引擎 `libddgr.z.so` 在 `RSSubThread0` 调用 `vulkan.lvp.so`（Lavapipe）更新 `VK_DESCRIPTOR_TYPE_STORAGE_IMAGE`（3）或 `VK_DESCRIPTOR_TYPE_INPUT_ATTACHMENT`（10）描述符时，传入了底层 `iv.resource == NULL` 且 `image_handle == NULL` 的 `VkImageView`；
  2. Lavapipe 在 `0x6f130c`（`lp_jit_image_from_pipe`：`ldr x8, [x19, #440]`）和 `0x402ea8`（`ldr x8, [x8]`）相继触发 `SIGSEGV`；
  3. `render_service` 每次存活约 9 秒即崩溃，连带 `foundation` 被 `SIGKILL`；第 4 次触发 `ServiceReap error critical service crashed foundation 4` → `ExecReboot panic` → `StopAllServices`，`init` 杀光容器内全部鸿蒙服务，但在容器里无法真正重启内核，留下空壳 `init`。
- **为何不切 Skia（`persist.rosen.disableddgr.enabled=1`）**：
  - 切到 Skia 虽可绕开 DDGR 崩溃，但实测会引发 `render_service` 每秒泄漏约 60 个 `/memfd:allocation` 与 `/memfd:padmony-buf` 句柄（7 分钟涨到 `24,167 / 32,768`），很快撞破 `RLIMIT_NOFILE` 上限。
- **彻底解法（`scripts/patch_vulkan_lvp.py`）**：
  - 将 `vulkan.lvp.so` 的 `PT_NOTE` 表项调整为按 `p_vaddr` 递增排序的可执行页（`vaddr=0x850000`, `file=0x810000`, `R E`）；
  - 拦截 `0x402e74`：当 `iview == NULL` 或 `iview->planes[0].iv.resource == NULL` 或 `image_handle == NULL` 时，直接跳转 Lavapipe 自带的空描述符清零逻辑 `0x402ebc`（`memset(0)` + 填入 `null_image_handle`）；
  - 拦截 `0x6f130c`：对 `lp_jit_image_from_pipe` 的所有其他调用点做空指针兜底；
  - 保持原生 DDGR（`persist.rosen.disableddgr.enabled=0`），零崩溃且无句柄泄漏。

### 2. 点不动根因：缺失 `/sys/dev/char/13:64~67` 导致 `libinput` 丢弃输入设备
- `padmony-host` 在 `/dev/input/event0~3` 模拟了触控、按键、键盘、鼠标（`msh` 虚拟为字符设备 `13, 64~67`）；
- 但 `multimodalinput` 内的 `libinput-third-mmi.z.so` 在 `libinput_path_add_device` 中调用 `udev_device_new_from_devnum('c', makedev(13, 64..67))`，会读取 `/sys/dev/char/13:64~67` 及对应 `uevent`、`subsystem` 与 `ID_INPUT_*` 属性；
- 缺少该目录时，`hilog` 报 `LOG_LEVEL_E: Invalid path /dev/input/event0~3`，`multimodalinput` 一个输入句柄都没打开。
- `scripts/fix_input_sysfs.sh` 补齐标准 Linux sysfs 输入树后，4 个设备全部被 `libinput` 正确识别并打开。

### 3. 虚拟网络：`/dev/msh/wifi`
- `libwifi_hal_hw.z.so` 与 `libwpa.z.so` 会读取 `/dev/msh/wifi` 中的 `ssid/bssid/freq/rssi/speed/security` 键值对；
- 创建 `security=0` 的开放热点 `Padmony-WiFi` 后，`wlan0` 自动获取宿主机网段 IP 并通过宿主机网络联通外网。

### 4. 分辨率与 DPI 比例适配
- MateBook Pro 真机为 `3120×2080 @ 304 DPI`（逻辑尺寸 `1642×1095 vp`，`3:2` 比例），其 `sys_prod/etc/window/resources/display_manager_config.xml` 固定 `<dpi>304</dpi>`；
- 若以 `1280×720` 运行，逻辑高度仅 `378 vp`，导致开机向导及弹窗底部按钮全部被挤出屏幕；
- 将 `<dpi>` 调整为 `192` 并以 **`1920×1280 @ 192 DPI`** 运行，逻辑尺寸 `1600×1067 vp` 与真机几乎一致，同时渲染像素仅为真机的 `38%`。

### 5. 跳过真机 TEE 证书激活（OOBE）
- 云容器没有华为真机安全芯片，设备激活阶段会报 `Dcm attestIds to hdi failed`；
- 停容器后更新 `settingsdata.db` 与 `settingsdata_slave.db` 中的 `device_provisioned`、`user_setup_complete`、`oobe_active_lock_finish`、`basic_statement_agreed` 为 `1`，即可跳过向导直进 `com.ohos.sceneboard` 桌面。

---

## 五、实测性能与资源基准（8 核 ARM64 鲲鹏 / 14 GiB 内存）

| 指标 | 修复后原生 DDGR（稳态） | 开机 / `1920×1280` 动画峰值 | 临时 Skia 模式（已淘汰） |
|---|---|---|---|
| **整机净增物理内存** | 约 **`2.0 ~ 2.4 GiB`**（总 `used` `2.6 GiB`） | 约 `2.6 ~ 3.0 GiB` | 真实 `3.0 GiB` / 虚报 `12.27 GiB` |
| **`render_service` `VmRSS`** | **`354 ~ 357 MB`** | `~400 MB` | 持续上涨至 `12.27 GiB` |
| **`render_service` 打开句柄数** | **`162 ~ 168`**（长期稳定不涨） | `~170` | 每秒涨 ~60，7 分钟飙至 `24,167` |
| **`render_service` CPU** | 静置 **`~51%`**（约 0.5 核） | 高峰 `260% ~ 512%`（2.6~5.1 核） | `273% ~ 317%` |
| **新增崩溃数（`faultlogger`）** | **`0`** | **`0`** | `0`（但撞 FD 上限会崩） |

---

## 六、后续路线规划（Roadmap）：不装 Ubuntu/Debian，Linux 内核开机直进鸿蒙 7 桌面

在当前 ARM64 云服务器验证通过的基础上，下一阶段目标是将整套方案演进为**不依赖 Ubuntu/Debian 等完整 Linux 发行版的独立单系统刷机形态**（**做法 A：极简 Linux 内核引导 + `msh` + 本地 DRM 直显**），使开机体验与资源占用几乎等同于原生刷机，同时保持跨板卡通用性（无需为每块板子从零移植鸿蒙专有内核）。

### 目标启动链路

```text
UEFI / U-Boot
  └─▶ 设备原有 4K 页 ARM64 Linux 内核（复用现成网卡 / 存储 / USB / 显示驱动）
        └─▶ 极简 initramfs（几 MB，无 systemd / 无 Ubuntu / 无多余后台）
              ├─ 挂载根分区、初始化网络与基础 /dev /sys
              ├─ 启动 msh -d（极薄用户态系统调用与 Binder/安全接口适配层）
              ├─ 启动本地显示与输入桥接（DRM/KMS 直刷 /dev/dri/card0 + 透传本机 /dev/input/event*）
              └─ 拉起鸿蒙 /system/bin/init ──▶ 开机直进 HarmonyOS 7 桌面
```

### 分阶段实施计划

- [ ] **Phase 1：极简引导镜像（Minimal Rootfs / initramfs）**
  - 用 BusyBox + 静态编译工具替代完整 Ubuntu/Debian 底座，仅保留挂载分区、加载内核模块、DHCP/Wi-Fi 联网、拉起 `unshare` 与 `msh` 所需的最小依赖（底座额外内存压至 `< 50 MB`）。
  - 制作可直接写入 SD 卡 / eMMC / SSD 的通用 ARM64 启动分区 + 鸿蒙容器分区布局。
- [ ] **Phase 2：本地 DRM/KMS 直显 + 物理键鼠/触屏直通**
  - 在保留 `:6080` 网页远程调试能力的同时，扩展或替换 `padmony-host` 的显示输出后端，将 `mshdisp` 帧缓冲直接送往本机 `/dev/dri/card0`（DRM/KMS PageFlip），去掉网络编码与浏览器开销。
  - 将宿主机真实 USB 键鼠、笔记本触控板与触摸屏事件直接桥接到 `/dev/input/event0~3`，实现原生低延迟交互。
- [ ] **Phase 3：物理 GPU Vulkan 硬件加速透传**
  - 利用 `vulkan.msh.so` 预留的驱动切换机制（`PADMONY_VK_DRIVER`），针对主流 ARM64 平台对接开源或厂商 Vulkan 驱动（如 RK3588 Mali 的 PanVK/闭源驱动、高通 Adreno 的 Turnip、树莓派 5 的 V3DV），替代 Lavapipe CPU 软渲染，大幅降低 CPU 占用并提升高分屏动画流畅度。
- [ ] **Phase 4：自动化打包脚本与多设备适配**
  - 提供面向典型 ARM64 真机（RK3588 开发板/迷你主机、树莓派 5 8GB、刷入主线 Linux 的 ARM 平板/手机）的一键镜像组装与开机自检脚本。

---

## 免责声明

- 本仓库仅提供用于学习研究与兼容排障的开源脚本和文档，**不包含**任何受版权保护的固件镜像、系统文件或专有二进制；
- 底层容器运行时与鸿蒙固件分别受各自原项目与厂商许可协议约束。
