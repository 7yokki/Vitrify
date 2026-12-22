import subprocess
from pathlib import Path
import zlib

import pytest

from vitrify.backend.codegen import generate
from vitrify.frontend.parser import VitrifyParser

ROOT = Path(__file__).resolve().parents[1]


def test_static_array_bounds_error_has_source_line():
    source = "from vitrify import Array, u8\na: Array[u8, 4]\ndef f() -> u8:\n    return a[4]\n"
    with pytest.raises(Exception, match=r"bounds.py:4:.*out of bounds"):
        VitrifyParser("bounds.py").parse(source)
    source = source.replace("a[4]", "a[-1]")
    with pytest.raises(Exception, match="out of bounds"):
        VitrifyParser("negative.py").parse(source)


def test_dynamic_array_access_emits_trap_guard():
    source = "from vitrify import Array, u8, usize\na: Array[u8, 4]\ndef f(i: usize) -> u8:\n    return a[i]\n"
    c = generate(VitrifyParser("dynamic.py").parse(source), "dynamic.py")
    assert "if (_vitrify_idx >= 4) { __builtin_trap(); }" in c
    assert "a[_vitrify_idx]" in c


def test_nullable_pointer_must_be_narrowed_before_read():
    unsafe = "from vitrify import ptr, u32, volatile_read\ndef f() -> u32:\n    p: ptr[u32] = None\n    return volatile_read(p)\n"
    with pytest.raises(Exception, match=r"possibly-null pointer 'p'"):
        VitrifyParser("null.py").parse(unsafe)
    safe = unsafe.replace("    return volatile_read(p)", "    if p is not None:\n        return volatile_read(p)\n    return 0")
    c = generate(VitrifyParser("safe.py").parse(safe), "safe.py")
    assert "volatile uint32_t" in c


def test_comptime_crc_table_is_embedded_as_constant_c_array():
    source = ROOT / "examples/comptime_crc32.py"
    cpath = ROOT / "examples/comptime_crc32.c"
    tree = VitrifyParser(str(source)).parse_file(source)
    c = generate(tree, str(source), "x86_64")
    cpath.write_text(c)
    assert "static const uint32_t CRC_TABLE[256] = {" in c
    assert c.count("0x") >= 256
    assert "for (" not in c and "crc_table(" not in c and "crc32(" not in c
    assert "CRC_VALUE = 0x628e866f" in c
    assert zlib.crc32(b"Vitrify") == 0x628E866F


@pytest.mark.parametrize("target", ["x86_64", "riscv64"])
def test_comptime_crc_example_builds_and_qemu_prints_zlib_value(target):
    src = ROOT / "examples/comptime_crc32.py"
    elf = ROOT / f"examples/comptime_crc32.{target}.elf"
    subprocess.run(["vitrify", "build", str(src), "--target", target, "-o", str(elf)], cwd=ROOT, check=True, capture_output=True, text=True)
    result = subprocess.run(["timeout", "3s", "vitrify", "run", str(src), "--target", target], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 124
    output = result.stdout + result.stderr
    assert "CRC32(Vitrify) = 628e866f" in output
    assert int("628e866f", 16) == zlib.crc32(b"Vitrify")
