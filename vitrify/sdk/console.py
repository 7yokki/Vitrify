"""Target-lowered, zero-allocation console API for bare-metal programs."""


def print(text: str) -> None:
    """Write a NUL-terminated string to the target console during compiled execution."""
    raise NotImplementedError("vitrify.sdk.console.print is a compiler intrinsic; build for x86_64 or riscv64")
