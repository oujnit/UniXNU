#!/usr/bin/env python3
"""Build header_version=4 embedded UNXNFAT1 boot images for Xiaomi Pad 6S Pro CN HyperOS 3."""
import argparse
import gzip
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

FD_BASE = 0xA7100000
FD_SIZE = 0x300000
V4_PAGE = 4096
V4_HEADER_SIZE = 1584


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_tool(names: list[str], extra_paths: list[str]) -> str:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    for candidate in extra_paths:
        if Path(candidate).exists():
            return candidate
    raise FileNotFoundError(f"Required tool not found: {names}")


def compile_embedded_shim(uefi_dir: Path, embed_size: int, scratch: Path) -> bytes:
    clang = find_tool(
        ["clang"],
        ["/opt/homebrew/opt/llvm@22/bin/clang", "/opt/homebrew/opt/llvm/bin/clang"],
    )
    objcopy = find_tool(
        ["llvm-objcopy"],
        ["/opt/homebrew/opt/llvm@22/bin/llvm-objcopy", "/opt/homebrew/opt/llvm/bin/llvm-objcopy"],
    )
    obj = scratch / f"shim_{embed_size}.o"
    raw = scratch / f"shim_{embed_size}.bin"
    subprocess.run(
        [
            clang,
            "--target=aarch64-none-elf",
            "-c",
            f"-DFD_BASE={FD_BASE}",
            f"-DFD_SIZE={FD_SIZE}",
            "-DREQUIRES_KERNEL_HEADER=1",
            f"-DEMBED_SIZE={embed_size}",
            str(uefi_dir / "BootShim/BootShim.S"),
            "-o",
            str(obj),
        ],
        check=True,
    )
    subprocess.run([objcopy, "-O", "binary", str(obj), str(raw)], check=True)
    shim = raw.read_bytes()
    assert shim[56:60] == b"ARM\x64", "BootShim missing ARM64 magic"
    return shim


def make_daily_payload(src_payload: Path, dst_payload: Path, scratch: Path, vsync: int = 60) -> None:
    shutil.copyfile(src_payload, dst_payload)
    toml_copy = scratch / "unixnu.toml"
    subprocess.run(
        ["mcopy", "-i", str(dst_payload), "::EFI/UniXNU/unixnu.toml", str(toml_copy)],
        check=True,
    )
    text = toml_copy.read_text()
    lines = []
    for line in text.splitlines():
        if line.startswith('args = "'):
            val = line[len('args = "'):-1]
            tokens = [
                t
                for t in val.split()
                if t not in ("data-reset=1", "uefi-watchdog=1", "uefi-watchdog=0", "touch-poll=1")
                and not t.startswith("vsync=")
                and not t.startswith("vsync-fixed=")
                and not t.startswith("audio=")
                and not t.startswith("log=")
                and not t.startswith("platform-sleep=")
            ]
            tokens.extend(["audio=4", "log=0", "uefi-watchdog=0", "touch-poll=1", "platform-sleep=1", f"vsync={vsync}"])
            if vsync == 60:
                tokens.append("vsync-fixed=1")
            line = f'args = "{" ".join(tokens)}"'
        lines.append(line)
    toml_copy.write_text("\n".join(lines) + "\n")
    subprocess.run(
        ["mcopy", "-o", "-i", str(dst_payload), str(toml_copy), "::EFI/UniXNU/unixnu.toml"],
        check=True,
    )


def pack_v4_embedded(
    mkbootimg: Path,
    uefi_dir: Path,
    fd_bytes: bytes,
    packed_payload: bytes,
    out_path: Path,
    scratch: Path,
    os_version: str,
    os_patch_level: str,
) -> dict:
    assert packed_payload[:8] == b"UNXNFAT1", "Expected UNXNFAT1 packed payload"
    shim = compile_embedded_shim(uefi_dir, len(packed_payload), scratch)
    combined = shim + fd_bytes + packed_payload
    kernel_gz = gzip.compress(combined, mtime=0)
    kernel_path = scratch / f"{out_path.stem}.gz"
    kernel_path.write_bytes(kernel_gz)

    subprocess.run(
        [
            sys.executable,
            str(mkbootimg),
            "--header_version",
            "4",
            "--os_version",
            os_version,
            "--os_patch_level",
            os_patch_level,
            "--kernel",
            str(kernel_path),
            "-o",
            str(out_path),
        ],
        check=True,
    )

    data = out_path.read_bytes()
    assert data[:8] == b"ANDROID!", "Invalid ANDROID boot image magic"
    ksize, rsize, osver, hsize = struct.unpack_from("<4I", data, 8)
    ver = struct.unpack_from("<I", data, 40)[0]
    assert ver == 4 and hsize == V4_HEADER_SIZE and rsize == 0
    kernel_slice = data[V4_PAGE : V4_PAGE + ksize]
    decompressed = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(kernel_slice)
    assert decompressed == combined, "Decompressed embedded kernel stream mismatch"
    return {
        "file": str(out_path),
        "bytes": len(data),
        "sha256": sha256_bytes(data),
        "header_version": ver,
        "os_version_word": hex(osver),
        "kernel_bytes": ksize,
        "embed_bytes": len(packed_payload),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build embedded GKI v4 boot images for sheng CN HyperOS 3.")
    parser.add_argument("--work-dir", type=Path, required=True, help="Workspace directory containing UniXNU and uefi-sheng")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for v4 boot images")
    parser.add_argument("--profile", default="macos-27.3-26C5035r", help="macOS profile directory name")
    parser.add_argument("--fd", type=Path, default=None, help="Path to SILICIUM_UEFI.fd")
    parser.add_argument("--os-version", default="16.0.0", help="Android boot header os_version")
    parser.add_argument("--os-patch-level", default="2026-11", help="Android boot header os_patch_level")
    parser.add_argument("--vsync", type=int, default=60, help="Daily image refresh rate in Hz (default: 60 with vsync-fixed=1)")
    args = parser.parse_args()

    unixnu_dir = args.work_dir / "UniXNU"
    uefi_dir = args.work_dir / "uefi-sheng"
    boot_out = unixnu_dir / "out/sheng" / args.profile / "sheng_macos"
    fd_path = args.fd or (uefi_dir / "Build/shengPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd")
    mkbootimg = uefi_dir / "Resources/Scripts/mkbootimg.py"
    payload_init = boot_out / "payload/payload.img"

    sys.path.insert(0, str(unixnu_dir / "scripts"))
    from unixnu import ramdisk as ramdisk_codec

    fd_bytes = fd_path.read_bytes()
    assert len(fd_bytes) == FD_SIZE, f"Unexpected FD size: {len(fd_bytes):#x}"
    args.out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="sheng-v4-embed-") as tmp:
        scratch = Path(tmp)
        packed_init = scratch / "ramdisk-init.packed"
        ramdisk_codec.encode(payload_init, packed_init, uefi_dir, boot_out / "tree")

        payload_daily = scratch / "payload-daily.img"
        make_daily_payload(payload_init, payload_daily, scratch, vsync=args.vsync)
        packed_daily = scratch / "ramdisk-daily.packed"
        ramdisk_codec.encode(payload_daily, packed_daily, uefi_dir, boot_out / "tree")

        manifest = {
            "init": pack_v4_embedded(
                mkbootimg,
                uefi_dir,
                fd_bytes,
                packed_init.read_bytes(),
                args.out_dir / "macos_v4_init_fixed.img",
                scratch,
                args.os_version,
                args.os_patch_level,
            ),
            "daily": pack_v4_embedded(
                mkbootimg,
                uefi_dir,
                fd_bytes,
                packed_daily.read_bytes(),
                args.out_dir / "macos_v4_daily_fixed.img",
                scratch,
                args.os_version,
                args.os_patch_level,
            ),
        }

    (args.out_dir / "manifest-embedded-v4.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
