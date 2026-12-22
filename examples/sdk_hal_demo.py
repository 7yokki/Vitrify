from vitrify.sdk.console import print
from vitrify.sdk.gpio import OUT, Pin, RISCV64
from vitrify.sdk.interrupts import IRQ_TIMER, on_interrupt
from vitrify.sdk.memory import PageTable, virtual_space

pt: PageTable


@on_interrupt(IRQ_TIMER)
def timer_handler() -> int:
    pass


def main() -> int:
    print("Vitrify HAL demo")
    pt.map(0x100000, 0x100000, 3)
    if RISCV64:
        Pin(13, mode=OUT).high()
    with virtual_space(pt):
        if RISCV64:
            Pin(13, mode=OUT).low()
    install_interrupts()
    return 0
