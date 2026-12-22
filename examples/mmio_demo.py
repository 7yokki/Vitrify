@packed
@align(16)
@dataclass
class RegisterBlock:
    control: u32
    status: u32


def mmio_demo(reg: ptr[u32]) -> u32:
    volatile_write(reg, 1)
    value: u32 = volatile_read(reg)
    asm("nop")
    return value


def main() -> u32:
    return 0
