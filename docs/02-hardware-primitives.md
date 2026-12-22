# 02 — Donanım primitive’leri

Vitrify primitive’leri C ve hedef assembly üretir. Python host üzerinde MMIO veya privileged instruction çalıştırmaz. Örneklerdeki C satırları üretilen biçimi gösterir; whitespace ve `#line` kaynak yolu farklı olabilir.

## Struct yerleşimi

`@packed` C struct’ına `__attribute__((packed))` uygular. `@align(N)` pozitif ikinin kuvveti olan hizalamayı C `aligned(N)` niteliğine dönüştürür. Yalnızca struct tanımları için kullanılır.

```python
from vitrify import align, dataclass, packed, u8, u32

@packed
@dataclass
class DeviceHeader:
    kind: u8
    flags: u8
    address: u32

@align(16)
@dataclass
class CacheLine:
    value: u32
```

Üretilen C biçimi:

```c
typedef struct __attribute__((packed)) DeviceHeader {
    uint8_t kind;
    uint8_t flags;
    uint32_t address;
} DeviceHeader;

typedef struct __attribute__((aligned(16))) CacheLine {
    uint32_t value;
} CacheLine;
```

## Interrupt ABI

`@interrupt` handler’ı hedef ABI’sine göre işaretler. x86_64 handler en fazla bir frame pointer parametresi alabilir; parametresiz tanımlama desteklenir. RISC-V machine interrupt handler parametresiz olmalıdır. Handler dönüşü `void` olmalıdır.

```python
from vitrify import interrupt

@interrupt
def timer_handler() -> void:
    pass
```

C çıktısı x86’da `__attribute__((interrupt))`, RISC-V’te Clang’ın `__attribute__((interrupt("machine")))` biçimini kullanır. SDK kesme vektörü kurulumu için `docs/04-sdk-hal-guide.md` bölümüne bakın.

## Volatile MMIO

`volatile_read(pointer)` ve `volatile_write(pointer, value)` tipli `ptr[T]` gerektirir. Pointer değişkeninin bildirilen türü `T` öğesini belirler.

```python
from vitrify import cast, ptr, u32, volatile_read, volatile_write


def device_status() -> u32:
    status: ptr[u32] = cast(ptr[u32], 0x10000000)
    value: u32 = volatile_read(status)
    volatile_write(status, value | 1)
    return value
```

Üretilen C erişimi `*(volatile uint32_t *)(...)` biçimindedir. Vitrify adres aralığının geçerliliğini veya aygıtın varlığını doğrulamaz.

## Pointer cast ve adres dönüşümü

`cast(T, value)` hedef türde C cast üretir. Pointer cast’lerinde codegen adresi `uintptr_t` üzerinden geçirir. `addr_to_ptr(T, address)` adresi `T *` olarak ele alır.

```python
from vitrify import addr_to_ptr, ptr, u8

registers: ptr[u8] = addr_to_ptr(u8, 0xB8000)
```

Bu işlemler belleği eşlemez, yetki kontrolü yapmaz ve adresin erişilebilir olduğunu garanti etmez.

## Operandlı inline assembly

`asm` sabit assembly template’i kabul eder. Operand keyword’ları `outputs`, `inputs`, `clobbers` ile sınırlıdır. Operandlar `(constraint, expression)` çiftleri olarak verilir.

```python
from vitrify import asm, u64


def read_flags() -> u64:
    flags: u64 = 0
    asm("pushfq; popq %0", outputs=[("=r", flags)])
    return flags
```

Üretilen GNU C asm sözdizimi `__asm__ volatile("..." : outputs : inputs : clobbers)` biçimindedir. Constraint ve register kurallarının doğruluğundan kaynak yazarı sorumludur. Yanlış asm boot’u veya kernel’i bozabilir.

X86 özel primitive’leri `inb(port)`, `outb(port, value)` ve `lidt(pointer)`’dır. RISC-V CSR işlemleri `csrw("mtvec", value)` ve `csrr("mstatus")` olarak yazılır. Hedef uyuşmazlıkları codegen aşamasında reddedilir.

## Kaynak satırı ve DWARF eşleme

Codegen ürettiği C statement’larının önüne Python kaynak yolu ve satırı içeren `#line` koyar:

```c
#line 17 "examples/kernel.py"
return checksum;
```

Bare-metal build `clang -g` ile derlediğinden ELF’te DWARF debug bilgisi bulunur. GDB’de `break main`, `info line main` ve `list` komutları Python dosya/satır eşlemesini incelemek için kullanılabilir. Eşleme C statement sınırlarında yapılır; Python yorumlayıcı düzeyinde single-step değildir.
