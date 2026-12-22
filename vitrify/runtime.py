"""Runtime symbols for IDE/type annotation evaluation.

Hardware primitives are intentionally nonfunctional on a host interpreter; they
exist so user modules can be imported and introspected without NameError.
"""
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

from .frontend.types import Array, PointerType, StaticType, bool, fn_ptr, ptr, u8, u16, u32, u64, usize

T = TypeVar("T")


def comptime(function: T) -> T:
    """Marker decorator; the Vitrify compiler evaluates the function at build time."""
    return function


def packed(cls: type[T]) -> type[T]:
    """No-op Python decorator; the compiler applies the C packed attribute."""
    return cls


def align(n: int) -> Callable[[type[T]], type[T]]:
    """No-op Python decorator; the compiler applies the C alignment attribute."""
    if not isinstance(n, int) or n <= 0 or n & (n - 1):
        raise ValueError("align requires a positive power-of-two byte alignment")
    def decorate(cls: type[T]) -> type[T]:
        return cls
    return decorate


def interrupt(function: T) -> T:
    """No-op Python decorator; the compiler adds the target interrupt attribute."""
    return function


def volatile_read(addr: Any) -> Any:
    raise NotImplementedError("volatile_read is a compile-time hardware primitive; use vitrify build")


def volatile_write(addr: Any, value: Any) -> None:
    raise NotImplementedError("volatile_write is a compile-time hardware primitive; use vitrify build")


def asm(instructions: str) -> None:
    raise NotImplementedError("asm is a compile-time hardware primitive; use vitrify build")


def cast(target_type: Any, value: Any) -> Any:
    """Annotation/tooling identity cast; compiler emits a C cast."""
    return value


def addr_to_ptr(element_type: Any, address: int) -> PointerType:
    """Represent a hardware address without dereferencing it in host Python."""
    if not isinstance(address, int):
        raise TypeError("hardware address must be an integer")
    return PointerType(element_type)


def inb(port: int) -> int:
    raise NotImplementedError("inb is an x86 port-I/O compile-time primitive")


def outb(port: int, value: int) -> None:
    raise NotImplementedError("outb is an x86 port-I/O compile-time primitive")


def lidt(descriptor: Any) -> None:
    raise NotImplementedError("lidt is an x86 descriptor-table compile-time primitive")


def csrw(csr_name: str, value: int) -> None:
    raise NotImplementedError("csrw is a RISC-V CSR compile-time primitive")


def csrr(csr_name: str) -> int:
    raise NotImplementedError("csrr is a RISC-V CSR compile-time primitive")


__all__ = ["u8", "u16", "u32", "u64", "usize", "fn_ptr", "bool", "ptr", "Array", "packed", "align", "interrupt", "comptime", "volatile_read", "volatile_write", "asm", "cast", "addr_to_ptr", "inb", "outb", "lidt", "csrw", "csrr", "dataclass"]
