import sys
from pathlib import Path

import pytest

import machine
import microcode as mc
import translator
from isa import INPUT, MASK, MEMORY, OUTPUT, RA, SP, WORD, Image, Op, encode, mnemonic, read_image
from machine import ControlUnit


def cpu_with(*code: int, stdin: bytes = b"") -> ControlUnit:
    return ControlUnit(Image(b"".join(WORD.pack(w) for w in code), bytes(8)), stdin)


def test_binary_layout(tmp_path: Path) -> None:
    raw = bytes.fromhex("4c344831 08000000 04000000 00301202 00000000 61626300")
    path = tmp_path / "app.bin"
    image = Image(WORD.pack(encode(Op.ADD, 1, 2, 3)) + bytes(4), b"abc\0")
    image.write(path)
    assert path.read_bytes() == raw
    assert read_image(path) == image
    assert image.listing() == "0000 - 02123000 - add r1, r2, r3\n0004 - 00000000 - halt\n"
    assert mnemonic(encode(Op.LW, 3, 14, imm=-32768)) == "lw r3, -32768(r14)"
    assert encode(Op.SW, 15, 14, imm=32767) == 0x13FE7FFF
    path.write_bytes(raw[:-1])
    with pytest.raises(ValueError, match="binary"):
        read_image(path)


@pytest.mark.parametrize("op", list(Op), ids=lambda op: op.name)
def test_instruction_cycles(op: Op) -> None:
    if op in MEMORY:
        word = encode(op, 3, 2, imm=-4)
    elif op in (Op.HALT, Op.LI, Op.JAL, Op.JMP, Op.JR, Op.BZ):
        word = encode(op)
    else:
        word = encode(op, 3, 1, 2)
    cpu = cpu_with(word)
    cpu.dp.reg[1:3] = [11, 4]
    cycles = 4 if op in MEMORY else 3
    seen = []
    for _ in range(cycles):
        seen.append(cpu.mpc)
        cpu.tick()
    expected = [0, 1, 2 + 2 * int(op)]
    if op in MEMORY:
        expected.append(expected[-1] + 1)
    assert seen == expected
    assert cpu.instructions == 1
    assert cpu.mpc == 0 or cpu.reason == "HALT"
    if op == Op.JAL:
        assert cpu.dp.reg[RA] == 4
        assert cpu.pc == 0


def test_bus_and_pause() -> None:
    code = (
        encode(Op.LI, 2, imm=INPUT),
        encode(Op.LBU, 1, 2),
        encode(Op.LI, 2, imm=OUTPUT),
        encode(Op.SB, 1, 2),
        0,
    )
    cpu = cpu_with(*code, stdin=b"AB")
    for _ in range(6):
        cpu.tick()
    assert cpu.dp.ar == INPUT
    assert cpu.dp.pos == 0
    assert "ar=FFF8" in cpu.trace()
    assert cpu.dp.pos == 0
    cpu.tick()
    assert cpu.dp.pos == 1
    assert cpu.dp.reg[1] == 65
    assert cpu.run(100) == b"A"
    expected = cpu_with(*code, stdin=b"AB")
    expected.run(100)
    assert cpu.trace() == expected.trace()
    assert cpu.dp.ram == expected.dp.ram
    assert cpu.dp.pos == expected.dp.pos
    assert cpu.ticks == 17


def test_separate_memories_and_r0() -> None:
    cpu = cpu_with(encode(Op.LI, 0, imm=42), encode(Op.LI, 1, imm=42), encode(Op.SW, 1), encode(Op.LW, 3), 0)
    first = cpu.im[:4]
    cpu.run(100)
    assert cpu.dp.ram[:4] == b"*\0\0\0"
    assert cpu.im[:4] == first
    assert cpu.dp.reg[3] == 42
    assert cpu.dp.reg[0] == 0


@pytest.mark.parametrize(("x", "pc"), [(0, 12), (4, 4)])
def test_branch(x: int, pc: int) -> None:
    cpu = cpu_with(encode(Op.BZ, a=1, imm=12))
    cpu.dp.reg[1] = x
    cpu.run(3)
    assert cpu.reason == "LIMIT"
    assert cpu.pc == pc


def test_rom_controls_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    rom = list(mc.ROM)
    rom[mc.entry(Op.ADD)] = mc.REG_IN | mc.Alu.SUB
    monkeypatch.setattr(mc, "ROM", tuple(rom))
    cpu = cpu_with(encode(Op.ADD, 3, 1, 2), 0)
    cpu.dp.reg[1:3] = [15, 16]
    cpu.run(10)
    assert cpu.dp.reg[3] == MASK


def test_invalid_access() -> None:
    with pytest.raises(MemoryError, match="stack"):
        cpu_with(encode(Op.LI, SP, imm=4)).run(10)
    with pytest.raises(MemoryError, match="unaligned"):
        cpu_with(encode(Op.LW, 1, imm=1)).run(10)
    with pytest.raises(MemoryError, match="MMIO"):
        cpu_with(encode(Op.LI, 2, imm=INPUT), encode(Op.SB, 1, 2)).run(10)
    bad = cpu_with(0xFF000000)
    bad.run(10)
    assert bad.reason == "ILLEGAL"


def test_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    binary = tmp_path / "hello.bin"
    log = tmp_path / "cpu.log"
    stdin = tmp_path / "empty"
    stdin.write_bytes(b"")
    monkeypatch.setattr(sys, "argv", ["translator.py", "examples/hello.lisp", str(binary)])
    translator.main()
    monkeypatch.setattr(sys, "argv", ["machine.py", str(binary), str(stdin), "--log", str(log)])
    machine.main()
    assert capsysbinary.readouterr().out == b"Hello, world!\n"
    trace = log.read_text(encoding="utf-8")
    assert "OUT 48" in trace
    assert '(puts "Hello, world!' in trace
    summary = trace.splitlines()[-1]
    assert summary.startswith("HALT ticks=")
    assert int(summary.split()[1].split("=")[1]) == trace.count(" u=")
