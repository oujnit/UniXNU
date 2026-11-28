#!/usr/bin/env bash
set -euo pipefail

FASTBOOT="${FASTBOOT:-$(command -v fastboot || echo /opt/homebrew/bin/fastboot)}"
DIR="${V4_BOOT_DIR:-$(cd "$(dirname "$0")/../../../v4-boot" 2>/dev/null && pwd || pwd)}"

MODE="${1:-daily}"
case "$MODE" in
  daily)
    IMG="$DIR/macos_v4_daily_fixed.img"
    ;;
  init)
    IMG="$DIR/macos_v4_init_fixed.img"
    echo "警告: init 模式包含 data-reset=1，会重置 macOS 数据盘。"
    ;;
  *)
    echo "用法: $0 [daily|init]"
    exit 1
    ;;
esac

if [[ ! -f "$IMG" ]]; then
  echo "找不到启动镜像: $IMG"
  echo "可通过 V4_BOOT_DIR=/path/to/v4-boot 指定镜像目录。"
  exit 1
fi

echo "== 等待平板进入 Fastboot 模式..."
while ! "$FASTBOOT" devices | grep -q fastboot; do
  sleep 1
done
"$FASTBOOT" devices

echo "== 引导镜像: $IMG"
"$FASTBOOT" boot "$IMG"
echo "== 已下发引导指令，等待平板解压并启动 macOS..."
