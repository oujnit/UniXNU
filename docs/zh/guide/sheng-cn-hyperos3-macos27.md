# 小米平板 6S Pro 国行澎湃 OS 3 刷入 macOS 27.3 完整安装指南

本文档完整记录在国行小米平板 6S Pro 12.4，代号 `sheng`，型号 `24018RPACC`，12 GB 内存与 512 GB 存储版本，原厂国行澎湃 OS `3.0.303.0.WNXCNXM.C07` 环境下，通过 UniXNU 成功构建、刷入并点亮 **macOS 27.3 Beta 26C5035r** 的全流程、核心适配补丁与排障方案。

本方案不修改出厂分区表，不改动 `vendor_boot_b`、`vbmeta_b` 与 `init_boot_b`，不回锁 Bootloader。首次调试阶段通过 Fastboot 临时内存引导实现零引导分区改动验证；首次初始化进入桌面后，可将日常启动镜像直接固化刷入 192 MiB 容量的 `boot_b` 分区，从此完全脱离电脑自由关机、重启并自动直进 macOS 桌面，未来需要时也可随时通过 Fastboot 刷回原厂 `boot.img` 恢复澎湃 OS。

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

git clone --recurse-submodules https://github.com/UniXNU/UniXNU.git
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

## 三、执行基础构建

进入 `UniXNU` 目录，运行官方构建流程，产出内核补丁、驱动套件、`payload.img` 引导盘以及 `userdata-root.img` 根文件系统镜像：

```bash
cd ~/Project/UniXNU-work/UniXNU
./unixnu build
```

构建完成后确认以下关键产物已存在：

- 引导负载镜像：`UniXNU/out/sheng/macos-27.3-26C5035r/sheng_macos/payload/payload.img`
- 根分区原始镜像：`UniXNU/out/sheng/macos-27.3-26C5035r/userdata/userdata-root.img`
- 根分区描述文件：`UniXNU/out/sheng/macos-27.3-26C5035r/userdata/userdata-root.json`
- 官方签名策略头目录：`UniXNU-sheng/scripts/policies/macos-27.3-26C5035r/`

首次全量刷入基础 `userdata-root.img` 到平板的 `userdata` 分区。此操作会清空平板当前 Android 数据，请提前做好备份：

```bash
fastboot flash userdata ~/Project/UniXNU-work/UniXNU/out/sheng/macos-27.3-26C5035r/userdata/userdata-root.img
```

---

## 四、针对国行澎湃 OS 3.0.303.0 的四大核心适配

直接按国际版默认 `header_version = 0` 流程在国行澎湃 OS `3.0.303.0` 上启动会连续触发四个硬件与固件级限制。必须按以下四步完成适配，方可稳定进入桌面。

### 适配 1：通过嵌入式 `UNXNFAT1` 绕过 GKI v4 忽略 ramdisk 的限制

**问题根因**：国行澎湃 OS `3.0.303.0` 的 ABL 引导器强制要求 `boot.img` 使用 `header_version = 4`，拒绝所有 `header_version = 0` 镜像并在 0.174 秒内退回 Fastboot。同时按 GKI v4 规范，ABL 会完全忽略 `boot.img` 自带的 `ramdisk` 字段，导致 UEFI 启动后找不到 `SHENGESP` 而提示 `no boot entry found`。

**解决思路**：不改动任何 `vendor_boot` 或 `a/b` 槽位，而是将约 73 MB 压缩后的 `UNXNFAT1` 格式 `payload.img` 直接拼接在 `BootShim + SILICIUM_UEFI.fd` 末尾，整体 gzip 压缩塞入 `header_version = 4` 的 `kernel` 段。ABL 解压加载后，由 `BootShim.S` 将内嵌负载的物理地址和长度写入 UEFI 保留区 `0xA75FF000`，再由 `UniXNURamDiskDxe.c` 直接识别挂载为 `SHENGESP`。

1. 应用本仓库提供的 `uefi-sheng` 补丁，位于 `patches/sheng-cn-hyperos3/uefi-sheng-cn-hyperos3.patch`：
   ```bash
   cd ~/Project/UniXNU-work/uefi-sheng
   git apply ../UniXNU/patches/sheng-cn-hyperos3/uefi-sheng-cn-hyperos3.patch
   ```
   该补丁包含三处核心修改：
   - `BootShim/BootShim.S`：支持 `-DEMBED_SIZE=...` 宏；若 `EMBED_SIZE > 0`，将魔数 `0x444D4152324E5855` 即小端序字符串 `UXN2RAMD`、负载原址 `x1 + FD_SIZE` 与长度 `EMBED_SIZE` 写入保留地址 `0xA75FF000`，执行 `dc cvac` 刷回主存，随后仅拷贝 `SILICIUM_UEFI.fd` 到 `FD_BASE`，绝不覆盖内嵌负载。
   - `Platforms/Xiaomi/shengPkg/Library/MemoryMapLib/MemoryMapLib.c`：增加 `ShengEmbeddedPayload` 与 `ShengProtectStaticInputs`，在 12 GB 静态内存映射中保护 `0xA75FF000` 所指向的嵌入式负载区及 FDT 与 initrd，并将 `DRAM bank 1 low` 收缩至 `0x39000000` 避开国行硬件保护空洞。
   - `Platforms/Xiaomi/shengPkg/Library/PlatformSecLib/PlatformSec.c` 与 `PlatformSecLib.inf`：在关闭 `SHENG_BOOT_GUARD=0` 的正常开机路径中，主动通过 SPMI 将 PMIC `SDAM 0x48` 寄存器的重启原因位清零，避免旧的 `bootloader` 标志残留导致重启被劫持回 Fastboot。

2. `UniXNU` 侧的 `package/UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.c` 已集成对 `0xA75FF000` 描述符的优先检测：命中 `UXN2RAMD` 且目标地址以 `UNXNFAT1` 开头时直接挂载嵌入式负载；未命中时平滑回退至原有的 `/chosen` initrd 逻辑，完全兼容国际版及其他机型。

### 适配 2：修复国行 12 GB 硬件内存保护空洞

**问题根因**：实机测试中，国行澎湃 OS `3.0.303.0` 高段不可访问硬件保护空洞始于 `0x8B9D00000`，比国际版记录的 `0x8BB300000` 提前了 22 MiB。若按原映射清理高段内存，在 `DarwinFlush` 阶段会触发 `Data abort: Synchronous external abort at FAR 0x8B9D00000`。

**解决方式**：上述 `uefi-sheng-cn-hyperos3.patch` 已同步将 `MemoryMapLib.c` 中 `DRAM bank 1 low` 的长度由 `0x3B300000` 收缩至 `0x39000000`，彻底避开 `0x8B9D00000` 空洞。

完成补丁应用后，重新编译 `uefi-sheng` 固件。如果计划后续将日常镜像固化到 `boot_b` 实现离线自由关机与重启，务必在编译时将 `UniXNU-sheng/board.toml` 中的 `"SHENG_BOOT_GUARD"` 临时设为 `"0"`，否则 UEFI 里的 `ShengPlatformSecLib.c` 会在每次开机时往 PMIC 写入 `bootloader` 标志，导致之后无论正常重启还是长按电源键都会被强行送回 Fastboot：

```bash
cd ~/Project/UniXNU-work/UniXNU
/opt/homebrew/bin/python3 ./unixnu build firmware --os macos-27 --skip-preflight
```

确认最新产物 `~/Project/UniXNU-work/uefi-sheng/Build/shengPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd` 生成且大小为 `0x300000` 字节。

### 适配 3：打包 `header_version = 4` 嵌入式首次初始化与日常启动镜像

运行打包脚本 `scripts/sheng-cn-hyperos3/build_v4_embedded_boot.py`，一次生成两个经过完整性校验的 `v4` 嵌入式引导镜像：

```bash
python3 ~/Project/UniXNU-work/UniXNU/scripts/sheng-cn-hyperos3/build_v4_embedded_boot.py \
  --work-dir ~/Project/UniXNU-work \
  --out-dir ~/Project/UniXNU-work/v4-boot
```

脚本会产出以下两个约 70 MiB 的镜像：

- `macos_v4_init_fixed.img`：保留 `unixnu.toml` 中的 `data-reset=1`，**仅用于首次开机初始化 APFS 数据盘**。
- `macos_v4_daily_fixed.img`：已剔除 `data-reset=1`，显式写入 `uefi-watchdog=0` 覆盖内核内置的 `PE_builtin_boot_args` 默认值，并加入 `touch-poll=1`，**用于今后所有日常开机与 `boot_b` 固化，既保留全部个人数据，又彻底解除重启回 Fastboot 锁，同时避免 Novatek 触控线程在低功耗休眠下死等 GPIO25 中断导致断触**。

脚本内部关键参数说明：

- `FD_BASE = 0xA7100000`，`FD_SIZE = 0x300000`
- `BootShim.S` 编译附加 `-DREQUIRES_KERNEL_HEADER=1 -DEMBED_SIZE=<压缩负载字节数>`
- 镜像内核流由 `BootShim + SILICIUM_UEFI.fd + 压缩后的 UNXNFAT1` 顺序拼接并经 gzip 压缩构成
- `mkbootimg.py` 使用 `--header_version 4 --os_version 16.0.0 --os_patch_level 2026-11`，不传 `--ramdisk`

### 适配 4：补齐 `userdata` 缺失的三张 `.vroot` 完整性哈希表

**问题根因**：macOS 27.3 的 `SourceStorage` 启动校验采用 header-only 策略，要求 `userdata` 头部为 Version 2 `SHNGROOT` 清单并包含 `OS.vroot`、`SystemOS.vroot`、`App.vroot` 三个 1 MiB 对齐的对象，且每张表的 SHA-256 必须与官方策略头 `UniXNU-sheng/scripts/policies/macos-27.3-26C5035r/{OS,SystemOS,App}/manifest.header.bin` 偏移 88 字节处严格一致。若 `userdata-root.json` 中 `"objects"` 为空，XNU 内核启动时会报 `SourceStorage: UFS start failed root step 3: root window preparation failed`。

**解决方式**：无需重新打包或重刷 16 GiB 全量镜像。运行 `scripts/sheng-cn-hyperos3/build_vroot_delta.py`，从 `userdata-root.img` 流式计算三张 4 KiB 块级 SHA-256 哈希表，100% 通过官方策略头校验后，输出仅约 133 MiB 的 Android Sparse 增量刷机包 `userdata-vroot-delta.simg`。该增量包只覆盖块 0 的 Version 2 `SHNGROOT` 清单与镜像末尾的 133 MiB，中间约 16.27 GiB 原数据全部以 `DONT_CARE` 跳过，约 3 秒即可刷完：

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

## 五、首次点亮与日常启动规范

### 1. 首次初始化开机

刷完 `userdata-vroot-delta.simg` 并回到 Fastboot 后，执行首次初始化引导：

```bash
fastboot boot ~/Project/UniXNU-work/v4-boot/macos_v4_init_fixed.img
```

正常启动过程如下：

1. Fastboot 传输约 70 MiB 镜像后，ABL 在板端解压约 14 至 15 秒。
2. 进入 UEFI 阶段，日志可见 `UNIXNURAMDISK: using embedded UNXNFAT1 at 0xA8300100` 并自动跳转 UniXNU 菜单。
3. 倒计时结束后加载 XNU 内核，屏幕顶部出现状态条并滚动内核启动日志，自动完成约 210 GiB APFS Data 卷初始化。
4. 随后进入 macOS 27.3 Golden Gate 桌面，3048 x 2032 原生分辨率正常点亮。

### 2. 固化到 `boot_b` 实现脱离电脑自由开关机，推荐

首次初始化成功进入桌面后，如果不固化引导分区，平板重启后会因原厂 `boot_b` 找不到 Android 数据区而退回 Fastboot。小米平板 6S Pro 国行版 `boot_b` 分区实测容量为 `0xC000000` 即 192 MiB，而日常启动镜像 `macos_v4_daily_fixed.img` 仅 70 MiB，可直接刷入 `boot_b` 持久化，且经实机验证无需修改 `vbmeta_b` 与 `vendor_boot_b` 即可正常离线开机。

> 重要提醒：固化到 `boot_b` 时**务必只刷入 `macos_v4_daily_fixed.img`，绝对不要刷入带 `data-reset=1` 的 `macos_v4_init_fixed.img`**，否则每次开机都会清空你的 macOS 数据盘。

在 Fastboot 模式下确认当前槽位为 `b` 后执行固化并正常重启：

```bash
fastboot getvar current-slot
fastboot flash boot_b ~/Project/UniXNU-work/v4-boot/macos_v4_daily_fixed.img
fastboot reboot
```

刷入完成重启后，平板会自动经过 UEFI 与 UniXNU 菜单直接进入 macOS 27.3 桌面。此后可以拔掉数据线，随时关机或重启，按电源键开机即可自动进入 macOS。

### 3. 可选：不覆盖 `boot_b` 的临时内存引导方式

如果暂时不希望改写原厂 `boot_b` 分区，也可以继续在每次进 Fastboot 后使用日常镜像临时引导：

```bash
fastboot boot ~/Project/UniXNU-work/v4-boot/macos_v4_daily_fixed.img
```

也可直接使用附带的一键脚本 `scripts/sheng-cn-hyperos3/run_v4_boot.sh`，默认即引导 `daily` 日常镜像：

```bash
./scripts/sheng-cn-hyperos3/run_v4_boot.sh
```

仅在明确希望清空并重建 macOS 数据盘时，再显式传入 `init` 参数：

```bash
./scripts/sheng-cn-hyperos3/run_v4_boot.sh init
```

### 4. 返回原厂澎湃 OS

- 若未固化 `boot_b`：长按电源键关机后进入原厂 Recovery 执行一次清除数据，即可恢复原厂澎湃 OS。
- 若已将日常镜像固化到 `boot_b`：长按音量下加电源键进入 Fastboot，从对应国行澎湃 OS `3.0.303.0.WNXCNXM` 官方包中提取原厂 `boot.img` 刷回 `boot_b`，随后进入 Recovery 清除数据即可完整还原：
  ```bash
  fastboot flash boot_b /path/to/stock_boot.img
  fastboot reboot recovery
  ```

---

## 六、实机常见问题排查速查

| 现象 | 原因 | 解决方法 |
| --- | --- | --- |
| `fastboot boot` 在 0.2 秒内立刻退回 Fastboot | 镜像使用了 `header_version = 0`，被国行 3.0.303.0 ABL 拒绝 | 改用 `header_version = 4`，并设置 `--os_version 16.0.0 --os_patch_level 2026-11` |
| 成功进入 UniXNU 界面，但显示 `no boot entry found` | GKI v4 规范下 ABL 忽略 `boot.img` 的 `ramdisk` 字段，未挂载 `SHENGESP` | 使用本指南的嵌入式 `UNXNFAT1` 方案，将压缩负载拼接进内核段并启用 `0xA75FF000` 描述符 |
| BootShim 阶段死机或卡死 | 若手动将 73 MB 负载强行拷贝至 `0xA8000000`，会覆盖 ABL 解压后尚未拷出的 `SILICIUM_UEFI.fd` | 遵循补丁做法，不搬运负载，直接在 `BootShim.S` 记录原址 `x1 + FD_SIZE` 并在 `MemoryMapLib.c` 保护该内存段 |
| UEFI 交接 XNU 时触发 `Data abort` 且 `FAR 0x8B9D00000` | 国行 3.0.303.0 高段硬件保护空洞起点早于国际版 22 MiB | 应用补丁将 `MemoryMapLib.c` 中 `DRAM bank 1 low` 长度收缩至 `0x39000000` |
| XNU 启动日志报 `SourceStorage: UFS start failed root step 3` | `userdata` 缺少 `OS.vroot`、`SystemOS.vroot`、`App.vroot` 及 Version 2 `SHNGROOT` 清单 | 运行 `build_vroot_delta.py` 计算并校验三张表，3 秒刷入 `userdata-vroot-delta.simg` |
| 刷写 `vendor_boot_a` 切 `a` 槽报 `Load Error` | 新机出厂 `a` 槽签名链不完整，不要切到 `a` 槽折腾 | 切回原厂 `b` 槽 `fastboot set_active b`，全程使用零分区改动的嵌入式 `v4` 方案 |
| 固化 `boot_b` 后，重启或长按电源键仍然自动回到 Fastboot | 存在三层强制回 Fastboot 机制：UEFI 的 `SHENG_BOOT_GUARD=1`、硬件残留的 PMIC `SDAM 0x48` 标志、以及内核 `BootWatchdogPolicy.c` 内置默认参数 `uefi-watchdog=1` | 编译 UEFI 时设 `SHENG_BOOT_GUARD=0` 并应用补丁在 `PlatformSec.c` 清零 `SDAM 0x48`，同时在 `unixnu.toml` 显式写入 `uefi-watchdog=0` 覆盖内置默认值后重新刷入 `boot_b` |
| 进入桌面使用一段时间后触摸屏突然无反应，键盘正常 | Novatek 触摸线程在 3 秒无触控进入 doze 休眠后无超时死等 GPIO25 中断，漏脉冲后永久挂起 | 在日常镜像的 `unixnu.toml` 启动参数中添加 `touch-poll=1` 切为轮询防睡死模式 |
| 刚进桌面明显卡顿，或编译着色器时内存吃满 | 首次开机 434 个系统 Metal 着色器库为冷缓存，且 Spotlight 索引与透明毛玻璃特效叠加 | 打开“降低透明度”与“减弱动态效果”，按需暂停 Spotlight 索引，使用“着色器缓存”预热核心系统库 |
