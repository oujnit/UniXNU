#!/usr/bin/env python3
"""Compute verified .vroot hash tables and build a sparse delta userdata image."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

MIB = 1 << 20
BLOCK = 4096
RAW = 0xCAC1
DONT_CARE = 0xCAC3
MAX_RAW_BLOCKS = 4096


def main() -> None:
    parser = argparse.ArgumentParser(description="Build verified .vroot sparse delta image for userdata.")
    parser.add_argument("--root-img", type=Path, required=True, help="Path to userdata-root.img")
    parser.add_argument("--root-json", type=Path, required=True, help="Path to userdata-root.json")
    parser.add_argument("--policy-dir", type=Path, required=True, help="Path to signed policy directory containing OS/SystemOS/App")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for .vroot files and sparse delta image")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    pins = json.loads(args.root_json.read_text())
    cursor = pins["image_bytes"]
    assert cursor % MIB == 0, "image_bytes must be 1 MiB aligned"

    objects = []
    with args.root_img.open("rb") as f:
        for w in pins["windows"]:
            name = w["name"]
            off = w["offset"]
            size = w["size"]
            hdr = (args.policy_dir / name / "manifest.header.bin").read_bytes()
            magic = hdr[:8]
            ver, hdr_bytes = struct.unpack_from("<II", hdr, 8)
            blk_sz, img_bytes, blk_cnt = struct.unpack_from("<QQQ", hdr, 16)
            expected_table_sha = hdr[88:120]
            print(
                f"Policy {name}: magic={magic} ver={ver} hdr={hdr_bytes} "
                f"blk_sz={blk_sz} img_bytes={img_bytes} blk_cnt={blk_cnt}",
                flush=True,
            )
            assert img_bytes == size, f"{name}: size mismatch {img_bytes} != {size}"
            assert blk_cnt == (size + blk_sz - 1) // blk_sz, f"{name}: block_count mismatch"

            vroot_path = args.out_dir / f"{name}.vroot"
            table_sha = hashlib.sha256()
            f.seek(off)
            remaining = size
            chunk_bytes = 2048 * blk_sz
            with vroot_path.open("wb") as out:
                while remaining > 0:
                    want = min(chunk_bytes, remaining)
                    data = f.read(want)
                    assert len(data) == want
                    hashes = bytearray()
                    for pos in range(0, len(data), blk_sz):
                        hashes.extend(hashlib.sha256(data[pos : pos + blk_sz]).digest())
                    out.write(hashes)
                    table_sha.update(hashes)
                    remaining -= want

            got_sha = table_sha.digest()
            assert got_sha == expected_table_sha, (
                f"{name}: hash mismatch got={got_sha.hex()} expected={expected_table_sha.hex()}"
            )
            obj_size = vroot_path.stat().st_size
            print(f"  Verified {vroot_path.name}: {obj_size} bytes sha256={got_sha.hex()}", flush=True)
            objects.append((f"{name}.vroot", cursor, obj_size, vroot_path, got_sha))
            cursor += (obj_size + MIB - 1) // MIB * MIB

    total = cursor
    header = bytearray(BLOCK)
    header[0:8] = b"SHNGROOT"
    win_rows = [
        (w["name"], w["offset"], w["size"], bytes.fromhex(w["sha256"]), 512, 1)
        for w in pins["windows"]
    ]
    obj_rows = [(name, off, sz, sha, 4096, 3) for name, off, sz, _, sha in objects]
    rows = win_rows + obj_rows
    struct.pack_into("<IIQ", header, 8, 2, len(rows), total)
    for idx, (name, off, sz, digest, blk, flags) in enumerate(rows):
        struct.pack_into("<32sQQII32s40s", header, 24 + 128 * idx, name.encode(), off, sz, blk, flags, digest, bytes(40))
    header[4064:4096] = hashlib.sha256(bytes(header[:4064])).digest()

    simg_path = args.out_dir / "userdata-vroot-delta.simg"
    total_blocks = total // BLOCK
    state = {"chunks": 0, "blocks": 0}

    with simg_path.open("wb") as out:
        out.write(bytes(28))

        def emit_raw(data: bytes) -> None:
            assert len(data) % BLOCK == 0
            for pos in range(0, len(data), MAX_RAW_BLOCKS * BLOCK):
                piece = data[pos : pos + MAX_RAW_BLOCKS * BLOCK]
                nblk = len(piece) // BLOCK
                out.write(struct.pack("<HHII", RAW, 0, nblk, 12 + len(piece)))
                out.write(piece)
                state["chunks"] += 1
                state["blocks"] += nblk

        def emit_skip(nblk: int) -> None:
            if nblk <= 0:
                return
            out.write(struct.pack("<HHII", DONT_CARE, 0, nblk, 12))
            state["chunks"] += 1
            state["blocks"] += nblk

        emit_raw(bytes(header))
        emit_skip((pins["image_bytes"] // BLOCK) - 1)
        for _, off, _, path, _ in objects:
            assert state["blocks"] * BLOCK == off
            data = path.read_bytes()
            padded_len = ((len(data) + MIB - 1) // MIB) * MIB
            emit_raw(data + bytes(padded_len - len(data)))

        assert state["blocks"] == total_blocks
        out.seek(0)
        out.write(
            struct.pack("<IHHHHIIII", 0xED26FF3A, 1, 0, 28, 12, BLOCK, total_blocks, state["chunks"], 0)
        )

    print(
        f"Built sparse delta: {simg_path} "
        f"{simg_path.stat().st_size / 2**20:.1f} MiB, {state['chunks']} chunks",
        flush=True,
    )


if __name__ == "__main__":
    main()
