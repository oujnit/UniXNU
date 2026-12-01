# 小米平板 6S Pro 国行澎湃 OS 3 刷入 macOS 27.3 完整安装指南

本文档完整记录在国行小米平板 6S Pro 12.4，代号 `sheng`，型号 `24018RPACC`，12 GB 内存与 512 GB 存储版本，原厂国行澎湃 OS `3.0.303.0.WNXCNXM.C07` 环境下，通过 UniXNU 成功构建、刷入、点亮并深度调优 **macOS 27.3 Beta 26C5035r** 的全流程、核心适配补丁与排障方案。

经过多轮实机验证与调优，当前定版方案已达成以下状态：

- **全量内存解锁**：实机可用内存由默认 6.41 GiB 解锁至 **10.96 GiB**，即 `hw.memsize = 11,765,858,304` 字节，已通过 4 GiB 逐页读写校验零错误。
- **离线自由开关机**：不修改出厂分区表，不改动 `vendor_boot_b`、`vbmeta_b` 与 `init_boot_b`，不回锁 Bootloader。首次初始化后将日常镜像固化刷入 192 MiB 容量的 `boot_b` 分区，从此脱离电脑自由关机、重启直进 macOS 桌面，约 63 秒上线，随时可刷回原厂 `boot.img` 恢复澎湃 OS。
- **苹果妙控板完整支持**：内置 `AppleTopCaseDriverV2`、`AppleUSBTopCaseDriver` 与 `AppleActuatorDriver`，完整恢复多指手势、轻点点按以及实体物理按压震动反馈。
- **日常流畅度与续航调优**：启用 `vsync=60 vsync-fixed=1` 稳帧模式、`audio=4` 移除开机 150 秒模拟锁屏测试线程、`log=0` 关闭每 2 秒同步闪存的后台日志、`platform-sleep=1` 启用实体电源键息屏休眠与唤醒，并清除死循环占用单核的 `com.apple.msrpc.netlogon`，空闲时 `WindowServer` 低于 1%，`kernel_task` 约 7%。

---

## 一、环境与前期准备

### 1. 硬件与固件要求

- **目标设备**：小米平板 6S Pro 12.4 国行版，代号 `sheng`，12 GB + 512 GB，已解锁 Bootloader，原厂系统为国行澎湃 OS `3.0.303.0.WNXCNXM.C07`。
- **宿主机**：Apple Silicon Mac，本次实测环境为 macOS 27.2.1 与 Xcode 27.2。
- **存储空间**：完整解压 IPSW 并构建根镜像约需 60 GB 以上空间。若 Mac 本机空间紧张，建议准备一块外接移动硬盘，将构建产物中的 `userdata` 与 `out/ipsw` 目录迁至外接硬盘后建立软链接。
- **数据线**：使用稳定的 USB-C 数据线直连 Mac 与平板，避免经过供电不稳的扩展坞。

### 2. 宿主机依赖工具

通过 Homebrew 安装必要工具：

```bash
brew install android-platform-tools python@3 llvm mtools dtc nasm git
```

确认 `fastboot` 与 `adb` 可用，且平板在 Fastboot 模式下可被识别：

```bash
fastboot devices
```

### 3. 下载官方 macOS 27.3 固件包

自行从 Apple 官方渠道获取对应版本的 `UniversalMac_27.3_26C5035r_Restore.ipsw` 并存放于本地，例如 `~/Downloads/UniversalMac_27.3_26C5035r_Restore.ipsw`。

> 开源合规提示：本项目及本文档不提供、不分发任何 Apple 或硬件厂商的私有二进制与预编译镜像，请始终自行准备官方固件并本地构建。

---

## 二、克隆源码与配置构建环境

创建统一工作目录并克隆 UniXNU 所需的三个核心仓库：

```bash
mkdir -p ~/Project/UniXNU-work
cd ~/Project/UniXNU-work

git clone --recurse-submodules https://github.com/oujnit/UniXNU.git
git clone --recurse-submodules https://github.com/UniXNU/UniXNU-sheng.git
git clone --recurse-submodules https://github.com/UniXNU/uefi-sheng.git
```

在 `UniXNU` 根目录创建本地配置文件 `unixnu.local.toml`，按本机实际路径填写：

```toml
[build]
device = "../UniXNU-sheng"
uefi = "../uefi-sheng"
clang_bin = ".cache/edk2-llvm22"
ipsw = "/Users/你的用户名/Downloads/UniversalMac_27.3_26C5035r_Restore.ipsw"
data_ramdisk = "/Users/你的用户名/Project/UniXNU-work/UniXNU/out/sheng/macos-27.3-26C5035r/sheng_macos/runtime/data.dbr"
unique_chip_id = "5a3c9e17"
target = "DEBUG"
```

### 可选：本机磁盘空间不足时的外接硬盘迁移方案

如果构建过程中 Mac 可用空间紧张，可将体积最大的两块目录迁移至外接硬盘并建回软链接，保证原路径无缝可用：

```bash
mkdir -p "/Volumes/你的外接硬盘名/UniXNU-backup"

# 迁移解压后的 IPSW 缓存，约 16 GB
mv ~/Project/UniXNU-work/UniXNU/out/ipsw "/Volumes/你的外接硬盘名/UniXNU-backup/ipsw"
ln -s "/Volumes/你的外接硬盘名/UniXNU-backup/ipsw" ~/Project/UniXNU-work/UniXNU/out/ipsw

# 迁移生成的 userdata 根镜像目录，约 16 GB
mv ~/Project/UniXNU-work/UniXNU/out/sheng/macos-27.3-26C5035r/userdata "/Volumes/你的外接硬盘名/UniXNU-backup/userdata"
ln -s "/Volumes/你的外接硬盘名/UniXNU-backup/userdata" ~/Project/UniXNU-work/UniXNU/out/sheng/macos-27.3-26C5035r/userdata
```

---

## 三、应用国行核心适配补丁

在执行构建前，先应用针对国行澎湃 OS `3.0.303.0`、12 GB 全内存解锁与苹果妙控板驱动的三份补丁。

### 1. 应用 `uefi-sheng` 国行与 10.96 GiB 内存补丁

```bash
cd ~/Project/UniXNU-work/uefi-sheng
git apply ../UniXNU/patches/sheng-cn-hyperos3/uefi-sheng-cn-hyperos3.patch
```

该补丁涵盖四项底层适配：

- **嵌入式 `UNXNFAT1` 负载引导**：修改 `BootShim/BootShim.S`，支持 `-DEMBED_SIZE=...` 宏；若 `EMBED_SIZE > 0`，将魔数 `0x444D4152324E5855` 即小端序字符串 `UXN2RAMD`、负载原址 `x1 + FD_SIZE` 与长度 `EMBED_SIZE` 写入保留地址 `0xA75FF000`，刷回主存后仅拷贝 `SILICIUM_UEFI.fd` 至 `FD_BASE`，绝不覆盖内嵌负载。
- **国行 12 GB 高段拆分内存合并与全量解锁**：实机探测表明国行 12 GB ABL 将高段 9 GiB 连续内存拆成了相邻两段 `0x8C0000000..0x980000000` 与 `0x980000000..0xB00000000`，导致原版 `MemoryMapLib.c` 单条跨度校验失败并回退 6.41 GiB 静态表。补丁新增 `ShengSortMerge` 排序归并，将高段上限提升至 `0xB00000000`，同时在动态与静态路径双重保护 `ADSP DMA`、`MPSS DSM` 以及国行始于 `0x8B9D00000` 的硬件保护空洞，完整解锁 **10.96 GiB** 可用物理内存。
- **嵌入式负载与 FDT 保护**：新增 `ShengEmbeddedPayload` 与 `ShengProtectStaticInputs`，防止 UEFI 内存分配器覆写内嵌 `UNXNFAT1` 负载、FDT 与 initrd。
- **清零 PMIC 重启原因标志**：修改 `PlatformSec.c` 与 `PlatformSecLib.inf`，在 `SHENG_BOOT_GUARD=0` 的正常开机路径中主动通过 SPMI 清零 PMIC `SDAM 0x48` 寄存器，避免旧的 `bootloader` 标志残留导致重启被劫持回 Fastboot。

### 2. 应用 `DarwinBoot` 10 GiB 主窗口补丁

```bash
cd ~/Project/UniXNU-work/UniXNU/drivers/DarwinBoot
git apply ../../patches/sheng-cn-hyperos3/darwinboot-10g-window.patch
```

将 `DarwinBootPkg/Driver/WindowSize.h` 中的主窗口解析上限由 `0x200000000ULL` 提升至 `0x280000000ULL` 即 10 GiB。本仓库的 `scripts/unixnu/devicetree.py` 与 `patches/xnu-12377/native-4k-bootstrap-capacity.patch` 已同步将主窗口设为 10 GiB 并将 4 KiB 原生页表 `BOOTSTRAP_TABLE_SIZE` 由 16 页扩至 32 页，实测 10 GiB 主窗口仅占用 23 页，余量充裕。

### 3. 应用 `UniXNU-sheng` 妙控板内核空间补丁

```bash
cd ~/Project/UniXNU-work/UniXNU-sheng
git apply ../UniXNU/patches/sheng-cn-hyperos3/unixnu-sheng-actuator-cstring.patch
```

原版内置内核未包含苹果妙控板 `VendorID 76, ProductID 613` 所需的 `AppleTopCaseDriverV2`、`AppleUSBTopCaseDriver` 与物理按压震动驱动 `AppleActuatorDriver`，直接追加会触发 `__PRELINK_TEXT` 空间不足。该补丁在 `package/BootLog.c` 中将日常不开启的 `log_gpu_on` 固定为编译期 `0`，从 `__TEXT,__cstring` 稳定释放 6,061 字节，使三大驱动完整装入 32 页内核并达成 `missing=0, stubbed=0`。本仓库的 `profiles/os/macos-27.3-26C5035r/profile.toml` 已预置这三个驱动根项。

### 4. 关闭 `SHENG_BOOT_GUARD` 以支持 `boot_b` 离线固化

如果计划将日常镜像固化到 `boot_b` 实现脱离电脑自由开关机，请在编译 UEFI 固件前将 `UniXNU-sheng/board.toml` 中的 `"SHENG_BOOT_GUARD"` 设为 `"0"`，否则 UEFI 会在每次开机时向 PMIC 写入 `bootloader` 标志，导致后续重启和长按电源键都会被强行送回 Fastboot。

---

## 四、执行构建与国行四项成品适配

### 1. 执行基础构建与固件重编

进入 `UniXNU` 目录，运行官方构建流程，产出内核补丁、驱动套件、`payload.img` 引导盘以及 `userdata-root.img` 根文件系统镜像：

```bash
cd ~/Project/UniXNU-work/UniXNU
./unixnu build
```

若中途调整了 `uefi-sheng` 补丁或 `SHENG_BOOT_GUARD`，可单独快速重编 UEFI 固件：

```bash
cd ~/Project/UniXNU-work/UniXNU
/opt/homebrew/bin/python3 ./unixnu build firmware --os macos-27 --skip-preflight
```

确认以下关键产物已生成：

- UEFI 固件：`uefi-sheng/Build/shengPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd`，大小为 `0x300000` 字节
- 引导负载镜像：`UniXNU/out/sheng/macos-27.3-26C5035r/sheng_macos/payload/payload.img`
- 根分区原始镜像：`UniXNU/out/sheng/macos-27.3-26C5035r/userdata/userdata-root.img`
- 根分区描述文件：`UniXNU/out/sheng/macos-27.3-26C5035r/userdata/userdata-root.json`
- 官方签名策略头目录：`UniXNU-sheng/scripts/policies/macos-27.3-26C5035r/`

首次全量刷入基础 `userdata-root.img` 到平板的 `userdata` 分区。此操作会清空平板当前 Android 数据，请提前做好备份：

```bash
fastboot flash userdata ~/Project/UniXNU-work/UniXNU/out/sheng/macos-27.3-26C5035r/userdata/userdata-root.img
```

### 2. 打包 `header_version = 4` 嵌入式引导镜像

国行澎湃 OS `3.0.303.0` 的 ABL 强制要求 `boot.img` 使用 `header_version = 4` 且忽略独立 `ramdisk` 字段。运行 `scripts/sheng-cn-hyperos3/build_v4_embedded_boot.py`，一次生成首次初始化与日常固化两个经过完整性校验的 `v4` 嵌入式引导镜像：

```bash
python3 ~/Project/UniXNU-work/UniXNU/scripts/sheng-cn-hyperos3/build_v4_embedded_boot.py \
  --work-dir ~/Project/UniXNU-work \
  --out-dir ~/Project/UniXNU-work/v4-boot
```

脚本会产出两个镜像：

- `macos_v4_init_fixed.img`：保留 `unixnu.toml` 中的 `data-reset=1`，**仅用于首次开机初始化 APFS 数据盘**。
- `macos_v4_daily_fixed.img`：已剔除 `data-reset=1`，显式写入以下日常优化启动参数，**用于今后所有日常开机与 `boot_b` 固化**：
  - `uefi-watchdog=0`：覆盖内核内置的 `PE_builtin_boot_args` 默认值，解除重启回 Fastboot 锁。
  - `touch-poll=1`：将 Novatek 触摸线程切为轮询模式，避免休眠漏中断导致触控睡死。
  - `vsync=60 vsync-fixed=1`：将全局刷新率锁定在 60 Hz 稳帧，帧预算从 8.33 ms 翻倍至 16.67 ms，显著缓解 Metal 到 Vulkan 再到 Turnip 翻译层下的掉帧卡顿；如需改回 120 Hz，打包时传 `--vsync 120` 即可。
  - `audio=4`：替换默认 `audio=12`，保留完整双声道扬声器与麦克风，同时去除 `0x8` 测试位在开机 150 秒时模拟按一次电源键的测试线程。
  - `log=0`：日用稳定后关闭每 2 秒向 UFS 闪存刷写同步一次的后台内核日志线程，降低周期唤醒功耗并减少闪存写入。
  - `platform-sleep=1`：启用 `ArmCpu` 与 `ShengSleep` 平台休眠及唤醒源注册，支持短按实体电源键息屏休眠与再按电源键唤醒。

脚本内部关键参数：

- `FD_BASE = 0xA7100000`，`FD_SIZE = 0x300000`
- `BootShim.S` 编译附加 `-DREQUIRES_KERNEL_HEADER=1 -DEMBED_SIZE=<压缩负载字节数>`
- 镜像内核流由 `BootShim + SILICIUM_UEFI.fd + 压缩后的 UNXNFAT1` 顺序拼接并经 gzip 压缩构成
- `mkbootimg.py` 使用 `--header_version 4 --os_version 16.0.0 --os_patch_level 2026-11`，不传 `--ramdisk`

### 3. 补齐 `userdata` 缺失的三张 `.vroot` 完整性哈希表

macOS 27.3 的 `SourceStorage` 启动校验采用 header-only 策略，要求 `userdata` 头部为 Version 2 `SHNGROOT` 清单并包含 `OS.vroot`、`SystemOS.vroot`、`App.vroot` 三个 1 MiB 对齐的对象。若 `userdata-root.json` 中 `"objects"` 为空，内核会报 `SourceStorage: UFS start failed root step 3: root window preparation failed`。

运行 `scripts/sheng-cn-hyperos3/build_vroot_delta.py` 流式计算三张 4 KiB 块级 SHA-256 哈希表，输出仅约 133 MiB 的 Android Sparse 增量刷机包 `userdata-vroot-delta.simg`，约 3 秒即可刷完：

```bash
python3 ~/Project/UniXNU-work/UniXNU/scripts/sheng-cn-hyperos3/build_vroot_delta.py \
  --root-img ~/Project/UniXNU-work/UniXNU/out/sheng/macos-27.3-26C5035r/userdata/userdata-root.img \
  --root-json ~/Project/UniXNU-work/UniXNU/out/sheng/macos-27.3-26C5035r/userdata/userdata-root.json \
  --policy-dir ~/Project/UniXNU-work/UniXNU-sheng/scripts/policies/macos-27.3-26C5035r \
  --out-dir ~/Project/UniXNU-work/v4-boot/vroot-delta
```

刷入增量包并重启回 Fastboot：

```bash
fastboot flash userdata ~/Project/UniXNU-work/v4-boot/vroot-delta/userdata-vroot-delta.simg
fastboot reboot bootloader
```

---

## 五、首次点亮与固化开机规范

### 1. 首次初始化开机

刷完 `userdata-vroot-delta.simg` 并回到 Fastboot 后，执行首次初始化引导：

```bash
fastboot boot ~/Project/UniXNU-work/v4-boot/macos_v4_init_fixed.img
```

正常启动过程如下：

1. Fastboot 传输镜像后，ABL 在板端解压约 14 至 15 秒。
2. 进入 UEFI 阶段，日志可见 `UNIXNURAMDISK: using embedded UNXNFAT1` 并自动跳转 UniXNU 菜单。
3. 倒计时结束后加载 XNU 内核，自动完成约 210 GiB APFS Data 卷初始化。
4. 进入 macOS 27.3 桌面，3048 x 2032 原生分辨率正常点亮，可用内存显示约 10.96 GiB。

### 2. 固化到 `boot_b` 实现脱离电脑自由开关机，推荐

小米平板 6S Pro 国行版 `boot_b` 分区实测容量为 `0xC000000` 即 192 MiB，而日常镜像仅约 70 至 91 MiB，可直接刷入 `boot_b` 持久化，无需修改 `vbmeta_b` 与 `vendor_boot_b`。

> 重要提醒：固化到 `boot_b` 时**务必只刷入 `macos_v4_daily_fixed.img`，绝对不要刷入带 `data-reset=1` 的 `macos_v4_init_fixed.img`**，否则每次开机都会清空你的 macOS 数据盘。

在 Fastboot 模式下确认当前槽位为 `b` 后执行固化并正常重启：

```bash
fastboot getvar current-slot
fastboot flash boot_b ~/Project/UniXNU-work/v4-boot/macos_v4_daily_fixed.img
fastboot reboot
```

重启完成后即可拔掉数据线，此后随时关机或重启，按电源键开机即可自动直进 macOS 桌面。

### 3. 可选：不覆盖 `boot_b` 的临时内存引导方式

如果希望在改镜像或测试新驱动时先零风险验证，可继续用临时引导命令：

```bash
fastboot boot ~/Project/UniXNU-work/v4-boot/macos_v4_daily_fixed.img
```

也可直接调用附带的一键脚本 `scripts/sheng-cn-hyperos3/run_v4_boot.sh`，默认引导 `daily` 日常镜像，仅在明确需要清空重建数据盘时才传 `init`。

### 4. 返回原厂澎湃 OS

- 若未固化 `boot_b`：长按电源键关机后进入原厂 Recovery 执行一次清除数据，即可恢复原厂澎湃 OS。
- 若已固化 `boot_b`：长按音量下加电源键进入 Fastboot，从对应国行澎湃 OS `3.0.303.0.WNXCNXM` 官方包中提取原厂 `boot.img` 刷回 `boot_b`，随后进入 Recovery 清除数据即可完整还原：
  ```bash
  fastboot flash boot_b /path/to/stock_boot.img
  fastboot reboot recovery
  ```

---

## 六、进入桌面后的日常优化与软件建议

### 1. 彻底禁用死循环占用单核的 `com.apple.msrpc.netlogon`

实机性能排查发现，系统守护进程 `rpcsvchost -launchd netlogon.bundle` 在 macOS 27.3 上容易陷入 100% 单核死循环且无视普通 `SIGTERM` 信号。建议创建 `/Library/LaunchDaemons/com.local.bootfix.plist`，在每次开机时自动修正时区、确保 SSH 可用，并在开机后强制禁用并向 `netlogon` 发送 `SIGKILL` 兜底：

```bash
sudo tee /Library/LaunchDaemons/com.local.bootfix.plist >/dev/null <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.local.bootfix</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>-c</string>
    <string>defaults write /Library/Preferences/com.apple.timezone.auto Active -bool NO; ln -sf /var/db/timezone/zoneinfo/Asia/Shanghai /etc/localtime 2>/dev/null || true; launchctl enable system/com.openssh.sshd 2>/dev/null || true; launchctl bootstrap system /System/Library/LaunchDaemons/ssh.plist 2>/dev/null || true; launchctl disable system/com.apple.msrpc.netlogon 2>/dev/null || true; launchctl kill KILL system/com.apple.msrpc.netlogon 2>/dev/null || true; pkill -9 -f "rpcsvchost.*netlogon" 2>/dev/null || true; (sleep 20; launchctl kill KILL system/com.apple.msrpc.netlogon 2>/dev/null || true; pkill -9 -f "rpcsvchost.*netlogon" 2>/dev/null || true) &amp;</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
</dict>
</plist>
EOF
sudo chown root:wheel /Library/LaunchDaemons/com.local.bootfix.plist
sudo chmod 644 /Library/LaunchDaemons/com.local.bootfix.plist
```

### 2. 软件架构选择与浏览器推荐

- **一律选择 Apple 芯片版即 `arm64` 或 `aarch64`**：骁龙 8 Gen 2 平台运行的 UniXNU macOS 为纯原生 ARM64 环境且不含 Rosetta 2，无法运行 Intel x86_64 软件。通过 Homebrew 安装如 `brew install --cask google-chrome clash-verge-rev` 会自动获取原生 ARM64 版本，安装后可执行 `sudo xattr -dr com.apple.quarantine "/Applications/应用名.app"` 清理隔离属性。
- **在线视频与网页浏览推荐 Google Chrome**：高通 VPU 硬件视频解码本身可稳定零丢帧，但 UniXNU 当前沙盒白名单仅向 `WindowServer` 放行自定义 Adreno GPU 插件，Safari 的 `WebKit.GPU` 沙盒会拦截加载该插件并易触发 600 MB 内存回收导致播放微卡；实测改用原生 ARM64 版 **Google Chrome** 可获得更稳定的网页滑动与视频播放体验。
- **系统避坑红线**：**切勿在终端运行 `wdutil`**，该工具会触发当前高通 Wi-Fi 驱动内核崩溃重启；避免直接调用未装命令行工具时的 `/usr/bin/python3` 以免频繁弹出 Xcode CLT 安装提示。

---

## 七、实机常见问题排查速查

| 现象 | 原因 | 解决方法 |
| --- | --- | --- |
| `fastboot boot` 在 0.2 秒内立刻退回 Fastboot | 镜像使用了 `header_version = 0`，被国行 3.0.303.0 ABL 拒绝 | 改用 `header_version = 4`，并设置 `--os_version 16.0.0 --os_patch_level 2026-11` |
| 成功进入 UniXNU 界面，但显示 `no boot entry found` | GKI v4 规范下 ABL 忽略 `boot.img` 的 `ramdisk` 字段，未挂载 `SHENGESP` | 使用本指南的嵌入式 `UNXNFAT1` 方案，将压缩负载拼接进内核段并启用 `0xA75FF000` 描述符 |
| BootShim 阶段死机或卡死 | 若手动将 73 MB 负载强行拷贝至 `0xA8000000`，会覆盖 ABL 解压后尚未拷出的 `SILICIUM_UEFI.fd` | 遵循补丁做法，不搬运负载，直接在 `BootShim.S` 记录原址 `x1 + FD_SIZE` 并在 `MemoryMapLib.c` 保护该内存段 |
| UEFI 交接 XNU 时触发 `Data abort` 且 `FAR 0x8B9D00000` | 国行 3.0.303.0 高段硬件保护空洞起点早于国际版 22 MiB | 应用最新 `uefi-sheng-cn-hyperos3.patch` 保护 `0x8B9000000..0x8C0000000` 区间 |
| 12 GB 机型开机后仅识别 6.41 GiB 内存 | 国行 ABL 将高段 9 GiB 拆成 3 GiB 与 6 GiB 两段，原版单条校验失败回退静态表 | 应用最新 `uefi-sheng-cn-hyperos3.patch` 与 `darwinboot-10g-window.patch`，配合 32 页内核可完整解锁 10.96 GiB |
| XNU 启动日志报 `SourceStorage: UFS start failed root step 3` | `userdata` 缺少 `OS.vroot`、`SystemOS.vroot`、`App.vroot` 及 Version 2 `SHNGROOT` 清单 | 运行 `build_vroot_delta.py` 计算并校验三张表，3 秒刷入 `userdata-vroot-delta.simg` |
| 刷写 `vendor_boot_a` 切 `a` 槽报 `Load Error` | 新机出厂 `a` 槽签名链不完整，不要切到 `a` 槽折腾 | 切回原厂 `b` 槽 `fastboot set_active b`，全程使用零分区改动的嵌入式 `v4` 方案 |
| 固化 `boot_b` 后，重启或长按电源键仍然自动回到 Fastboot | 存在三层强制回 Fastboot 机制：UEFI 的 `SHENG_BOOT_GUARD=1`、PMIC `SDAM 0x48` 残留标志与内核内置默认 `uefi-watchdog=1` | 编译 UEFI 时设 `SHENG_BOOT_GUARD=0` 并应用补丁清零 `SDAM 0x48`，日常镜像显式写入 `uefi-watchdog=0` 后重刷 `boot_b` |
| 进入桌面使用一段时间后触摸屏突然无反应，键盘正常 | Novatek 触摸线程在 3 秒无触控进入休眠后死等 GPIO25 中断导致挂起 | 在日常镜像的 `unixnu.toml` 启动参数中添加 `touch-poll=1` 切为轮询防睡死模式 |
| 苹果妙控板被识别成普通鼠标，无手势或无法物理按压 | 内核缺少 `AppleTopCaseDriverV2` 与 `AppleActuatorDriver` | 应用 `unixnu-sheng-actuator-cstring.patch` 腾出 cstring 空间，并在 `profile.toml` 启用三大妙控板驱动重新构建内核 |
| 第三方蓝牙键盘反复弹出「键盘设置助理」且无法识别 | 键盘未报国家代码且 `/Library/Preferences/com.apple.keyboardtype.plist` 缺少该设备记录 | 通过 `ioreg` 查出 `ProductID`、`VendorID` 与 `CountryCode`，用 `PlistBuddy` 写入 `PID-VID-CC = 40` 即 ANSI 布局并刷新 `cfprefsd` |
| 按实体电源键无法息屏休眠 | 未传 `platform-sleep=1`，内核维持设备树默认 `sleep-disabled=1` | 在日常镜像启动参数中加入 `platform-sleep=1` 开启 `ArmCpu` 与 `ShengSleep` 睡眠唤醒源 |
| 按电源键熄屏后轻碰屏幕仍会唤醒 | `TouchProbe.cpp` 仅检查磁吸键盘盖合盖状态，未接入背光熄灭或准备入睡门控；后台软件拦截空闲深睡时更易出现 | 退出阻止系统空闲睡眠的后台程序或合上磁吸键盘盖缓解；如需彻底根治，需在 `AppleARMBacklight.cpp`、`TouchProbe.cpp` 与 `NativeHidInput.cpp` 接入背光灭亮与睡眠门控 |
| UU远程连接平板一直卡在加载画面 | `UURemoteServer` 撞上 `NativeAdrenoMetal` 下的 `HDRImageConverter_Metal` 空指针崩溃，且 `ScreenCaptureKit` 连续录屏流返回 0 帧 | 改用 macOS 自带「屏幕共享」即 VNC 或支持纯软编的远程工具，或在 UU远程中关闭硬件编码与 HDR 并排除代理干扰 |
| 启动盘名称显示长串测试版卷标且桌面常驻 `Data` 磁盘图标 | 根目录 `/` 挂载只读封存卷 `FizzSeedUpdate26C5035r.arm64eSystemCryptex` 与 `.vroot` 校验绑定不可改名；225.5 GB `Data` 卷被识别为外置磁盘 | 切勿修改系统卷标也不要推出 `Data` 卷；在访达设置中取消勾选显示「外置磁盘」与「硬盘」即可隐藏图标 |
| 系统日常掉帧、发烫或 CPU 空闲居高不下 | 120 Hz 帧预算过紧、`com.apple.msrpc.netlogon` 死循环吃单核，且 `log=1` 每 2 秒刷盘 | 日常镜像启用 `vsync=60 vsync-fixed=1`、`audio=4`、`log=0`，部署 `com.local.bootfix.plist` 强制清除 `netlogon`，优先使用静态壁纸与 2 倍整数缩放 `1524 x 1016` |

---

## 八、当前已知功能边界与双系统共存评估

### 1. 当前功能缺失与受限清单

- **硬件层缺失**：前后内置摄像头未移植，内核已禁用 `cameracaptured`，视频通话需外接 USB UVC 摄像头；无侧边指纹识别、无重力与光线传感器自动旋屏调光、无 Type-C DP Alt Mode 外接显示器输出、无原装手写笔压感与悬停。
- **苹果生态与安全受限**：无 Rosetta 2，只能运行原生 ARM64 软件；无硬件安全隔区 SEP，不支持 FileVault 全盘加密、Apple Pay 与部分硬解 DRM 流媒体；不支持系统在线 OTA 升级；不支持隔空投送 AirDrop、接力 Handoff、随航、通用剪贴板与 iPhone 镜像。
- **图形与编解码边界**：实机已验证 `/chosen/text-fixups` 命中 8 位 BGRA 直出与 `gpu-owned-coherent=1`，桌面主流快速路径已基本吃满，可按需在插电闲置时运行系统自带 `Shader Cache.app` 预热原生着色器。但高通 VPU 仅验证支持 H.264 与 HEVC 硬解，在线视频切到 AV1 或 VP9 会回退 CPU 软解；同时 GPU 沙盒补丁 `zzw-native-adreno-sandbox-grant` 仅做 16 字节精确进程名匹配而不支持通配符，沙盒内浏览器辅助进程可能回退软合成。

### 2. 澎湃 OS 3 与 macOS 27.3 双系统无损共存方案，已实机验证

在 512 GB 顶配版国行小米平板 6S Pro 上，我们已经实机验证通过**「LUN 0 物理隔断分区 + 默认原厂澎湃 OS + Fastboot 2 秒临时引导 macOS」**双系统共存方案。两套系统数据永久独立保留、互不清空、无需改动 `a` 槽固件。

#### 实机落地的核心分区布局，512 GB 机型
- **2A 房 `userdata` 即 `sda29`**：4K 扇区 `3,094,592 .. 67,108,863`，容量 **244.20 GiB**，专属原厂澎湃 OS `OS3.0.306.0.WNXCNXM`，实测进原厂 Recovery 清数据与日常使用完全不触碰相邻分区。
- **2B 房 `unixnu` 即 `sda30`**：4K 扇区 `67,108,864 .. 128,584,698`，容量 **234.51 GiB**，专属 macOS 27.3。由于其末尾扇区与原单系统 `userdata` 完全对齐，原本躺在尾部的 210 GiB APFS 数据盘 `SHNGDATA` 在物理扇区上无需搬运即可原地无损保留。

#### 实操关键步骤摘要
1. **免第三方 TWRP 的只读内存 Linux 工具盘**：临时设 `ENABLE_SECUREBOOT = "0"` 编出工具专用 UEFI，结合 `sm8550-mainline` 主线 Linux 7.3.4 内核、`sheng.dtb` 与静态 `arm64` 版 `busybox`，打包成国行 GKI v4 嵌入式只读镜像，通过 `fastboot boot` 启动并在宿主机枚举 USB CDC ACM 串口。
2. **全盘只读备份与板内无损对拷**：通过串口将平板全部 6 块 UFS 磁盘共 12 份原厂主备 GPT 表双副本离机备份并通过 SHA-256 校验；随后用板内 UFS 4.0 高速复制将原 `userdata` 开头 `16.39 GiB` 的 `SHNGROOT` 与三张 `.vroot` 校验表复制到新 `unixnu` 起点 `LBA 67,108,864`，距尾部 `SHNGDATA` 留有约 7.1 GiB 安全空白隔离带。
3. **先备后主安全写表**：离线核对原厂主备分区数组完全一致后，严格按「先写备份 GPT 回读校验，再写主 GPT 回读校验」顺序写入新 LUN 0 分区表并执行 `blockdev --rereadpt /dev/sda` 验证 `sda29` 与 `sda30` 正常枚举。
4. **单行驱动补丁重编内核**：应用 `patches/sheng-cn-hyperos3/unixnu-sheng-dualboot-partition.patch` 将 `UniXNU-sheng/drivers/ShengUfs/RootLayout.h` 中的分区匹配名由 `"userdata"` 改为 `"unixnu"`，注意 `sheng_macos_defconfig` 中的 `CONFIG_XNU_SOURCE_STORAGE_TABLES="userdata"` 必须保留原值不可修改；重新预链接密封内核并打包双系统专用引导镜像 `macos_v4_dualboot_unixnu.img`。
5. **激活澎湃 OS 与日常无损切换**：将对应版本原厂 `boot.img` 刷回原厂槽位，进小米原厂 Recovery 执行一次「清除数据」初始化 244.20 GiB `userdata` 即可正常开机直进澎湃 OS。此后平时按电源键默认进原厂澎湃 OS；想用 macOS 时关机按音量下加电源键进 Fastboot 连 Mac 执行 `fastboot boot macos_v4_dualboot_unixnu.img`，约 1 分钟直进独立 `unixnu` 分区里的 macOS 桌面，用完关机再开又自动回到澎湃 OS。

#### 为什么暂不做平板本地免电脑双向开机菜单
- **UEFI 暂缺安全写 UFS 槽位通路**：`uefi-sheng` 默认 `SHENG_VENDOR_HW=0` 未加载 `UFSDxe`，无法直接向 UFS LUN 4 改写 A/B 槽位属性；且一旦切到澎湃 OS 槽，下次开机会绕过 macOS 槽里的 UniXNU 菜单，不 Root 无法在安卓内免电脑切回。
- **两条捷径已从源码排除**：当前 `SourceStorage` 启动期写死走内置 UFS 不支持外置 USB-C 固态硬盘启动，也不解析 Android FBE 加密 F2FS 内的镜像文件。

#### 双系统必须守住的四条防变砖红线
1. **只动 LUN 0 末端，绝不触碰敏感分区**：严禁修改 LUN 4、XBL 所在物理 LUN、UFS Boot LU 标志、RPMB、`persist` 与校准分区；改表前必须将全部可读 LUN 的主备 GPT 完整离机备份。
2. **绝不直接运行官方整包脚本**：官方 `flash_all.sh` 与 `flash_all_except_storage.sh` 会整刷 `super` 并可能重写分区表，会冲毁双系统结构。
3. **关闭澎湃 OS 自动 OTA 系统更新**：日常在应用商店更新所有软件和内置 App 完全安全，但务必在系统设置中关闭「自动下载更新」与「自动安装系统更新」，避免在线 OTA 触发 Virtual A/B 切槽或升级 ABL 导致 macOS 引导镜像不兼容。
4. **始终保持 Bootloader 解锁且勿依赖 EDL 9008 兜底**：小米新机 EDL 受签名与授权限制，任何高危操作前务必先留好离机备份与 Fastboot 逃生通道。
