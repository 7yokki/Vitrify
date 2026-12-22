"""Architecture-neutral interrupt declarations for compiled kernels."""
from typing import Callable, TypeVar

F = TypeVar("F", bound=Callable)
IRQ_TIMER = 32  # x86 PIC timer vector; target lowering maps timer registration per architecture.


def on_interrupt(irq: int):
    if not isinstance(irq, int) or irq < 0:
        raise ValueError("irq must be a non-negative integer")

    def decorate(handler: F) -> F:
        setattr(handler, "__vitrify_irq__", irq)
        return handler
    return decorate
