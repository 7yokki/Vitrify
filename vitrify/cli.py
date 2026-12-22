from pathlib import Path
import subprocess
import tempfile
import time
import typer

from .frontend.parser import VitrifyParser
from .backend.codegen import generate
from .targets import TARGETS, build_elf

app = typer.Typer(help="Compile a statically typed Python subset to C or bare-metal ELF.", no_args_is_help=True)


def compile_source(source: Path, output: Path, target: str | None = None) -> Path:
    tree = VitrifyParser(str(source)).parse_file(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(generate(tree, str(source), target), encoding="utf-8")
    return output


def build_target(source: Path, target_name: str, output: Path | None = None) -> Path:
    if target_name not in TARGETS:
        raise typer.BadParameter(f"unknown target {target_name}; choose x86_64 or riscv64")
    cfile = source.with_suffix(".c")
    compile_source(source, cfile, target_name)
    elf = output or source.with_name(f"{source.stem}.{target_name}.elf")
    return build_elf(cfile, elf, target_name)


def qemu_command(elf: Path, target_name: str, *, paused: bool = False, port: int = 1234) -> list[str]:
    target = TARGETS[target_name]
    command = [target.qemu, *target.qemu_args, "-kernel", str(elf), "-nographic", "-no-reboot", "-monitor", "none", "-serial", "file:/dev/stdout"]
    if paused:
        command.extend(["-S", "-gdb", f"tcp::{port}"])
    return command


@app.command()
def build(
    source: Path = typer.Argument(..., exists=True, readable=True),
    output: Path | None = typer.Option(None, "-o", "--output"),
    target: str | None = typer.Option(None, "--target", help="Bare-metal target: x86_64 or riscv64."),
):
    """Translate Python to C, or compile and link a target ELF."""
    if target is None:
        destination = output or source.with_suffix(".c")
        compile_source(source, destination)
    else:
        destination = build_target(source, target, output)
    typer.echo(f"Generated {destination}")


@app.command()
def run(
    source: Path = typer.Argument(..., exists=True, readable=True),
    compiler: str = typer.Option("gcc", "--compiler"),
    target: str | None = typer.Option(None, "--target", help="Run the bare-metal ELF in QEMU."),
):
    """Compile and run natively, or start the selected target in QEMU."""
    if target:
        elf = build_target(source, target)
        subprocess.run(qemu_command(elf, target), check=True)
        return
    with tempfile.TemporaryDirectory(prefix="vitrify-") as tmp:
        cfile = Path(tmp) / "program.c"
        exe = Path(tmp) / "program"
        compile_source(source, cfile)
        subprocess.run([compiler, "-std=c11", "-Wall", "-Wextra", "-Werror", str(cfile), "-o", str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


@app.command()
def debug(
    source: Path = typer.Argument(..., exists=True, readable=True),
    compiler: str = typer.Option("gcc", "--compiler"),
    target: str | None = typer.Option(None, "--target", help="Debug the bare-metal target through QEMU GDB stub."),
    port: int = typer.Option(1234, "--port", min=1, max=65535),
):
    """Launch GDB natively, or attach GDB to a paused QEMU target at main."""
    if target:
        if target not in TARGETS:
            raise typer.BadParameter(f"unknown target {target}; choose x86_64 or riscv64")
        elf = build_target(source, target)
        qemu = subprocess.Popen(qemu_command(elf, target, paused=True, port=port), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
            time.sleep(0.5)
            if qemu.poll() is not None:
                message = qemu.stderr.read() if qemu.stderr else ""
                raise RuntimeError(f"QEMU exited before GDB attached: {message}")
            gdb = "gdb-multiarch"
            architecture = "i386:x86-64" if target == "x86_64" else "riscv:rv64"
            commands = ["set pagination off", f"set architecture {architecture}", f"target remote localhost:{port}", "break main", "continue", "info line main", "bt", "detach"]
            result = subprocess.run([gdb, "-q", "-batch", str(elf), *[arg for cmd in commands for arg in ("-ex", cmd)]], check=False)
            if result.returncode:
                raise RuntimeError(f"GDB exited with status {result.returncode}")
        finally:
            qemu.terminate()
            try:
                qemu.wait(timeout=3)
            except subprocess.TimeoutExpired:
                qemu.kill()
        return
    cfile = source.with_suffix(".c")
    compile_source(source, cfile)
    exe = source.with_suffix("")
    subprocess.run([compiler, "-g", "-O0", "-std=c11", str(cfile), "-o", str(exe)], check=True)
    subprocess.run(["gdb", str(exe)], check=False)


if __name__ == "__main__":
    app()
