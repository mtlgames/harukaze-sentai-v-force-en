"""TAK\\0 bytecode script parser and relocating rebuilder for Harukaze Sentai V-Force (PS1).

Format verified against disassembly at 0x8001E2A8..0x8001E4A8 (interpreter), 0x80053B20 (78-entry opcode table),
and 0x8001DC38/DFBC/DE00/E078 (all 16 jump/call opcodes).
"""
from __future__ import annotations

from dataclasses import dataclass
import struct
from typing import Mapping

TAK_MAGIC = b"TAK\x00"
TAK_HEADER_SIZE = 0x208
TAK_MAX_SIZE = 0x4000  # fixed RAM decomp slot size (docs/re/discs-and-memory.md)
TAK_MAX_INSN_LEN = 255  # u8 instruction length field

STRING_OPS = frozenset((0x1C, 0x1F, 0x4B))
CROSS_SCRIPT_OPS = frozenset((0x04, 0x05))


def local_target_arg_indices(op: int, int_argc: int) -> tuple[int, ...]:
    """Return which integer-argument indices hold a local jump/call target (<0x100 = event ID, >=0x100 = byte offset)."""
    if op in (0x02, 0x03):
        return (0,)
    if op in (0x09, 0x0A, 0x0B, 0x0C):
        return (1,)
    if op in (0x14, 0x15, 0x16, 0x17, 0x18, 0x19):
        return (2,)
    if op == 0x1F:
        return tuple(range(int_argc))
    if op == 0x4B:
        return tuple(range(1, int_argc))
    return ()


@dataclass
class TakArg:
    is_var: bool
    is_byte: bool
    value: int


@dataclass
class TakInsn:
    offset: int
    op: int
    raw_flags_byte: int  # byte2 (top 3 bits + argc in low 5 bits) for op != 0
    args: list[TakArg]
    str_offset: int | None = None
    string_bytes: bytes | None = None  # without NUL terminator


@dataclass
class TakScript:
    event_count: int
    entry_offsets: list[int]  # length 256
    insns: list[TakInsn]

    def string_insns(self) -> list[TakInsn]:
        return [ins for ins in self.insns if ins.op in STRING_OPS]


def parse(data: bytes) -> TakScript:
    """Parse a decompressed TAK\\0 script with strict structural validation."""
    if len(data) < TAK_HEADER_SIZE or data[:4] != TAK_MAGIC:
        raise ValueError(f"invalid TAK header: {data[:8]!r}")
    total_size, event_count = struct.unpack_from("<HH", data, 4)
    if total_size != len(data):
        raise ValueError(f"TAK total_size mismatch: header={total_size}, len={len(data)}")
    entry_offsets = list(struct.unpack_from("<256H", data, 8))

    insns: list[TakInsn] = []
    pos = TAK_HEADER_SIZE
    while pos < total_size:
        op = data[pos]
        if op == 0x00:
            insns.append(TakInsn(offset=pos, op=0x00, raw_flags_byte=0, args=[]))
            pos += 1
            continue
        if pos + 3 > total_size:
            raise ValueError(f"truncated TAK instruction at 0x{pos:X}")
        ln = data[pos + 1]
        if ln < 3 or pos + ln > total_size:
            raise ValueError(f"invalid TAK instruction length {ln} at 0x{pos:X} (op=0x{op:02X})")
        flags_byte = data[pos + 2]
        argc = flags_byte & 0x1F
        mb = (argc + 7) // 8
        vmask = data[pos + 3 : pos + 3 + mb]
        bmask = data[pos + 3 + mb : pos + 3 + 2 * mb]
        p = pos + 3 + 2 * mb

        is_str = op in STRING_OPS
        int_argc = argc - 1 if is_str else argc
        args: list[TakArg] = []
        for a in range(int_argc):
            bit = 0x80 >> (a & 7)
            is_var = bool(vmask[a >> 3] & bit)
            is_byte = bool(bmask[a >> 3] & bit)
            if is_byte:
                val = data[p]
                p += 1
            else:
                val = struct.unpack_from("<H", data, p)[0]
                p += 2
            args.append(TakArg(is_var=is_var, is_byte=is_byte, value=val))

        str_offset: int | None = None
        string_bytes: bytes | None = None
        if is_str:
            str_offset = p
            nul = data.find(0, p, pos + ln)
            if nul < 0:
                raise ValueError(f"unterminated TAK string at 0x{pos:X} (op=0x{op:02X})")
            if nul + 1 != pos + ln:
                raise ValueError(f"trailing bytes after TAK string NUL at 0x{pos:X}: {data[nul + 1 : pos + ln].hex()}")
            string_bytes = data[p:nul]
        elif p != pos + ln:
            raise ValueError(f"TAK argument length mismatch at 0x{pos:X} (op=0x{op:02X}): parsed to 0x{p:X}, end 0x{pos + ln:X}")

        insns.append(
            TakInsn(
                offset=pos,
                op=op,
                raw_flags_byte=flags_byte,
                args=args,
                str_offset=str_offset,
                string_bytes=string_bytes,
            )
        )
        pos += ln

    # Verify every non-zero entry offset and every local direct-offset jump target lands on an instruction start
    starts = {ins.offset for ins in insns}
    for ev_id, ev_off in enumerate(entry_offsets):
        if ev_off != 0 and ev_off not in starts:
            raise ValueError(f"entry_offsets[{ev_id}] = 0x{ev_off:X} is not an instruction boundary")
    for ins in insns:
        for ai in local_target_arg_indices(ins.op, len(ins.args)):
            arg = ins.args[ai]
            if not arg.is_var and arg.value >= 0x100 and arg.value not in starts:
                raise ValueError(f"jump at 0x{ins.offset:X} (op=0x{ins.op:02X}) arg {ai} -> 0x{arg.value:X} not an instruction start")
        if ins.op in CROSS_SCRIPT_OPS:
            if not ins.args[1].is_var and ins.args[1].value >= 0x100:
                raise ValueError(f"cross-script jump at 0x{ins.offset:X} uses direct offset 0x{ins.args[1].value:X}")

    return TakScript(event_count=event_count, entry_offsets=entry_offsets, insns=insns)


def _encode_insn(ins: TakInsn, str_bytes: bytes | None, target_map: Mapping[int, int] | None = None) -> bytes:
    """Serialize one TAK instruction, updating direct jump targets via target_map if provided."""
    if ins.op == 0x00:
        return b"\x00"

    argc = ins.raw_flags_byte & 0x1F
    mb = (argc + 7) // 8
    vmask = bytearray(mb)
    bmask = bytearray(mb)
    target_idxs = set(local_target_arg_indices(ins.op, len(ins.args)))
    arg_payload = bytearray()

    for a, arg in enumerate(ins.args):
        bit = 0x80 >> (a & 7)
        val = arg.value
        if target_map is not None and a in target_idxs and not arg.is_var and val >= 0x100:
            val = target_map[val]
        is_byte = arg.is_byte and (val <= 0xFF)
        if arg.is_var:
            vmask[a >> 3] |= bit
        if is_byte:
            bmask[a >> 3] |= bit
            arg_payload.append(val)
        else:
            arg_payload.extend(struct.pack("<H", val))

    body = bytearray()
    body.append(ins.op)
    body.append(0)  # placeholder for len
    body.append(ins.raw_flags_byte)
    body.extend(vmask)
    body.extend(bmask)
    body.extend(arg_payload)
    if ins.op in STRING_OPS:
        assert str_bytes is not None
        if b"\x00" in str_bytes:
            raise ValueError(f"embedded NUL in TAK string for insn at 0x{ins.offset:X}")
        body.extend(str_bytes)
        body.append(0)

    if len(body) > TAK_MAX_INSN_LEN:
        raise ValueError(
            f"TAK instruction at 0x{ins.offset:X} (op=0x{ins.op:02X}) encoded to {len(body)} bytes (> {TAK_MAX_INSN_LEN} max)"
        )
    body[1] = len(body)
    return bytes(body)


def rebuild(script: TakScript, string_overrides: Mapping[int, bytes] | None = None) -> bytes:
    """Rebuild a TAK\\0 script, relocating entry_offsets and all local jump targets when string lengths change.

    string_overrides maps original instruction offset -> replacement string bytes (without trailing NUL).
    When string_overrides is None or empty, the output is byte-identical to the original script.
    """
    overrides = string_overrides or {}

    # Pass 1: compute new offsets (iterate until stable in case a byte-sized jump arg ever widens to u16;
    # direct offsets are always >= 0x208 > 0xFF so they are already 2 bytes, making 2 passes exact).
    offset_map: dict[int, int] = {ins.offset: ins.offset for ins in script.insns}
    for _ in range(3):
        new_map: dict[int, int] = {}
        pos = TAK_HEADER_SIZE
        for ins in script.insns:
            new_map[ins.offset] = pos
            sbytes = overrides.get(ins.offset, ins.string_bytes) if ins.op in STRING_OPS else None
            pos += len(_encode_insn(ins, sbytes, offset_map))
        if new_map == offset_map:
            break
        offset_map = new_map

    # Pass 2: serialize final bytecode and header
    stream = bytearray()
    for ins in script.insns:
        sbytes = overrides.get(ins.offset, ins.string_bytes) if ins.op in STRING_OPS else None
        stream.extend(_encode_insn(ins, sbytes, offset_map))

    total_size = TAK_HEADER_SIZE + len(stream)
    if total_size > TAK_MAX_SIZE:
        raise ValueError(f"rebuilt TAK size {total_size} exceeds 0x{TAK_MAX_SIZE:X}-byte RAM decomp slot")

    new_entries = [offset_map[o] if o != 0 else 0 for o in script.entry_offsets]
    header = bytearray(TAK_HEADER_SIZE)
    header[:4] = TAK_MAGIC
    struct.pack_into("<HH", header, 4, total_size, script.event_count)
    struct.pack_into("<256H", header, 8, *new_entries)
    return bytes(header) + bytes(stream)
