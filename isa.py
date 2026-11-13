"""Instruction encoding and Harvard program images."""

from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from struct import Struct

SIZE = 1 << 16
MASK = 0xFFFFFFFF
INPUT, OUTPUT = 0xFFF8, 0xFFFC
FP, SP, RA = 13, 14, 15
WORD = Struct("<I")
HEADER = Struct("<4sII")


class Op(IntEnum):
    HALT = 0x00
    LI = 0x01
    ADD = 0x02
    SUB = 0x03
    MUL = 0x04
    MULH = 0x05
    DIV = 0x06
    REM = 0x07
    EQ = 0x08
    SLT = 0x09
    SLTU = 0x0A
    LBU = 0x10
    SB = 0x11
    LW = 0x12
    SW = 0x13
    BZ = 0x20
    JMP = 0x21
    JAL = 0x22
    JR = 0x23


MEMORY = (Op.LBU, Op.SB, Op.LW, Op.SW)
DIRECT = (Op.JMP, Op.JAL, Op.BZ)


def signed(word: int) -> int:
    return (word ^ 0x80000000) - 0x80000000


def offset(word: int) -> int:
    return ((word & 0xFFFF) ^ 0x8000) - 0x8000


def encode(op: Op, d: int = 0, a: int = 0, b: int = 0, *, imm: int = 0) -> int:
    if not all(0 <= reg < 16 for reg in (d, a, b)):
        raise ValueError("register out of range")
    if op in MEMORY:
        if b or not -32768 <= imm <= 32767:
            raise ValueError("invalid memory operand")
    elif op in DIRECT:
        if d or b or (a and op != Op.BZ) or not 0 <= imm < SIZE or imm % 4:
            raise ValueError("invalid instruction address")
    elif op == Op.LI:
        if a or b or not 0 <= imm < SIZE:
            raise ValueError("invalid constant")
    elif imm or (op == Op.HALT and (d or a or b)) or (op == Op.JR and (d or b)):
        raise ValueError("invalid operands")
    return op << 24 | d << 20 | a << 16 | b << 12 | (imm & 0xFFFF)


def mnemonic(word: int) -> str:
    op = Op(word >> 24)
    d, a, b = (word >> 20) & 15, (word >> 16) & 15, (word >> 12) & 15
    name = op.name.lower()
    if op in MEMORY:
        return f"{name} r{d}, {offset(word)}(r{a})"
    if op == Op.LI:
        return f"li r{d}, {word & 0xFFFF}"
    if op == Op.BZ:
        return f"bz r{a}, 0x{word & 0xFFFF:04X}"
    if op in (Op.JMP, Op.JAL):
        return f"{name} 0x{word & 0xFFFFFF:04X}"
    if op == Op.JR:
        return f"jr r{a}"
    if op == Op.HALT:
        return name
    return f"{name} r{d}, r{a}, r{b}"


@dataclass(frozen=True)
class Image:
    code: bytes
    data: bytes
    source: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.code or len(self.code) % 4 or len(self.code) > SIZE or len(self.data) > INPUT:
            raise ValueError("invalid section size")
        if self.source and len(self.source) != len(self.code) // 4:
            raise ValueError("source map length does not match code")

    def binary(self) -> bytes:
        return HEADER.pack(b"L4H1", len(self.code), len(self.data)) + self.code + self.data

    def listing(self) -> str:
        return "".join(
            f"{i * 4:04X} - {word:08X} - {mnemonic(word)}\n"
            for i, (word,) in enumerate(WORD.iter_unpack(self.code))
        )

    def write(self, path: Path) -> None:
        path.write_bytes(self.binary())
        Path(f"{path}.lst").write_text(self.listing(), encoding="utf-8", newline="\n")
        Path(f"{path}.map").write_text("".join(s + "\n" for s in self.source), encoding="utf-8", newline="\n")


def read_image(path: Path) -> Image:
    raw = path.read_bytes()
    if len(raw) < HEADER.size:
        raise ValueError("missing header")
    tag, code_size, data_size = HEADER.unpack_from(raw)
    end = HEADER.size + code_size
    if tag != b"L4H1" or end + data_size != len(raw):
        raise ValueError("invalid binary image")
    debug = Path(f"{path}.map")
    lines = tuple(debug.read_text(encoding="utf-8").splitlines()) if debug.exists() else ()
    return Image(raw[HEADER.size : end], raw[end:], lines)
