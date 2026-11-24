from functools import cache
from pathlib import Path

import pytest

from isa import INPUT, SP, Image
from machine import ControlUnit
from translator import source_of, translate


@cache
def program(name: str) -> Image:
    return translate(source_of(Path("examples") / f"{name}.lisp"))


def execute(name: str, stdin: bytes, expected: bytes, rest: bytes = b"") -> None:
    cpu = ControlUnit(program(name), stdin)
    assert cpu.run(2_000_000) == expected
    assert cpu.reason == ("EOF" if name == "cat" else "HALT")
    assert stdin[cpu.dp.pos :] == rest
    if name != "cat":
        assert cpu.dp.reg[SP] == INPUT


def test_stream() -> None:
    execute("cat", b"", b"")
    data = bytes(range(256)) * 32
    execute("cat", data, data)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("(let ((x 3)) (+ (let ((x 4) (y x)) (+ x y)) x))", 10),
        ("(if 0 (read-byte) 3)", 3),
        ("(let ((x 0)) (+ (setq x 5) x))", 10),
        ("(+ 7 (loop (return (* 3 (loop (return 2))))))", 13),
        ("(+ 1 " * 20 + "2" + ")" * 20, 22),
        ("(let ((p (buffer 4))) (store32 p -1) (store8 (+ p 1) 0) (load32 p))", 0xFFFF00FF),
    ],
)
def test_expression(source: str, expected: int) -> None:
    cpu = ControlUnit(translate(source))
    cpu.run(10000)
    assert cpu.reason == "HALT"
    assert cpu.dp.reg[1] == expected
    assert cpu.dp.reg[SP] == INPUT


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ("(", "unclosed list"),
        (")", "unexpected"),
        ("()", "empty expression"),
        ('"oops', "bad token"),
        ("(setq y 1)", "unknown variable"),
        ("(return 1)", "return outside loop"),
        ("(missing 1)", "undefined function"),
        ("(+ 1)", "expected 2 operands"),
        ("(buffer -1)", "bad buffer size"),
    ],
)
def test_invalid_source(bad: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        translate(bad)
