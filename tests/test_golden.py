"""Golden tests of the Lisp translator and processor."""

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
import yaml

from isa import Image, Op, read_image
from machine import ControlUnit
from microcode import uses_alu
from translator import source_of, translate

EXAMPLES = Path("examples")
GOLDEN = Path("golden")


def dump_hex(data: bytes) -> str:
    lines = []
    i = 0
    while i < len(data):
        block = data[i : i + 32]
        # Keep the length and address of zero-initialized buffers.
        if block == bytes(32):
            end = i + 32
            while data[end : end + 32] == bytes(32):
                end += 32
            lines.append(f"{i:04X}  00 x {end - i}\n")
            i = end
        else:
            lines.append(f"{i:04X}  {block.hex(' ', -4)}\n")
            i += len(block)
    return "".join(lines)


def changed_ram(cpu: ControlUnit, image: Image) -> str:
    before = image.data.ljust(len(cpu.dp.ram), b"\0")
    ram = cpu.dp.ram
    return "".join(
        f"{i:04X}  {ram[i : i + 32].hex(' ', -4)}\n"
        for i in range(0, len(ram), 32)
        if ram[i : i + 32] != before[i : i + 32]
    )


def trace_line(cpu: ControlUnit, previous: dict[str, int]) -> str:
    fields = [f"{cpu.ticks:04} u={cpu.last_mpc:03X}/{cpu.control:04X}->{cpu.mpc:03X}"]
    if not previous or cpu.last_mpc == 0:
        position = cpu.source[cpu.instr_pc // 4].split()[0]
        fields.append(f"@{cpu.instr_pc:04X} {Op(cpu.ir >> 24).name} L{position}")

    state = {"pc": cpu.pc, "ar": cpu.dp.ar}
    state.update({f"r{i}": value for i, value in enumerate(cpu.dp.reg)})
    for name, value in state.items():
        if value != previous.get(name, 0 if name.startswith("r") else None):
            fields.append(f"{name}={value:X}")
    previous.update(state)
    if uses_alu(cpu.control):
        fields.append(f"alu={cpu.result:X} z={int(cpu.result == 0)}")
    fields.extend([cpu.dp.bus, cpu.reason])
    return " ".join(filter(None, fields))


def snapshot(name: str, stdin: str, windows: list[list[int]], target: Path) -> dict[str, object]:
    source = source_of(EXAMPLES / f"{name}.lisp")
    translate(source).write(target)
    image = read_image(target)
    cpu = ControlUnit(image, stdin.encode("ascii"))
    log: list[str] = []
    previous: dict[str, int] = {}

    def select() -> None:
        io = cpu.dp.bus.startswith(("IN ", "OUT "))
        if cpu.reason or io or any(lo <= cpu.ticks <= hi for lo, hi in windows):
            log.append(trace_line(cpu, previous))
        else:
            # The next sample must be readable without the omitted ticks.
            previous.clear()

    output = cpu.run(1_000_000, select)
    assert cpu.reason in ("HALT", "EOF")
    return {
        "in_source": source,
        "in_stdin": stdin,
        "in_windows": windows,
        "out_code": target.read_bytes(),
        "out_code_hex": Path(f"{target}.lst").read_text(encoding="utf-8"),
        "out_data": dump_hex(image.data),
        "out_changed_ram": changed_ram(cpu, image),
        "out_stdout": output.decode("ascii"),
        "out_remaining": cpu.dp.stream[cpu.dp.pos :].decode("ascii"),
        "out_stop": cpu.reason,
        "out_instructions": cpu.instructions,
        "out_ticks": cpu.ticks,
        "out_log": "\n".join(log) + "\n",
    }


@pytest.mark.parametrize(
    "example", sorted(p for p in EXAMPLES.glob("*.lisp") if p.name != "io.lisp"), ids=lambda p: p.stem
)
def test_golden(example: Path, tmp_path: Path) -> None:
    name = example.stem
    expected = yaml.safe_load((GOLDEN / f"{name}.yml").read_text(encoding="utf-8"))
    if expected["in_stdin"]:
        assert example.with_suffix(".in").read_bytes() == expected["in_stdin"].encode("ascii")
    actual = snapshot(name, expected["in_stdin"], expected["in_windows"], tmp_path / "program.bin")
    assert actual == expected


class GoldenDumper(yaml.SafeDumper):
    def represent_str(self, value: str) -> yaml.ScalarNode:
        return self.represent_scalar("tag:yaml.org,2002:str", value, style="|" if "\n" in value else None)

    def represent_windows(self, value: list[object]) -> yaml.SequenceNode:
        return self.represent_sequence("tag:yaml.org,2002:seq", value, flow_style=True)


GoldenDumper.add_representer(str, GoldenDumper.represent_str)
GoldenDumper.add_representer(list, GoldenDumper.represent_windows)


def update() -> None:
    with TemporaryDirectory() as tmp:
        for path in sorted(GOLDEN.glob("*.yml")):
            old = yaml.safe_load(path.read_text(encoding="utf-8"))
            actual = snapshot(path.stem, old["in_stdin"], old["in_windows"], Path(tmp) / "program.bin")
            for key in ("out_stdout", "out_remaining", "out_stop"):
                if old[key] != actual[key]:
                    raise ValueError(f"{path.name}: unexpected change in {key}")
            text = yaml.dump(actual, Dumper=GoldenDumper, sort_keys=False, width=110)
            path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    update()
