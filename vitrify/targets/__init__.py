"""Toolchain profiles and bare-metal build orchestration."""
from dataclasses import dataclass
from pathlib import Path
import subprocess
import tempfile


@dataclass(frozen=True)
class Target:
    name: str
    triple: str
    ld_emulation: str
    compile_flags: tuple[str, ...]
    qemu: str
    qemu_args: tuple[str, ...]
    directory: Path


_ROOT = Path(__file__).resolve().parent
TARGETS = {
    "x86_64": Target("x86_64", "x86_64-unknown-none-elf", "elf_x86_64",
        ("-ffreestanding", "-fno-stack-protector", "-fno-pic", "-fno-pie", "-mno-red-zone", "-mcmodel=kernel"),
        "qemu-system-x86_64", ("-machine", "pc", "-m", "256M"), _ROOT / "x86_64"),
    "riscv64": Target("riscv64", "riscv64-unknown-none-elf", "elf64lriscv",
        ("-march=rv64imac", "-mabi=lp64", "-mcmodel=medany", "-ffreestanding", "-fno-stack-protector", "-fno-pic", "-fno-pie"),
        "qemu-system-riscv64", ("-machine", "virt", "-bios", "none", "-m", "128M"), _ROOT / "riscv64"),
}


def target_names() -> tuple[str, ...]:
    return tuple(TARGETS)


def build_elf(c_source: Path, output: Path, target_name: str, *, clang: str = "clang", linker: str = "ld.lld") -> Path:
    """Compile generated C plus target startup assembly and link a freestanding ELF."""
    if target_name not in TARGETS:
        raise ValueError(f"unknown target {target_name!r}; choose from {', '.join(TARGETS)}")
    target = TARGETS[target_name]
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"vitrify-{target_name}-") as tmp:
        tmpdir = Path(tmp)
        c_obj, boot_obj = tmpdir / "program.o", tmpdir / "boot.o"
        common = [clang, f"--target={target.triple}", "-g", "-O0", "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-parentheses-equality", *target.compile_flags]
        subprocess.run([*common, "-c", str(c_source), "-o", str(c_obj)], check=True)
        subprocess.run([clang, f"--target={target.triple}", "-g", "-c", str(target.directory / "boot.s"), "-o", str(boot_obj)], check=True)
        subprocess.run([linker, "-m", target.ld_emulation, "-T", str(target.directory / "linker.ld"), "-o", str(output), str(boot_obj), str(c_obj)], check=True)
    return output


__all__ = ["TARGETS", "Target", "target_names", "build_elf"]
