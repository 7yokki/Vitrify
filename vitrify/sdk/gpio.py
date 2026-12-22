"""SiFive GPIO SDK surface; accesses are volatile compiler-lowered MMIO operations."""
from dataclasses import dataclass
from ..runtime import addr_to_ptr, u32, volatile_write

IN = 0
OUT = 1
RISCV64 = object()  # Compiler target marker; not a host-side hardware capability.
_GPIO_BASE = 0x10012000


@dataclass(frozen=True)
class Pin:
    number: int
    mode: int = OUT

    def __post_init__(self) -> None:
        if not 0 <= self.number < 32:
            raise ValueError("GPIO pin number must be in [0, 31]")
        if self.mode not in (IN, OUT):
            raise ValueError("GPIO mode must be IN or OUT")

    def high(self) -> None:
        if self.mode != OUT:
            raise ValueError("cannot drive an input pin")
        volatile_write(addr_to_ptr(u32, _GPIO_BASE + 0x08), 1 << self.number)

    def low(self) -> None:
        if self.mode != OUT:
            raise ValueError("cannot drive an input pin")
        volatile_write(addr_to_ptr(u32, _GPIO_BASE + 0x0C), 1 << self.number)
