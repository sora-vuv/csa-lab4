from pathlib import Path

import pytest

from isa import WORD, Image, Op, encode, mnemonic, read_image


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
