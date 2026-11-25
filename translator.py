"""Translate a small Lisp into 32-bit load/store instructions."""

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

from isa import FP, INPUT, MASK, OUTPUT, RA, SIZE, SP, WORD, Image, Op, encode

TOKEN = re.compile(r'\s+|;[^\n]*|[()]|"(?:[^"\\\n]|\\.)*"|[^\s();"]+')
NAME = re.compile(r"[a-zA-Z_][a-zA-Z0-9_-]*")
BINARY = {
    "+": Op.ADD,
    "-": Op.SUB,
    "*": Op.MUL,
    "mulh": Op.MULH,
    "/": Op.DIV,
    "%": Op.REM,
    "=": Op.EQ,
    "<": Op.SLT,
    "u<": Op.SLTU,
    "store8": Op.SB,
    "store32": Op.SW,
}
SPECIAL = {
    "let",
    "setq",
    "if",
    "loop",
    "return",
    "progn",
    "buffer",
    "read-byte",
    "write-byte",
    "load8",
    "load32",
    "defun",
}


@dataclass(frozen=True)
class Form:
    text: str
    at: str
    items: tuple["Form", ...] = ()

    def name(self) -> str:
        if not NAME.fullmatch(self.text):
            raise ValueError(f"expected a name at {self.at}")
        return self.text


def parse(source: str) -> list[Form]:
    forms: list[Form] = []
    stack: list[tuple[list[Form], str]] = []
    for line_no, line in enumerate(source.splitlines(), 1):
        pos = 0
        while pos < len(line):
            match = TOKEN.match(line, pos)
            if not match:
                raise ValueError(f"bad token at {line_no}:{pos + 1}")
            text = match.group()
            at = f"{line_no}:{pos + 1} {line.strip()}"
            pos = match.end()
            if text.startswith(";") or text.isspace():
                continue
            if text == "(":
                stack.append((forms, at))
                forms = []
            elif text == ")":
                if not stack:
                    raise ValueError(f"unexpected ) at {at}")
                inner = tuple(forms)
                forms, start = stack.pop()
                forms.append(Form("(", start, inner))
            else:
                forms.append(Form(text, at))
    if stack:
        raise ValueError(f"unclosed list at {stack[-1][1]}")
    return forms


def literal(text: str) -> bytes:
    escapes = {"n": 10, "r": 13, "t": 9, "0": 0, '"': 34, "\\": 92}
    chars = iter(text[1:-1])
    data = bytearray()
    for char in chars:
        if char == "\\":
            esc = next(chars)
            if esc not in escapes:
                raise ValueError(f"unknown escape: {esc}")
            data.append(escapes[esc])
        else:
            data.extend(char.encode("ascii"))
    data.append(0)
    return bytes(data)


def require(node: Form, count: int) -> None:
    if len(node.items) != count + 1:
        raise ValueError(f"expected {count} operands at {node.at}")


class Compiler:
    def __init__(self) -> None:
        self.code: list[int] = []
        self.debug: list[str] = []
        self.data = bytearray(4)
        self.functions: dict[str, tuple[tuple[str, ...], tuple[Form, ...]]] = {}
        self.calls: list[tuple[int, str]] = []
        self.locals: dict[str, int] = {}
        self.loops: list[tuple[int, list[int]]] = []
        self.slots = 0

    @property
    def pc(self) -> int:
        return 4 * len(self.code)

    def emit(self, node: Form, op: Op, d: int = 0, a: int = 0, b: int = 0, *, imm: int = 0) -> int:
        self.debug.append(node.at)
        self.code.append(encode(op, d, a, b, imm=imm))
        return len(self.code) - 1

    def patch(self, index: int, target: int) -> None:
        if target >= SIZE:
            raise ValueError("address out of range")
        self.code[index] |= target

    def alloc(self, value: bytes, align: int = 1) -> int:
        self.data.extend(bytes(-len(self.data) % align))
        addr = len(self.data)
        if addr + len(value) > INPUT:
            raise ValueError("static data exceeds RAM")
        self.data.extend(value)
        return addr

    def slot(self) -> int:
        self.slots += 1
        return -4 * self.slots

    def compile(self, program: list[Form]) -> Image:
        main: list[Form] = []
        for node in program:
            if not node.items or node.items[0].text != "defun":
                main.append(node)
                continue
            if len(node.items) < 4 or node.items[2].text != "(":
                raise ValueError(f"bad defun at {node.at}")
            name = node.items[1].name()
            params = tuple(p.name() for p in node.items[2].items)
            if name in self.functions or name in SPECIAL or name in BINARY or len(set(params)) != len(params):
                raise ValueError(f"duplicate or reserved name at {node.at}")
            self.functions[name] = params, node.items[3:]

        if not main:
            raise ValueError("missing main expression")
        self.emit(main[0], Op.JAL, imm=8)
        self.emit(main[-1], Op.HALT)
        self.function((), tuple(main))
        # Calls discovered while compiling a function may add more functions.
        addresses: dict[str, int] = {}
        i = 0
        while i < len(self.calls):
            index, name = self.calls[i]
            if name not in addresses:
                addresses[name] = self.pc
                self.function(*self.functions[name])
            self.patch(index, addresses[name])
            i += 1
        code = b"".join(WORD.pack(word) for word in self.code)
        return Image(code, bytes(self.data), tuple(self.debug))

    def function(self, params: tuple[str, ...], body: tuple[Form, ...]) -> None:
        self.locals = {name: 8 + 4 * i for i, name in enumerate(params)}
        self.slots = 0
        start, end = body[0], body[-1]
        self.emit(start, Op.LI, 12, imm=8)
        self.emit(start, Op.SUB, SP, SP, 12)
        self.emit(start, Op.SW, FP, SP)
        self.emit(start, Op.SW, RA, SP, imm=4)
        self.emit(start, Op.ADD, FP, SP, 0)
        reserve = self.emit(start, Op.LI, 12)
        self.emit(start, Op.SUB, SP, SP, 12)
        self.sequence(body, 2)
        self.patch(reserve, 4 * self.slots)
        self.emit(end, Op.ADD, 1, 2, 0)
        self.emit(end, Op.ADD, SP, FP, 0)
        self.emit(end, Op.LW, FP, SP)
        self.emit(end, Op.LW, RA, SP, imm=4)
        self.emit(end, Op.LI, 12, imm=8)
        self.emit(end, Op.ADD, SP, SP, 12)
        self.emit(end, Op.JR, a=RA)

    def sequence(self, nodes: tuple[Form, ...], dst: int) -> None:
        if not nodes:
            raise ValueError("empty body")
        for node in nodes:
            self.expr(node, dst)

    def atom(self, node: Form, dst: int) -> None:
        token = node.text
        if token in self.locals:
            self.emit(node, Op.LW, dst, FP, imm=self.locals[token])
        elif token.startswith('"'):
            self.emit(node, Op.LI, dst, imm=self.alloc(literal(token)))
        elif re.fullmatch(r"-?[0-9]+", token):
            value = int(token)
            if not -(1 << 31) <= value <= MASK:
                raise ValueError(f"literal out of range at {node.at}")
            if 0 <= value < SIZE:
                self.emit(node, Op.LI, dst, imm=value)
            else:
                addr = self.alloc(WORD.pack(value & MASK), 4)
                self.emit(node, Op.LI, dst, imm=addr)
                self.emit(node, Op.LW, dst, dst)
        else:
            raise ValueError(f"unbound variable at {node.at}")

    def binary(self, node: Form, op: Op, dst: int) -> None:
        require(node, 2)
        self.expr(node.items[1], dst)
        left, right = dst, dst + 1
        if dst == 10:
            saved = self.slot()
            self.emit(node, Op.SW, dst, FP, imm=saved)
            self.expr(node.items[2], dst)
            self.emit(node, Op.LW, 11, FP, imm=saved)
            left, right = 11, dst
        else:
            self.expr(node.items[2], right)
        if op in (Op.SB, Op.SW):
            self.emit(node, op, right, left)
            if dst != right:
                self.emit(node, Op.ADD, dst, right, 0)
        else:
            self.emit(node, op, dst, left, right)

    def call(self, node: Form, name: str, dst: int) -> None:
        if name not in self.functions:
            raise ValueError(f"undefined function {name} at {node.at}")
        args = node.items[1:]
        require(node, len(self.functions[name][0]))
        # Slots keep SP stable if return exits a loop in the middle of an argument.
        live = [(reg, self.slot()) for reg in range(2, dst)]
        for reg, slot in live:
            self.emit(node, Op.SW, reg, FP, imm=slot)
        slots = []
        for arg in args:
            self.expr(arg, dst)
            slots.append(self.slot())
            self.emit(arg, Op.SW, dst, FP, imm=slots[-1])
        if args:
            self.emit(node, Op.LI, 12, imm=4 * len(args))
            self.emit(node, Op.SUB, SP, SP, 12)
            for i, slot in enumerate(slots):
                self.emit(node, Op.LW, 11, FP, imm=slot)
                self.emit(node, Op.SW, 11, SP, imm=i * 4)
        self.calls.append((self.emit(node, Op.JAL), name))
        if args:
            self.emit(node, Op.LI, 12, imm=4 * len(args))
            self.emit(node, Op.ADD, SP, SP, 12)
        for reg, slot in live:
            self.emit(node, Op.LW, reg, FP, imm=slot)
        self.emit(node, Op.ADD, dst, 1, 0)

    def binding(self, node: Form, dst: int) -> None:
        if len(node.items) < 3 or node.items[1].text != "(":
            raise ValueError(f"bad let at {node.at}")
        local: dict[str, int] = {}
        for pair in node.items[1].items:
            if len(pair.items) != 2:
                raise ValueError(f"bad binding at {pair.at}")
            name = pair.items[0].name()
            if name in local:
                raise ValueError(f"duplicate binding at {pair.at}")
            self.expr(pair.items[1], dst)
            local[name] = self.slot()
            self.emit(pair, Op.SW, dst, FP, imm=local[name])
        outer = self.locals
        self.locals = outer | local
        self.sequence(node.items[2:], dst)
        self.locals = outer

    def expr(self, node: Form, dst: int) -> None:
        if node.text != "(":
            self.atom(node, dst)
            return
        if not node.items:
            raise ValueError(f"empty expression at {node.at}")
        name = node.items[0].text
        args = node.items[1:]
        if name in BINARY:
            self.binary(node, BINARY[name], dst)
        elif name == "let":
            self.binding(node, dst)
        elif name == "setq":
            require(node, 2)
            var = args[0].name()
            if var not in self.locals:
                raise ValueError(f"unknown variable {var} at {node.at}")
            self.expr(args[1], dst)
            self.emit(node, Op.SW, dst, FP, imm=self.locals[var])
        elif name == "progn":
            self.sequence(args, dst)
        elif name == "if":
            if len(args) not in (2, 3):
                raise ValueError(f"invalid if at {node.at}")
            self.expr(args[0], dst)
            skip = self.emit(node, Op.BZ, a=dst)
            self.expr(args[1], dst)
            done = self.emit(node, Op.JMP)
            self.patch(skip, self.pc)
            if len(args) == 3:
                self.expr(args[2], dst)
            else:
                self.emit(node, Op.LI, dst)
            self.patch(done, self.pc)
        elif name == "loop":
            start = self.pc
            self.loops.append((dst, []))
            self.sequence(args, dst)
            self.emit(node, Op.JMP, imm=start)
            for branch in self.loops.pop()[1]:
                self.patch(branch, self.pc)
        elif name == "return":
            require(node, 1)
            if not self.loops:
                raise ValueError(f"return outside loop at {node.at}")
            dest, exits = self.loops[-1]
            self.expr(args[0], dest)
            exits.append(self.emit(node, Op.JMP))
        elif name == "buffer":
            require(node, 1)
            size = int(args[0].text)
            if not 0 < size <= INPUT:
                raise ValueError(f"bad buffer size at {node.at}")
            self.emit(node, Op.LI, dst, imm=self.alloc(bytes(size), 4))
        elif name == "read-byte":
            require(node, 0)
            self.emit(node, Op.LI, 11, imm=INPUT)
            self.emit(node, Op.LBU, dst, 11)
        elif name == "write-byte":
            require(node, 1)
            self.expr(args[0], dst)
            self.emit(node, Op.LI, 11, imm=OUTPUT)
            self.emit(node, Op.SB, dst, 11)
        elif name in ("load8", "load32"):
            require(node, 1)
            self.expr(args[0], dst)
            self.emit(node, Op.LBU if name == "load8" else Op.LW, dst, dst)
        else:
            self.call(node, name, dst)


def source_of(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    if source.startswith('(include "io.lisp")\n'):
        library = path.with_name("io.lisp").read_text(encoding="utf-8")
        return source.partition("\n")[2] + "\n" + library
    return source


def translate(source: str) -> Image:
    return Compiler().compile(parse(source))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    translate(source_of(args.source)).write(args.binary)


if __name__ == "__main__":
    main()
