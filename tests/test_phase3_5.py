import importlib
import subprocess
from pathlib import Path

import pytest

from vitrify.backend.codegen import generate
from vitrify.frontend.parser import VitrifyParser

ROOT = Path(__file__).resolve().parents[1]


def test_runtime_imports_include_casts_and_hardware_primitives():
    api = importlib.import_module("vitrify")
    for name in ("fn_ptr", "cast", "addr_to_ptr", "inb", "outb", "lidt", "csrw", "csrr"):
        assert hasattr(api, name)
    assert api.cast(api.u32, 123) == 123
    assert api.addr_to_ptr(api.u8, 0xB8000).element == api.u8


def test_core_features_translates_requested_python_constructs():
    py = ROOT / "examples" / "core_features.py"
    tree = VitrifyParser(str(py)).parse_file(py)
    c = generate(tree, str(py))
    assert '((uint8_t *)"Vitrify")' in c
    assert "vitrify_strlen((const char *)(message))" in c
    assert "while ((message[index] != 0))" in c
    assert "static uint64_t id_table[256] = {0};" in c
    assert "((uint8_t *)(uintptr_t)(0x10000000))" in c
    assert "((uint8_t *)(uintptr_t)(0xb8000))" in c
    assert "mask |= (1 << 3);" in c and "mask &= (~2);" in c
    assert "mask += 1;" in c and "mask -= 1;" in c
    assert "cast" not in c
    assert "static uintptr_t handler_address = ((uintptr_t)(interrupt_entry));" in c
    assert "interrupt_entry" in c and "__attribute__((interrupt))" in c


@pytest.mark.parametrize(("target", "machine"), [
    ("x86_64", "Advanced Micro Devices X86-64"),
    ("riscv64", "RISC-V"),
])
def test_core_features_links_to_baremetal_elf_for_both_targets(target, machine, tmp_path):
    src = ROOT / "examples" / "core_features.py"
    elf = tmp_path / f"core.{target}.elf"
    subprocess.run(["vitrify", "build", str(src), "--target", target, "-o", str(elf)], check=True, capture_output=True, text=True)
    result = subprocess.run(["readelf", "-h", str(elf)], check=True, capture_output=True, text=True).stdout
    assert machine in result
    assert "EXEC (Executable file)" in result


def test_x86_port_io_lidt_intrinsics_compile(tmp_path):
    src = tmp_path / "ports.py"
    src.write_text('''from vitrify import addr_to_ptr, inb, outb, lidt, ptr, u8, u32\n\ndef ports() -> u32:\n    port: u32 = 0x3f8\n    value: u8 = inb(port)\n    outb(port, value)\n    descriptor: ptr[u8] = addr_to_ptr(u8, 0x1000)\n    lidt(descriptor)\n    return 0\n\ndef main() -> u32:\n    return 0\n''')
    elf = tmp_path / "ports.elf"
    subprocess.run(["vitrify", "build", str(src), "--target", "x86_64", "-o", str(elf)], check=True, capture_output=True, text=True)
    c = src.with_suffix(".c").read_text()
    assert '"inb %1, %0"' in c and '"outb %0, %1"' in c and '"lidt (%0)"' in c


def test_riscv_csr_intrinsics_compile(tmp_path):
    src = tmp_path / "csr.py"
    src.write_text('''from vitrify import csrr, csrw, usize\n\ndef write_vector(value: usize) -> void:\n    csrw("mtvec", value)\n\ndef read_status() -> usize:\n    return csrr("mstatus")\n\ndef main() -> u32:\n    return 0\n''')
    elf = tmp_path / "csr.elf"
    subprocess.run(["vitrify", "build", str(src), "--target", "riscv64", "-o", str(elf)], check=True, capture_output=True, text=True)
    c = src.with_suffix(".c").read_text()
    assert '"csrw mtvec, %0"' in c and '"csrr %0, mstatus"' in c


@pytest.mark.parametrize("target", ["x86_64", "riscv64"])
def test_extended_asm_operands_compile_for_both_targets(target, tmp_path):
    src = tmp_path / f"asm_{target}.py"
    src.write_text('''from vitrify import u32\n\ndef barrier(value: u32) -> u32:\n    result: u32 = value\n    asm("nop", outputs=[("+r", result)], inputs=[("r", value)], clobbers=["memory"])\n    return result\n\ndef main() -> u32:\n    return 0\n''')
    elf = tmp_path / f"asm_{target}.elf"
    subprocess.run(["vitrify", "build", str(src), "--target", target, "-o", str(elf)], check=True, capture_output=True, text=True)
    c = src.with_suffix(".c").read_text()
    assert '__asm__ volatile("nop" : "+r"(result) : "r"(value) : "memory")' in c


def test_compound_assignments_reject_untyped_target():
    with pytest.raises(Exception, match="compound assignment"):
        VitrifyParser("bad.py").parse("def f() -> u32:\n    x |= 1\n    return 0\n")
