from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class StaticType:
    name: str
    c_name: str

    def __repr__(self) -> str:
        return self.name


u8 = StaticType("u8", "uint8_t")
u16 = StaticType("u16", "uint16_t")
u32 = StaticType("u32", "uint32_t")
u64 = StaticType("u64", "uint64_t")
usize = StaticType("usize", "size_t")
fn_ptr = StaticType("fn_ptr", "uintptr_t")
bool = StaticType("bool", "bool")  # noqa: A001 - language-level type alias


@dataclass(frozen=True)
class PointerType:
    element: Any

    @property
    def c_name(self) -> str:
        return f"{c_type(self.element)} *"


class ptr:
    def __class_getitem__(cls, item: Any) -> PointerType:
        return PointerType(item)


@dataclass(frozen=True)
class ArrayType:
    element: Any
    length: int

    @property
    def c_declarator(self) -> str:
        return f"{c_type(self.element)}"


class Array:
    def __class_getitem__(cls, item: Any) -> ArrayType:
        if not isinstance(item, tuple) or len(item) != 2 or not isinstance(item[1], int) or item[1] <= 0:
            raise TypeError("Array[T, N] requires a positive integer length")
        return ArrayType(item[0], item[1])


def c_type(value: Any) -> str:
    if isinstance(value, StaticType):
        return value.c_name
    if isinstance(value, PointerType):
        return f"{c_type(value.element)} *"
    if isinstance(value, ArrayType):
        return f"{c_type(value.element)}[{value.length}]"
    raise TypeError(f"unsupported Vitrify type: {value!r}")


class VitrifyError(Exception):
    def __init__(self, message: str, filename: str = "<unknown>", lineno: int = 1):
        self.message, self.filename, self.lineno = message, filename, lineno
        super().__init__(f"{filename}:{lineno}: {message}")


class VitrifySyntaxError(VitrifyError):
    """Unsupported or invalid source syntax, annotated with source location."""


class VitrifyTypeError(VitrifyError):
    """Missing or unsupported static type, annotated with source location."""
