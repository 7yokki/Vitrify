import importlib
import subprocess
from pathlib import Path

import pytest

from vitrify.frontend.parser import VitrifyParser
from vitrify.frontend.types import VitrifySyntaxError

ROOT = Path(__file__).resolve().parents[1]


def test_runtime_symbols_import_and_apply_in_normal_python():
    runtime = importlib.import_module("vitrify")
    names = ("u8", "u16", "u32", "u64", "usize", "bool", "ptr", "Array", "packed", "align", "interrupt", "volatile_read", "volatile_write", "asm")
    assert all(hasattr(runtime, name) for name in names)
    @runtime.packed
    @runtime.align(16)
    @runtime.dataclass
    class Register:
        value: runtime.u32
    assert Register(value=7).value == 7
    @runtime.interrupt
    def handler():
        return None
    assert handler() is None
    assert runtime.ptr[runtime.u32].element == runtime.u32
    assert runtime.Array[runtime.u8, 4].length == 4


@pytest.mark.parametrize("source", [
    "@mystery\ndef f() -> u32:\n    return 0\n",
    "class Child(Base):\n    value: u32\n",
    "def f(x: u32) -> u32:\n    return x.method()\n",
    "def f(x: u32) -> u32:\n    return lambda: x\n",
])
def test_invalid_ast_constructs_raise_vitrify_syntax_error(source):
    with pytest.raises(VitrifySyntaxError):
        VitrifyParser("invalid.py").parse(source)


@pytest.mark.parametrize(("target", "machine"), [
    ("x86_64", "Advanced Micro Devices X86-64"),
    ("riscv64", "RISC-V"),
])
def test_build_baremetal_elf_for_each_architecture(target, machine, tmp_path):
    elf = tmp_path / f"hello.{target}.elf"
    source = ROOT / "examples" / "hello_kernel.py"
    subprocess.run(["vitrify", "build", str(source), "--target", target, "-o", str(elf)], check=True, capture_output=True, text=True)
    info = subprocess.run(["readelf", "-h", str(elf)], check=True, capture_output=True, text=True).stdout
    assert machine in info
    assert "EXEC (Executable file)" in info
    description = subprocess.run(["file", str(elf)], check=True, capture_output=True, text=True).stdout
    assert "statically linked" in description
    program_headers = subprocess.run(["readelf", "-l", str(elf)], check=True, capture_output=True, text=True).stdout
    assert "INTERP" not in program_headers
