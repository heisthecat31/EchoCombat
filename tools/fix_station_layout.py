"""Equipment station: a short last row centred, and each column's grid moved up or down.

Runs on the station script `e0fdfda9a944e8ff` after fix_station_cells.py (which already
sends positionicon's end, 34396d3 newposition, through a cave that moves unused cells off
the canvas). This replaces that cave with one that also, for a cell in use:

* moves it by (mailbox +38h + type, signed) / 8 cell spacings along y;
* when it is in the last row and that row is short (count % 4), moves it along x by
  (4 - cells in that row) * (mailbox +3Bh + type, signed) / 2 cell spacings: 1 centres
  the row, 0 leaves it, -1 centres it the other way.

newposition is base (thread data +48h) + ((+5Ch) - 1, (+58h) - 1) * spacing, the spacing
being the float at [[[rdx]+68h]+90h] (rdx = r11 at the cave). Thread data (r10): +00 type
index, +04 cell index. VeilNet publishes the cell count at mailbox +14h + type and the
layout bytes above (runtime/src/combat/veilnet.cpp, STATION_LAYOUT); 0 everywhere leaves
the stock layout.

    python tools/fix_station_layout.py <station script asset> [--out <file>]
"""

from __future__ import annotations

import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fix_smoke import PE, rel32  # noqa: E402

POS_END = 0x1D272                     # fix_station_cells.py: jmp cave here
POS_BACK = POS_END + 11
CELLS = 0x14
Y_OFF = 0x38                          # +38h..+3Ah: per type, signed eighths of a cell
CENTRE = 0x3B                         # +3Bh..+3Dh: per type, signed: centre a short last row
FAR = struct.pack("<ff", 100000.0, 100000.0)
COLUMNS = 4
MARK = b"EVRLAYOUT1"


def cave_code(mailbox: int, at: int) -> bytes:
    c = bytearray()
    fix = []                                                   # (index of rel8, label)

    def j8(op: bytes, label: str):                            # as a near jump (rel32): the cave is long
        near = {0x77: b"\x0f\x87", 0x74: b"\x0f\x84", 0x7D: b"\x0f\x8d", 0x7C: b"\x0f\x8c", 0xEB: b"\xe9"}[op[0]]
        c.extend(near + b"\x00\x00\x00\x00")
        fix.append((len(c) - 4, label))

    labels = {}
    c += bytes.fromhex("488b842490000000")                     # mov rax, [rsp+90h] (the position)
    c += bytes.fromhex("418b0a")                               # mov ecx, [r10] (type)
    c += bytes.fromhex("83f902")                               # cmp ecx, 2
    j8(b"\x77", "done")                                        # ja done
    c += bytes.fromhex("654c8b042560000000")                   # mov r8, gs:[60h] (PEB)
    c += bytes.fromhex("4d8b4010")                             # mov r8, [r8+10h] (echovr.exe)
    c += bytes.fromhex("4d8d8408") + struct.pack("<I", mailbox)   # lea r8, [r8+rcx+mailbox]
    c += bytes.fromhex("410fb650") + bytes([CELLS])            # movzx edx, byte [r8+14h] (cells)
    c += bytes.fromhex("85d2")                                 # test edx, edx
    j8(b"\x74", "done")                                        # jz done: not published
    c += bytes.fromhex("458b4a04")                             # mov r9d, [r10+4] (cell)
    c += bytes.fromhex("4139d1")                               # cmp r9d, edx
    j8(b"\x7d", "far")                                         # jge far
    c += bytes.fromhex("498b0b")                               # mov rcx, [r11]
    c += bytes.fromhex("488b4968")                             # mov rcx, [rcx+68h]
    c += bytes.fromhex("f30f108990000000")                     # movss xmm1, [rcx+90h] (spacing)
    c += bytes.fromhex("410fbe40") + bytes([Y_OFF])            # movsx eax, byte [r8+38h]
    c += bytes.fromhex("f30f2ac0")                             # cvtsi2ss xmm0, eax
    c += bytes.fromhex("f30f59c1")                             # mulss xmm0, xmm1
    c += bytes.fromhex("b80000003e")                           # mov eax, 0.125
    c += bytes.fromhex("660f6ed0")                             # movd xmm2, eax
    c += bytes.fromhex("f30f59c2")                             # mulss xmm0, xmm2
    c += bytes.fromhex("f30f58842494000000")                   # addss xmm0, [rsp+94h]
    c += bytes.fromhex("f30f11842494000000")                   # movss [rsp+94h], xmm0
    c += bytes.fromhex("410fbe48") + bytes([CENTRE])           # movsx ecx, byte [r8+3Bh]
    c += bytes.fromhex("85c9")                                 # test ecx, ecx
    j8(b"\x74", "store")                                       # jz store
    c += bytes.fromhex("8d42ff")                               # lea eax, [rdx-1]
    c += bytes.fromhex("83e0fc")                               # and eax, ~3 (the last row's first cell)
    c += bytes.fromhex("4139c1")                               # cmp r9d, eax
    j8(b"\x7c", "store")                                       # jl store: not the last row
    c += bytes.fromhex("f7d8")                                 # neg eax
    c += bytes.fromhex("01d0")                                 # add eax, edx (cells in the last row)
    c += bytes.fromhex("ba") + struct.pack("<I", COLUMNS)      # mov edx, 4
    c += bytes.fromhex("29c2")                                 # sub edx, eax (missing cells)
    c += bytes.fromhex("0fafd1")                               # imul edx, ecx
    c += bytes.fromhex("f30f2ac2")                             # cvtsi2ss xmm0, edx
    c += bytes.fromhex("f30f59c1")                             # mulss xmm0, xmm1
    c += bytes.fromhex("b80000003f")                           # mov eax, 0.5
    c += bytes.fromhex("660f6ed0")                             # movd xmm2, eax
    c += bytes.fromhex("f30f59c2")                             # mulss xmm0, xmm2
    c += bytes.fromhex("f30f58842490000000")                   # addss xmm0, [rsp+90h]
    c += bytes.fromhex("f30f11842490000000")                   # movss [rsp+90h], xmm0
    labels["store"] = len(c)
    c += bytes.fromhex("488b842490000000")                     # mov rax, [rsp+90h]
    j8(b"\xeb", "done")                                        # jmp done
    labels["far"] = len(c)
    c += bytes.fromhex("48b8") + FAR                           # mov rax, far away
    labels["done"] = len(c)
    c += bytes.fromhex("488903")                               # mov [rbx], rax
    c += b"\xe9" + rel32(at + len(c) + 5, POS_BACK)
    for i, label in fix:
        struct.pack_into("<i", c, i, labels[label] - (i + 4))
    return bytes(c)


def patch(pe_bytes: bytes) -> tuple:
    pe = PE(pe_bytes)
    head = pe.read(POS_END, 5)
    if head[0] != 0xE9:
        raise ValueError("fix_station_cells.py's patch is not there: run it first")
    old = POS_END + 5 + struct.unpack("<i", head[1:])[0]
    if pe.read(old - len(MARK), len(MARK)) == MARK:
        return pe_bytes, "already patched"
    # the mailbox from fix_station_cells.py's cave: movzx edx, byte [rdx+rcx+mailbox+14h]
    body = pe.read(old, 64)
    k = body.find(bytes.fromhex("0fb6940a"))
    if k < 0:
        raise ValueError("unexpected fix_station_cells.py cave")
    mailbox = struct.unpack_from("<I", body, k + 4)[0] - CELLS
    _, _, vsize, va, _, _ = pe.section(b".text")
    start = (va + vsize + 15) & ~15
    at = start + len(MARK)
    code = cave_code(mailbox, at)
    pe.grow_text(at + len(code) - va)
    pe.write(start, MARK + code)
    pe.write(POS_END, b"\xe9" + rel32(POS_END + 5, at))
    return bytes(pe.d), f"layout cave at {at:#x} (mailbox {mailbox:#x}: +{Y_OFF:#x} y, +{CENTRE:#x} centre)"


def main(argv) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("asset")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    asset = open(args.asset, "rb").read()
    mz = asset.find(b"MZ")
    try:
        pe, what = patch(asset[mz:])
    except ValueError as e:
        sys.exit(str(e))
    open(args.out or args.asset, "wb").write(asset[:mz] + pe)
    print(what)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
