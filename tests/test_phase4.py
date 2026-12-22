import importlib
import subprocess
from pathlib import Path

import pytest

from vitrify.backend.codegen import generate
from vitrify.frontend.parser import VitrifyParser

ROOT = Path(__file__).resolve().parents[1]


def test_sdk_imports_are_explicitly_resolved_and_unknown_modules_rejected():
    source = "from vitrify.sdk.console import print\n\ndef main() -> int:\n    print('hello')\n    return 0\n"
    tree = VitrifyParser("console.py").parse(source)
    with pytest.raises(Exception, match="only direct imports"):
        VitrifyParser("bad.py").parse("from vitrify.sdk.unknown import surprise\n")
    assert "vitrify_sdk_print" in generate(tree, "console.py", "x86_64")


@pytest.mark.parametrize(("target", "needle"), [
    ("x86_64", "0x3f8"),
    ("riscv64", "0x10000000"),
])
def test_console_codegen_is_target_specific(target, needle):
    source = "from vitrify.sdk.console import print\n\ndef main() -> int:\n    print('boot')\n    return 0\n"
    c = generate(VitrifyParser("console.py").parse(source), "console.py", target)
    assert needle in c
    assert "vitrify_sdk_print(((uint8_t *)\"boot\"))" in c
    if target == "x86_64":
        assert "0xb8000" in c and '"outb %0, %1"' in c
    else:
        assert "uart[5]" in c and "uart[0] = *s++" in c


def test_hal_runtime_contracts_do_not_execute_privileged_io_on_host():
    memory = importlib.import_module("vitrify.sdk.memory")
    gpio = importlib.import_module("vitrify.sdk.gpio")
    interrupts = importlib.import_module("vitrify.sdk.interrupts")
    table = memory.PageTable(0x1000)
    assert len(table.entries) == 512
    with pytest.raises(ValueError, match="aligned"):
        memory.PageTable(0x1001)
    with pytest.raises(NotImplementedError, match="privileged compile-time"):
        with memory.virtual_space(table):
            pass
    with pytest.raises(NotImplementedError, match="volatile_write"):
        gpio.Pin(13, mode=gpio.OUT).high()
    @interrupts.on_interrupt(interrupts.IRQ_TIMER)
    def handler():
        return None
    assert handler.__vitrify_irq__ == interrupts.IRQ_TIMER


def test_virtual_space_rejects_early_return_that_would_skip_register_restore():
    source = "from vitrify.sdk.memory import PageTable, virtual_space\npt: PageTable\ndef f() -> int:\n    with virtual_space(pt):\n        return 0\n    return 0\n"
    with pytest.raises(Exception, match="bypass register restoration"):
        VitrifyParser("unsafe_scope.py").parse(source)


@pytest.mark.parametrize(("target", "architecture_needles", "forbidden"), [
    ("x86_64", ("mov %%cr3", "mov %0, %%cr3", "vitrify_idt_set(32", "vitrify_idt_set(255", "vitrify_vector_255", "lidt (%0)", "t->pml4[a]", "t->pdpt_pool[p-1]", "t->pt_pool[r-1]"), ("csrw satp", "mtvec", "0x10012008", "0x1001200c")),
    ("riscv64", ("csrr %0, satp", "(8UL << 60)", "csrw satp", "sfence.vma", "csrw mtvec", "t->root[a]", "t->middle_pool[p-1]", "t->leaf_pool[q-1]", "0x10012008", "0x1001200c", "|= (1u << 13)", "&= ~ (1u << 13)"), ("lidt", "%%cr3", "pml4")),
])
def test_sdk_hal_demo_emits_target_specific_privileged_and_mmio_code(target, architecture_needles, forbidden):
    source = ROOT / "examples" / "sdk_hal_demo.py"
    elf = ROOT / f"examples/sdk_hal_demo.{target}.elf"
    subprocess.run(["vitrify", "build", str(source), "--target", target, "-o", str(elf)], cwd=ROOT, check=True, capture_output=True, text=True)
    c = source.with_suffix(".c").read_text()
    assert "__attribute__((aligned(4096)))" in c
    assert "vitrify_map_page(&pt, 0x100000, 0x100000, 3)" in c
    if target == "riscv64":
        assert "_gpio_en |= (1u << 13)" in c
    else:
        assert "0x10012008" not in c and "0x1001200c" not in c
    for needle in architecture_needles:
        assert needle in c, f"missing {needle!r} in {target} C output"
    for needle in forbidden:
        assert needle not in c, f"unexpected {needle!r} in {target} C output"
    header = subprocess.run(["readelf", "-h", str(elf)], cwd=ROOT, check=True, capture_output=True, text=True).stdout
    assert ("Advanced Micro Devices X86-64" if target == "x86_64" else "RISC-V") in header


@pytest.mark.parametrize("target", ["x86_64", "riscv64"])
def test_sdk_boot_kernel_emits_message_to_qemu_serial(target):
    source = ROOT / "examples" / "sdk_boot.py"
    command = ["timeout", "3s", "vitrify", "run", str(source), "--target", target]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    # The boot routine returns to the startup idle loop, so timeout terminates QEMU.
    assert result.returncode == 124
    assert "Vitrify Kernel Booted!" in result.stdout + result.stderr
