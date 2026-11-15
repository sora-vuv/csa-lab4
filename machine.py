"""Cycle-accurate model. An instruction runs through several calls to tick()."""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

import microcode as mc
from isa import INPUT, MASK, OUTPUT, RA, SIZE, SP, WORD, Image, mnemonic, offset, read_image, signed
from microcode import Alu


def alu(func: int, x: int, y: int, ir: int) -> int:
    if func == Alu.PASS:
        return x
    if func == Alu.IMM:
        return ir & 0xFFFF
    if func == Alu.ADDR:
        return (x + offset(ir)) & MASK
    if func == Alu.ADD:
        return (x + y) & MASK
    if func == Alu.SUB:
        return (x - y) & MASK
    if func == Alu.MUL:
        return (x * y) & MASK
    if func == Alu.MULH:
        return (signed(x) * signed(y) >> 32) & MASK
    if func in (Alu.DIV, Alu.REM):
        a, b = signed(x), signed(y)
        q = abs(a) // abs(b)
        if (a < 0) != (b < 0):
            q = -q
        return (q if func == Alu.DIV else a - b * q) & MASK
    if func == Alu.EQ:
        return int(x == y)
    if func == Alu.SLT:
        return int(signed(x) < signed(y))
    if func == Alu.SLTU:
        return int(x < y)
    raise ValueError("unknown ALU selector")


class DataPath:
    def __init__(self, data: bytes, stream: bytes) -> None:
        self.reg = [0] * 16
        self.reg[SP] = INPUT
        self.ar = 0
        self.ram = bytearray(SIZE)
        self.ram[: len(data)] = data
        self.floor = (len(data) + 3) & ~3
        self.stream = stream
        self.pos = 0
        self.output = bytearray()
        self.bus = ""

    def write_reg(self, reg: int, value: int) -> None:
        if reg == SP and (value < self.floor or value > INPUT or value % 4):
            raise MemoryError(f"invalid stack pointer 0x{value:08X}")
        if reg:
            self.reg[reg] = value

    def access(self, control: int, value: int) -> int | None:
        addr = self.ar
        store = control & mc.WRITE
        byte = control & mc.BYTE
        if addr >= INPUT:
            if addr == INPUT and byte and not store:
                if self.pos == len(self.stream):
                    self.bus = "IN EOF"
                    return None
                value = self.stream[self.pos]
                self.pos += 1
                self.bus = f"IN {value:02X}"
            elif addr == OUTPUT and byte and store:
                self.output.append(value & 255)
                self.bus = f"OUT {value & 255:02X}"
            else:
                raise MemoryError(f"invalid MMIO access 0x{addr:08X}")
            return value

        if not byte and addr % 4:
            raise MemoryError(f"unaligned word 0x{addr:04X}")
        if byte:
            if store:
                value &= 255
                self.ram[addr] = value
            else:
                value = self.ram[addr]
        elif store:
            WORD.pack_into(self.ram, addr, value)
        else:
            value = WORD.unpack_from(self.ram, addr)[0]
        self.bus = f"{'W' if store else 'R'}[{addr:04X}]={value:02X}"
        return value


class ControlUnit:
    def __init__(self, image: Image, stream: bytes = b"") -> None:
        self.dp = DataPath(image.data, stream)
        self.im = image.code.ljust(SIZE, b"\0")
        self.source = image.source
        self.pc = self.ir = self.mpc = 0
        self.ticks = self.instructions = 0
        self.reason = ""
        self.instr_pc = self.last_mpc = self.result = 0

    def tick(self) -> None:
        if self.reason:
            raise RuntimeError(f"stopped: {self.reason}")
        dp = self.dp
        self.last_mpc = self.mpc
        control = mc.ROM[self.mpc]
        ir = self.ir
        d = (ir >> 20) & 15
        x = dp.reg[(ir >> 16) & 15]
        y = dp.reg[d if control & mc.WRITE else (ir >> 12) & 15]
        self.result = alu(control & 15, x, y, ir)
        dp.bus = ""

        pc = self.pc
        pc_sel = control & 0x70
        if pc_sel == mc.PC_INC:
            pc = (pc + 4) & MASK
        elif pc_sel == mc.PC_JUMP:
            pc = ir & 0xFFFFFF
        elif pc_sel == mc.PC_ZERO and self.result == 0:
            pc = ir & 0xFFFF
        elif pc_sel == mc.PC_REG:
            pc = self.result

        seq = control & 0xC000
        if seq == mc.NEXT:
            self.mpc += 1
        elif seq == mc.DISPATCH:
            self.mpc = mc.entry(ir >> 24)
        elif seq == mc.STOP:
            self.reason = "HALT" if not ir else "ILLEGAL"
        else:
            self.mpc = 0

        self.ticks += 1
        if control & mc.IR_IN:
            if self.pc >= SIZE or self.pc % 4:
                raise MemoryError(f"invalid PC 0x{self.pc:08X}")
            self.instr_pc = self.pc
            self.ir = WORD.unpack_from(self.im, self.pc)[0]
        if control & mc.AR_IN:
            dp.ar = self.result
        writeback = self.result
        if control & (mc.READ | mc.WRITE):
            data = dp.access(control, y)
            if data is None:
                self.reason = "EOF"
                return
            writeback = data
        if control & mc.REG_IN:
            if control & mc.LINK:
                dp.write_reg(RA, self.pc)
            else:
                dp.write_reg(d, writeback)
        self.pc = pc
        if not self.mpc or self.reason == "HALT":
            self.instructions += 1

    def trace(self) -> str:
        index = self.instr_pc // 4
        src = self.source[index] if index < len(self.source) else "-"
        regs = " ".join(f"{x:08X}" for x in self.dp.reg)
        try:
            instruction = mnemonic(self.ir)
        except ValueError:
            instruction = "illegal"
        return (
            f"{self.ticks:06} u={self.last_mpc:03X}/{mc.ROM[self.last_mpc]:04X}->{self.mpc:03X}"
            f" pc={self.pc:04X} ir={self.ir:08X} @{self.instr_pc:04X} {instruction}"
            f" ar={self.dp.ar:04X} alu={self.result:08X} z={int(self.result == 0)}"
            f" r=[{regs}] {self.dp.bus or '-'} {self.reason or '-'} | {src}"
        )

    def run(self, limit: int | None = None, observe: Callable[[], None] | None = None) -> bytes:
        while not self.reason and (limit is None or self.ticks < limit):
            self.tick()
            if observe is not None:
                observe()
        if not self.reason:
            self.reason = "LIMIT"
        return bytes(self.dp.output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("input", type=Path)
    parser.add_argument("--limit", type=int, help="stop after this many ticks")
    logs = parser.add_mutually_exclusive_group()
    logs.add_argument("--log", type=Path)
    logs.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    cpu = ControlUnit(read_image(args.binary), args.input.read_bytes())
    log = args.log.open("w", encoding="utf-8", newline="\n") if args.log else sys.stderr

    def report() -> None:
        print(cpu.trace(), file=log)

    try:
        output = cpu.run(args.limit, None if args.quiet else report)
        sys.stdout.buffer.write(output)
        if not args.quiet or cpu.reason not in ("EOF", "HALT"):
            print(f"{cpu.reason} ticks={cpu.ticks} instructions={cpu.instructions}", file=log)
    finally:
        if args.log:
            log.close()
    if cpu.reason not in ("EOF", "HALT"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
