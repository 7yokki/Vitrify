import subprocess
from pathlib import Path

from vitrify.backend.codegen import generate
from vitrify.frontend.parser import VitrifyParser


def compile_c(source: str, out: Path):
    cfile = out.with_suffix(".c")
    obj = out.with_suffix(".o")
    cfile.write_text(source)
    subprocess.run(["gcc", "-std=c11", "-g", "-c", "-Wall", "-Wextra", "-Werror", str(cfile), "-o", str(obj)], check=True, capture_output=True, text=True)
    return obj


def test_packed_and_align_struct_attributes():
    source = '''\n@packed\n@align(16)\n@dataclass\nclass Device:\n    flag: u8\n    value: u32\n'''
    c = generate(VitrifyParser("device.py").parse(source), "device.py")
    assert "__attribute__((packed, aligned(16)))" in c
    assert "uint8_t flag;" in c and "uint32_t value;" in c


def test_interrupt_decorator_maps_to_gcc_attribute():
    source = "@interrupt\ndef irq(frame: ptr[u64]) -> void:\n    pass\n"
    c = generate(VitrifyParser("irq.py").parse(source), "irq.py")
    assert "void __attribute__((interrupt)) irq(uint64_t * frame)" in c


def test_volatile_and_asm_primitives():
    source = '''\ndef touch(reg: ptr[u32]) -> u32:\n    volatile_write(reg, 0x20)\n    value: u32 = volatile_read(reg)\n    asm("nop")\n    return value\n'''
    c = generate(VitrifyParser("mmio.py").parse(source), "mmio.py")
    assert "(*(volatile uint32_t *)(reg) = 32);" in c
    assert "(*(volatile uint32_t *)(reg))" in c
    assert '__asm__ volatile("nop");' in c


def test_line_directives_track_python_statement_lines_and_dwarf(tmp_path):
    pyfile = tmp_path / "mapped.py"
    source = "def f(reg: ptr[u32]) -> u32:\n    value: u32 = volatile_read(reg)\n    return value\n"
    tree = VitrifyParser(str(pyfile)).parse(source)
    c = generate(tree, str(pyfile))
    assert f'#line 2 "{pyfile}"' in c
    assert f'#line 3 "{pyfile}"' in c
    obj = compile_c(c, tmp_path / "mapped")
    result = subprocess.run(["readelf", "--debug-dump=decodedline", str(obj)], check=True, capture_output=True, text=True)
    assert "mapped.py" in result.stdout
    line_rows = [line.strip() for line in result.stdout.splitlines() if line.strip().startswith(("mapped.py", "mapped.c")) and not line.strip().endswith(":")]
    assert line_rows and all(line.startswith("mapped.py") for line in line_rows)
    assert "2" in result.stdout and "3" in result.stdout


def test_mmio_demo_compiles_with_debug_info(tmp_path):
    root = Path(__file__).resolve().parents[1]
    src = root / "examples" / "mmio_demo.py"
    tree = VitrifyParser(str(src)).parse_file(src)
    c = generate(tree, str(src))
    assert "__attribute__((packed, aligned(16)))" in c
    assert "volatile uint32_t" in c
    assert '__asm__ volatile("nop")' in c
    obj = compile_c(c, tmp_path / "mmio_demo")
    lines = subprocess.run(["readelf", "--debug-dump=decodedline", str(obj)], check=True, capture_output=True, text=True).stdout
    line_rows = [line.strip() for line in lines.splitlines() if line.strip().startswith(("mmio_demo.py", "mmio_demo.c")) and not line.strip().endswith(":")]
    assert line_rows and all(line.startswith("mmio_demo.py") for line in line_rows)
