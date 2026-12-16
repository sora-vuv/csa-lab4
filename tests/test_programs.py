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


@pytest.mark.parametrize(
    ("stdin", "expected"),
    [
        ("2 2 10 3 5", "1024 243"),
        ("3 5 0 0 5 10 2", "1 0 100"),
        ("1 7 1", "7"),
        ("4 2 3 3 4 5 0 10 1", "8 81 1 10"),
        ("2 -2 3 -2 4", "-8 16"),
        ("1 5 -1", "-1"),
        ("0", "-1"),
        ("-3", "-1"),
        ("2 2 3 5 -1", "-1"),
        ("2 2 3 2 31", "-858993460"),
        ("1 0 0", "1"),
        ("3 -2 31 2147483647 1 -2147483648 1", "-2147483648 2147483647 -2147483648"),
        ("2 -1 3 -858993460 1", "-1 -858993460"),
        ("1 -2147483648 2", "-858993460"),
        ("1 46341 2", "-858993460"),
        ("2 -1 2147483647 1 2000000000", "-1 1"),
        ("1025", "-858993460"),
    ],
)
def test_powers(stdin: str, expected: str) -> None:
    execute("power_many", (stdin + "\n").encode(), (expected + "\n").encode())


def test_power_stops_at_count_and_first_error() -> None:
    execute("power_many", b"1 3 2 7 7\n", b"9\n", b"7 7\n")
    execute("power_many", b"2 2 40 3 40\n", b"-858993460\n", b"3 40\n")


@pytest.mark.parametrize(
    ("pattern", "text", "expected"),
    [
        ("a*c", "abc", 1),
        ("a?c", "abc", 1),
        ("a?c", "abbc", 0),
        ("*.txt", "file.txt", 1),
        ("", "", 1),
        ("", "abc", 0),
        ("*", "", 1),
        ("*a", "bbb", 0),
        ("*.txt", "file.txtx", 0),
        ("a*b*c", "axxbyyc", 1),
        ("a*a*a", "aaaaaaaaaa", 1),
        ("a*c", "ac", 1),
        ("?", "", 0),
        ("**?*", "x", 1),
        ("[a]", "a", 0),
        ("a b", "a b", 1),
        ("?a", "Aa", 1),
        ("?" * 31, "a" * 31, 1),
        ("*a" * 11 + "z", "a" * 26, 0),
    ],
)
def test_glob(pattern: str, text: str, expected: int) -> None:
    execute("glob_match", f"{pattern}\n{text}\n".encode(), f"{expected}\n".encode())


def test_line_limits() -> None:
    execute("glob_match", b"abc\nabc\nNext line", b"1\n", b"Next line")
    execute("glob_match", b"A" * 32 + b"\nabc\n", b"-858993460\n", b"\nabc\n")
    execute("glob_match", b"a*\n" + b"B" * 32 + b"\n", b"-858993460\n", b"\n")
    prompt = b"What is your name?\n"
    for name in (b"", b"Alice", b"A" * 63):
        execute("hello_user_name", name + b"\n", prompt + b"Hello, " + name + b"!\n")
    execute("hello_user_name", b"A" * 64 + b"\n", prompt + b"Name too long\n", b"\n")


def test_line_endings() -> None:
    name = b"A" * 63
    execute("hello_user_name", name + b"\r\n", b"What is your name?\nHello, " + name + b"!\n")
    execute("glob_match", b"?" * 31 + b"\r\n" + b"a" * 31 + b"\r\nrest", b"1\n", b"rest")
    execute("glob_match", b"a?b\na\rb\r\n", b"1\n")
    execute("cat", b"\r\n\0\r", b"\r\n\0\r")


@pytest.mark.parametrize(
    "values", [[], [1], [-2, -1, 1, 3], [5, 4, 3, 2, 1], [4, -3, 4, 1, -2147483648, 2147483647]]
)
def test_sort(values: list[int]) -> None:
    stdin = " ".join(map(str, [*values, 0])) + "\n"
    execute("sort", stdin.encode(), (" ".join(map(str, sorted(values))) + "\n").encode())


def test_array_capacity() -> None:
    execute("sort", b"1 " * 255 + b"0\n", b"1 " * 254 + b"1\n")
    execute("sort", b"1 " * 256 + b"0\n", b"Array too long\n", b"0\n")


@pytest.mark.parametrize(
    ("numbers", "result"),
    [
        (b"1 -1 2 1\n", b"4 0\n"),
        (b"1 3 2 7\n", b"3 10\n"),
        (b"-1 -1 0 1\n", b"0 0\n"),
        (b"0 2147483647 0 1\n", b"0 -2147483648\n"),
    ],
)
def test_add64(numbers: bytes, result: bytes) -> None:
    execute("add64", numbers, result)


def test_stream() -> None:
    execute("cat", b"", b"")
    data = bytes(range(256)) * 32
    execute("cat", data, data)
    execute("hello", b"", b"Hello, world!\n")
    execute("expressions", b"", b"T 2 10 13\n")
    execute("fib", b"6\n", b"8\n")


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("(let ((x 3)) (+ (let ((x 4) (y x)) (+ x y)) x))", 10),
        ("(if 0 (read-byte) 3)", 3),
        ("(let ((x 0)) (+ (setq x 5) x))", 10),
        ("(defun g (a b) (+ a b)) (+ 5 (loop (g 2 (return 6))))", 11),
        ("(+ 7 (loop (return (* 3 (loop (return 2))))))", 13),
        ("(defun g (x) (+ x 3)) (+ (g 2) (* (g 3) (g 4)))", 47),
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
