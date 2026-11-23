"""Parse Lisp forms and string literals."""

import re
from dataclasses import dataclass

TOKEN = re.compile(r'\s+|;[^\n]*|[()]|"(?:[^"\\\n]|\\.)*"|[^\s();"]+')
NAME = re.compile(r"[a-zA-Z_][a-zA-Z0-9_-]*")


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
