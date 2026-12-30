#!/usr/bin/env python3
"""Patch Mesa Lavapipe (vulkan.lvp.so) null-pointer dereferences triggered by HarmonyOS DDGR.

Root cause:
  When Huawei libddgr.z.so updates VK_DESCRIPTOR_TYPE_STORAGE_IMAGE /
  VK_DESCRIPTOR_TYPE_INPUT_ATTACHMENT descriptors with a VkImageView whose
  planes[0].iv.resource or planes[0].image_handle is NULL, Lavapipe crashes with
  SIGSEGV at:
    1) 0x6f130c (lp_jit_image_from_pipe: ldr x8, [x19, #440])
    2) 0x402ea8 (lvp_UpdateDescriptorSets: ldr x8, [x8])

Fix:
  1) Replace PT_NOTE (phdr 10) with an ascending RX PT_LOAD (vaddr=0x850000, file=0x810000).
  2) Redirect 0x402e74 -> stub1 at 0x850000: if iview, planes[0].iv.resource, or
     planes[0].image_handle is NULL, jump to Lavapipe's native null-descriptor
     handler at 0x402ebc (memset 0 + device->null_image_handle).
  3) Redirect 0x6f130c -> stub2 at 0x850020: return early if x19 (resource) is NULL.
  4) Ensure persist.rosen.disableddgr.enabled=0 in system/etc/param/graphic.para
     to stay on native DDGR (avoiding Skia's ~60 FD/sec memfd leak).
"""

import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

EXPECTED_ORIG_SHA256 = "40308e6fecd4438764b81c9a24e8f0606819c29adc70b541dbe815abc03d67b1"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def enc_b(src: int, dst: int) -> int:
    delta = dst - src
    assert delta % 4 == 0 and -(1 << 27) <= delta < (1 << 27), f"branch out of range: {delta:#x}"
    return 0x14000000 | ((delta >> 2) & 0x3FFFFFF)


def enc_cbz(reg: int, src: int, dst: int) -> int:
    delta = dst - src
    assert delta % 4 == 0 and -(1 << 20) <= delta < (1 << 20), f"cbz out of range: {delta:#x}"
    return 0xB4000000 | ((((delta >> 2) & 0x7FFFF) << 5) | reg)


def apply_patch(container: Path, force: bool = False) -> None:
    root = container / "root"
    lvp = root / "vendor/lib64/passthrough/vulkan.lvp.so"
    orig = root / "vendor/lib64/passthrough/vulkan.lvp.so.orig"

    if not lvp.is_file():
        sys.exit(f"[ERROR] vulkan.lvp.so not found at {lvp}")

    if not orig.is_file():
        shutil.copy2(lvp, orig)
        print(f"[INFO] Backed up original to {orig}")

    digest = sha256_file(orig)
    if digest != EXPECTED_ORIG_SHA256 and not force:
        sys.exit(
            f"[ERROR] Unexpected vulkan.lvp.so.orig SHA-256:\n"
            f"  got     : {digest}\n"
            f"  expected: {EXPECTED_ORIG_SHA256}\n"
            f"Pass --force only if you verified offsets 0x402e74 / 0x6f130c match."
        )

    b = bytearray(orig.read_bytes())

    assert b[:4] == b"\x7fELF" and b[4] == 2 and b[5] == 1, "Not ELF64 LE"
    e_phoff, _ = struct.unpack_from("<QQ", b, 32)
    e_phentsize, e_phnum = struct.unpack_from("<HH", b, 54)
    assert e_phoff == 64 and e_phentsize == 56 and e_phnum == 12, "Unexpected ELF phdr layout"

    ph10_off = e_phoff + 10 * 56
    ph11_off = e_phoff + 11 * 56
    ph10 = struct.unpack_from("<IIQQQQQQ", b, ph10_off)
    ph11 = struct.unpack_from("<IIQQQQQQ", b, ph11_off)
    assert ph10[0] == 4, f"phdr[10] expected PT_NOTE(4), got {ph10[0]}"
    assert ph11[0] == 1 and ph11[3] == 0x840000, f"phdr[11] unexpected: {ph11}"

    # Keep PT_LOAD strictly ascending in p_vaddr: move 0x840000 to slot 10, place 0x850000 (RX) in slot 11
    struct.pack_into("<IIQQQQQQ", b, ph10_off, *ph11)
    new_file_off = 0x810000
    new_vaddr = 0x850000
    new_size = 0x1000
    struct.pack_into(
        "<IIQQQQQQ",
        b,
        ph11_off,
        1,             # PT_LOAD
        5,             # PF_R | PF_X
        new_file_off,  # p_offset
        new_vaddr,     # p_vaddr
        new_vaddr,     # p_paddr
        new_size,      # p_filesz
        new_size,      # p_memsz
        0x10000,       # p_align
    )

    assert len(b) <= new_file_off, f"File larger than {new_file_off:#x}"
    b.extend(b"\x00" * (new_file_off + new_size - len(b)))

    # Patch 1: 0x402e74 (file 0x3fee74) -> b 0x850000
    orig_402e74 = struct.unpack_from("<I", b, 0x3FEE74)[0]
    assert orig_402e74 == 0xB4000248, f"Unexpected insn at 0x402e74: {orig_402e74:#x}"
    struct.pack_into("<I", b, 0x3FEE74, enc_b(0x402E74, 0x850000))

    stub1 = [
        enc_cbz(8, 0x850000, 0x850018),       # cbz x8, to_null (!iview)
        0xF9408109,                           # ldr x9, [x8, #0x100] (planes[0].iv.resource)
        enc_cbz(9, 0x850008, 0x850018),       # cbz x9, to_null
        0xF9409509,                           # ldr x9, [x8, #0x128] (planes[0].image_handle)
        enc_cbz(9, 0x850010, 0x850018),       # cbz x9, to_null
        enc_b(0x850014, 0x402E78),            # b 0x402e78 (normal path)
        enc_b(0x850018, 0x402EBC),            # to_null: b 0x402ebc (memset 0 + null_image_handle)
    ]
    for i, insn in enumerate(stub1):
        struct.pack_into("<I", b, new_file_off + i * 4, insn)

    # Patch 2: 0x6f130c (file 0x6ed30c) -> b 0x850020 (defense-in-depth for lp_jit_image_from_pipe)
    orig_6f130c = struct.unpack_from("<I", b, 0x6ED30C)[0]
    assert orig_6f130c == 0xF940DE68, f"Unexpected insn at 0x6f130c: {orig_6f130c:#x}"
    struct.pack_into("<I", b, 0x6ED30C, enc_b(0x6F130C, 0x850020))

    stub2 = [
        enc_cbz(19, 0x850020, 0x85002C),      # cbz x19, ret_early
        0xF940DE68,                           # ldr x8, [x19, #440]
        enc_b(0x850028, 0x6F1310),            # b 0x6f1310
        enc_b(0x85002C, 0x6F1314),            # ret_early: b 0x6f1314
    ]
    for i, insn in enumerate(stub2):
        struct.pack_into("<I", b, new_file_off + 0x20 + i * 4, insn)

    lvp.write_bytes(b)
    os.chmod(lvp, 0o755)
    print(f"[OK] Patched {lvp} cleanly.")

    # Ensure native DDGR is enabled in graphic.para
    gp = root / "system/etc/param/graphic.para"
    if gp.is_file():
        txt = gp.read_text("utf-8", errors="replace")
        new_txt = txt.replace(
            "persist.rosen.disableddgr.enabled=1",
            "persist.rosen.disableddgr.enabled=0",
        )
        if new_txt != txt:
            gp.write_text(new_txt, "utf-8")
            print(f"[OK] Restored persist.rosen.disableddgr.enabled=0 in {gp}")


def verify_patch(container: Path) -> None:
    lvp = container / "root/vendor/lib64/passthrough/vulkan.lvp.so"
    if not lvp.is_file():
        sys.exit(f"[ERROR] Missing {lvp}")
    for cmd in [
        ["readelf", "-l", "-W", str(lvp)],
        ["objdump", "-d", "--start-address=0x402e70", "--stop-address=0x402e80", str(lvp)],
        ["objdump", "-d", "--start-address=0x6f1308", "--stop-address=0x6f1318", str(lvp)],
    ]:
        if shutil.which(cmd[0]):
            subprocess.run(cmd, check=False)


def restore_patch(container: Path) -> None:
    root = container / "root"
    lvp = root / "vendor/lib64/passthrough/vulkan.lvp.so"
    orig = root / "vendor/lib64/passthrough/vulkan.lvp.so.orig"
    if not orig.is_file():
        sys.exit(f"[ERROR] Backup not found: {orig}")
    shutil.copy2(orig, lvp)
    print(f"[OK] Restored {lvp} from {orig}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Patch vulkan.lvp.so null-descriptor crash for HarmonyOS 7 DDGR")
    ap.add_argument("--container", default="/opt/padmony/container", help="Padmony container path")
    ap.add_argument("--verify", action="store_true", help="Disassemble patched instructions")
    ap.add_argument("--restore", action="store_true", help="Restore original vulkan.lvp.so.orig")
    ap.add_argument("--force", action="store_true", help="Skip SHA-256 check on vulkan.lvp.so.orig")
    args = ap.parse_args()

    container = Path(args.container)
    if args.restore:
        restore_patch(container)
    elif args.verify:
        verify_patch(container)
    else:
        apply_patch(container, force=args.force)


if __name__ == "__main__":
    main()
