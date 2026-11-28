"""Each fixture contains the entire translation and a selection of CPU cycles."""

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
import yaml

from isa import Image, read_image
from machine import ControlUnit
from translator import source_of, translate

EXAMPLES = Path("examples")
GOLDEN = Path("golden")


def dump_hex(data: bytes) -> str:
    return "".join(f"{i:04X}  {data[i : i + 32].hex(' ', -4)}\n" for i in range(0, len(data), 32))


def changed_ram(cpu: ControlUnit, image: Image) -> str:
    before = image.data.ljust(len(cpu.dp.ram), b"\0")
    ram = cpu.dp.ram
    return "".join(
        f"{i:04X}  {ram[i : i + 16].hex(' ', -4)}\n"
        for i in range(0, len(ram), 16)
        if ram[i : i + 16] != before[i : i + 16]
    )


def snapshot(name: str, stdin: str, windows: list[list[int]], target: Path) -> dict[str, object]:
    source = source_of(EXAMPLES / f"{name}.lisp")
    translate(source).write(target)
    image = read_image(target)
    cpu = ControlUnit(image, stdin.encode("ascii"))
    log: list[str] = []
    last = 0

    def select() -> None:
        nonlocal last
        tick = cpu.ticks
        if (
            cpu.reason
            or cpu.dp.bus.startswith(("IN ", "OUT "))
            or any(lo <= tick <= hi for lo, hi in windows)
        ):
            if tick > last + 1:
                log.append(f"... skipped {last + 1}-{tick - 1}")
            log.append(cpu.trace())
            last = tick

    output = cpu.run(1_000_000, select)
    assert cpu.reason in ("HALT", "EOF")
    return {
        "source": source,
        "stdin": stdin,
        "stdout": output.decode("ascii"),
        "remaining": cpu.dp.stream[cpu.dp.pos :].decode("ascii"),
        "stop": cpu.reason,
        "instructions": cpu.instructions,
        "ticks": cpu.ticks,
        "listing": Path(f"{target}.lst").read_text(encoding="utf-8"),
        "binary": dump_hex(target.read_bytes()),
        "data": dump_hex(image.data),
        "changed_ram": changed_ram(cpu, image),
        "windows": windows,
        "log": "\n".join(log) + "\n",
    }


@pytest.mark.parametrize(
    "example", sorted(p for p in EXAMPLES.glob("*.lisp") if p.name != "io.lisp"), ids=lambda p: p.stem
)
def test_golden(example: Path, tmp_path: Path) -> None:
    name = example.stem
    expected = yaml.safe_load((GOLDEN / f"{name}.yml").read_text(encoding="utf-8"))
    if expected["stdin"]:
        assert example.with_suffix(".in").read_bytes() == expected["stdin"].encode("ascii")
    actual = snapshot(name, expected["stdin"], expected["windows"], tmp_path / "program.bin")
    assert actual == expected


def update() -> None:
    def string(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
        return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|" if "\n" in value else None)

    yaml.SafeDumper.add_representer(str, string)
    with TemporaryDirectory() as tmp:
        for path in sorted(GOLDEN.glob("*.yml")):
            old = yaml.safe_load(path.read_text(encoding="utf-8"))
            actual = snapshot(path.stem, old["stdin"], old["windows"], Path(tmp) / "program.bin")
            text = yaml.safe_dump(actual, sort_keys=False, width=110)
            path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    update()
