import subprocess
from pathlib import Path

import pytest

from vitrify.backend.codegen import generate
from vitrify.frontend.parser import VitrifyParser
from vitrify.frontend.types import Array, ptr, u8, u16, u32, u64, usize, bool, c_type, VitrifySyntaxError, VitrifyTypeError

ROOT = Path(__file__).resolve().parents[1]


def compile_c(source: str, tmp_path: Path):
    cfile = tmp_path / "test.c"
    cfile.write_text(source)
    subprocess.run(["gcc", "-std=c11", "-fsyntax-only", "-Wall", "-Wextra", "-Werror", str(cfile)], check=True, capture_output=True, text=True)


def test_type_mappings():
    assert [c_type(t) for t in (u8, u16, u32, u64, usize, bool)] == ["uint8_t", "uint16_t", "uint32_t", "uint64_t", "size_t", "bool"]
    assert c_type(ptr[u32]) == "uint32_t *"
    assert c_type(Array[u8, 8]) == "uint8_t[8]"


def test_translate_and_gcc_syntax(tmp_path):
    source = '''\ndef add(a: u32, b: u32) -> u32:\n    total: u32 = a + b\n    if total > 10:\n        total = total - 1\n    while total < 20:\n        total = total + 1\n    return total\n'''
    tree = VitrifyParser("sample.py").parse(source)
    c = generate(tree, "sample.py")
    assert "uint32_t add(uint32_t a, uint32_t b)" in c
    assert "while" in c and "if" in c
    compile_c(c, tmp_path)


def test_array_and_pointer_c_generation(tmp_path):
    source = '''\ndef first(p: ptr[u32]) -> u32:\n    values: Array[u8, 4]\n    return p[0] + values[0]\n'''
    c = generate(VitrifyParser("types.py").parse(source), "types.py")
    assert "uint32_t * p" in c
    assert "uint8_t values[4] = {0};" in c
    compile_c(c, tmp_path)


@pytest.mark.parametrize("bad, error_type, line", [
    ("def f() -> u32:\n    xs = []\n", VitrifyTypeError, 2),
    ("def f() -> u32:\n    xs: u32 = 0\n    xs.append(1)\n", VitrifySyntaxError, 3),
    ("def f() -> u32:\n    d = {1: 2}\n", VitrifyTypeError, 2),
    ("def f() -> u32:\n    try:\n        pass\n    except:\n        pass\n", VitrifySyntaxError, 2),
    ("def f() -> u32:\n    yield 1\n", VitrifySyntaxError, 2),
    ("def f(x) -> u32:\n    return 1\n", VitrifyTypeError, 1),
])
def test_dynamic_subset_rejected_with_location(bad, error_type, line):
    with pytest.raises(error_type) as err:
        VitrifyParser("bad_case.py").parse(bad)
    assert err.value.filename == "bad_case.py"
    assert err.value.lineno == line


def test_build_cli_creates_c(tmp_path):
    src = tmp_path / "hello.py"
    src.write_text("def answer() -> u32:\n    return 42\n")
    out = tmp_path / "hello.c"
    result = subprocess.run(["vitrify", "build", str(src), "-o", str(out)], check=True, capture_output=True, text=True)
    assert "Generated" in result.stdout
    assert out.exists()
    compile_c(out.read_text(), tmp_path)


def test_run_cli_executes_generated_program(tmp_path):
    src = tmp_path / "main.py"
    src.write_text("def main() -> u32:\n    return 0\n")
    subprocess.run(["vitrify", "run", str(src)], check=True, capture_output=True, text=True)
