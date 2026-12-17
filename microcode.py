"""16-bit control words. Addresses 0 and 1 are shared by all instructions."""

from enum import IntEnum

from isa import MEMORY, Op


class Alu(IntEnum):
    PASS = 0
    IMM = 1
    ADD = 2
    SUB = 3
    MUL = 4
    MULH = 5
    DIV = 6
    REM = 7
    EQ = 8
    SLT = 9
    SLTU = 10
    ADDR = 11


ALU_MASK = 0x000F
PC_MASK = 0x0070
SEQ_MASK = 0xC000

PC_INC = 1 << 4
PC_JUMP = 2 << 4
PC_ZERO = 3 << 4
PC_REG = 4 << 4
IR_IN = 1 << 7
AR_IN = 1 << 8
REG_IN = 1 << 9
READ = 1 << 10
WRITE = 1 << 11
BYTE = 1 << 12
LINK = 1 << 13

FETCH = 0
NEXT = 1 << 14
DISPATCH = 2 << 14
STOP = 3 << 14


def entry(opcode: int) -> int:
    return 2 + 2 * opcode


def uses_alu(word: int) -> bool:
    if (word & PC_MASK) in (PC_ZERO, PC_REG) or word & AR_IN:
        return True
    return bool(word & REG_IN and not word & (READ | LINK))


def signals(word: int) -> str:
    names = []
    if uses_alu(word):
        names.append(Alu(word & ALU_MASK).name)
    pc = (word & PC_MASK) >> 4
    if pc:
        names.append(("", "PC+4", "JUMP", "BZ", "JR")[pc])
    for bit, name in (
        (IR_IN, "IR_IN"),
        (AR_IN, "AR_IN"),
        (REG_IN, "REG_IN"),
        (READ, "READ"),
        (WRITE, "WRITE"),
        (BYTE, "BYTE"),
        (LINK, "LINK"),
    ):
        if word & bit:
            names.append(name)
    names.append(("FETCH", "NEXT", "DISPATCH", "STOP")[word >> 14])
    return " ".join(names)


def build_rom() -> tuple[int, ...]:
    rom = [STOP] * (2 + 2 * 256)
    rom[0] = IR_IN | PC_INC | NEXT
    rom[1] = DISPATCH
    rom[entry(Op.HALT)] = STOP
    rom[entry(Op.LI)] = REG_IN | Alu.IMM
    for op in (Op.ADD, Op.SUB, Op.MUL, Op.MULH, Op.DIV, Op.REM, Op.EQ, Op.SLT, Op.SLTU):
        rom[entry(op)] = REG_IN | Alu[op.name]

    for op in MEMORY:
        rom[entry(op)] = AR_IN | Alu.ADDR | NEXT
    rom[entry(Op.LBU) + 1] = READ | BYTE | REG_IN
    rom[entry(Op.LW) + 1] = READ | REG_IN
    rom[entry(Op.SB) + 1] = WRITE | BYTE
    rom[entry(Op.SW) + 1] = WRITE
    rom[entry(Op.BZ)] = PC_ZERO | Alu.PASS
    rom[entry(Op.JMP)] = PC_JUMP
    rom[entry(Op.JAL)] = PC_JUMP | REG_IN | LINK
    rom[entry(Op.JR)] = PC_REG | Alu.PASS
    return tuple(rom)


ROM = build_rom()
