"""Virtual memory SDK contracts; privileged register changes are compiler-only."""
from contextlib import AbstractContextManager
from dataclasses import dataclass, field


@dataclass
class PageTable:
    """Page-table root and fixed-size entries; root_address must be page-aligned."""
    root_address: int
    entries: list[int] = field(default_factory=lambda: [0] * 512)

    def __post_init__(self) -> None:
        if self.root_address < 0 or self.root_address & 0xFFF:
            raise ValueError("page-table root address must be 4 KiB aligned")
        if len(self.entries) != 512:
            raise ValueError("a page-table level must contain exactly 512 entries")


class _VirtualSpace(AbstractContextManager):
    def __init__(self, page_table: PageTable):
        if not isinstance(page_table, PageTable):
            raise TypeError("virtual_space expects a PageTable")
        self.page_table = page_table

    def __enter__(self):
        raise NotImplementedError("virtual_space register switching is a privileged compile-time SDK operation")

    def __exit__(self, exc_type, exc, traceback):
        raise NotImplementedError("virtual_space register restoration is a privileged compile-time SDK operation")


def virtual_space(page_table: PageTable) -> _VirtualSpace:
    """Return a guarded scope that saves/restores CR3 or satp in compiled kernels."""
    return _VirtualSpace(page_table)
