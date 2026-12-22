# 04 — SDK/HAL rehberi

SDK modülleri Python tarafında API sözleşmesi ve IDE desteği sağlar. Donanım işlemleri host Python’da yürütülmez. Parser ve codegen tanınan çağrıları hedefe özgü C/assembly/MMIO ifadelerine çevirir.

## Console

```python
from vitrify.sdk.console import print


def main() -> int:
    print("Vitrify Kernel Booted!\n")
    return 0
```

`print` tek bir string literal kabul eder. x86_64’te COM1 (`0x3F8`) seri çıkışı ve VGA text buffer (`0xB8000`) kullanılır. RISC-V QEMU `virt` hedefinde UART base adresi `0x10000000`’dır.

Üretilen C’den kesitler:

```c
/* x86_64 */
__asm__ volatile("outb %0, %1" : : "a"(value), "Nd"(port) : "memory");
volatile uint16_t *vga = (volatile uint16_t *)(uintptr_t)0xb8000;

/* riscv64 */
volatile uint8_t *uart = (volatile uint8_t *)(uintptr_t)0x10000000;
while (*s) { while ((uart[5] & 0x20u) == 0) {} uart[0] = *s++; }
```

Console primitive’i string biçimlendirme veya variadic `print` sağlamaz.

## Memory: PageTable ve virtual_space

Modül seviyesinde `PageTable` adıyla sayfa tablosu değişkeni bildirin. `.map(virt, phys, flags)` 4 KiB hizalı virtual/physical sayfa adreslerini tabloya işler.

```python
from vitrify import u32
from vitrify.sdk.memory import PageTable, virtual_space

pt: PageTable


def use_new_map() -> u32:
    pt.map(0x100000, 0x100000, 3)
    result: u32 = 0
    with virtual_space(pt):
        result = 7
    return result
```

`return` ifadeleri `with virtual_space(...)` gövdesinde yasaktır. Bloktan normal akışla çıkıldığında önceki register geri yüklenir.

Codegen hedefe göre 4 KiB hizalı C yapı üretir. RISC-V yapı `root`, `middle_pool`, `leaf_pool`; x86_64 yapı `pml4`, `pdpt_pool`, `pd_pool`, `pt_pool` seviyelerini içerir. Örnek map lowering:

```c
vitrify_map_page(&pt, 0x100000, 0x100000, 3);
```

`virtual_space` x86_64’te CR3’ü saklar, yeni PML4 adresini yükler ve çıkışta CR3’ü geri yükler. RISC-V’te satp saklanır, Sv39 mode ile yeni root yüklenir; geçişlerde `sfence.vma` kullanılır. Sayfa eşlemesinin içeriği, izin bitleri ve yürütme bağlamı uygulama sorumluluğundadır.

Host Python’daki `PageTable(root_address)` bir kontrol yüzeyidir. `virtual_space` içindeki privileged register değişiklikleri host’ta çalıştırılamaz.

## Interrupts

`IRQ_TIMER` sabiti 32’dir. `@on_interrupt(IRQ_TIMER)` handler’ı kaydeder; `install_interrupts()` hedef tablosunu kurar.

```python
from vitrify.sdk.interrupts import IRQ_TIMER, on_interrupt

@on_interrupt(IRQ_TIMER)
def timer_handler() -> void:
    pass


def main() -> int:
    install_interrupts()
    return 0
```

Handler parametresiz olmalıdır (x86_64 en fazla frame pointer kabul eder). RISC-V handler da parametresiz olmalıdır. x86_64 codegen 256 girişli IDT üretir, kullanılmayan vektörlere halt handler’ı bağlar, timer vektörüne kayıtlı handler’ı koyar ve `lidt` çalıştırır. RISC-V codegen handler adresini `mtvec`’e yazar.

Üretilen satır örnekleri:

```c
vitrify_idt_set(32, (uintptr_t)&timer_handler);
__asm__ volatile("lidt (%0)" : : "r"(&_idtr) : "memory");

vitrify_set_mtvec((uintptr_t)&timer_handler); /* helper içinde csrw mtvec, %0 */
```

API şu an tek timer handler’ı ve vektör 32’yi ele alır. Platformun PIC/APIC/Plic/CLIC yapılandırmasını ve timer kaynağını genel bir sürücü olarak sağlamaz.

## GPIO

GPIO yüzeyi SiFive/QEMU `virt` GPIO MMIO alanına göre tasarlanmıştır. Pin numarası 0–31 arasında olmalıdır. Çıkış için `mode=OUT` verilir.

```python
from vitrify.sdk.gpio import OUT, Pin, RISCV64


def main() -> int:
    if RISCV64:
        Pin(13, mode=OUT).high()
        Pin(13, mode=OUT).low()
    return 0
```

RISC-V lowering şu kayıtçı adreslerini kullanır:

```c
volatile uint32_t *_gpio_en = (volatile uint32_t *)(uintptr_t)0x10012008;
volatile uint32_t *_gpio_val = (volatile uint32_t *)(uintptr_t)0x1001200c;
*_gpio_en |= (1u << 13);
*_gpio_val |= (1u << 13);       /* high() */
*_gpio_val &= ~ (1u << 13);     /* low() */
```

`RISCV64` compiler target marker’ıdır; codegen target’a göre `true`/`false` üretir. GPIO codegen x86_64’te bu çağrılar için gerçek GPIO MMIO üretmez. Uygun target dalı kullanın.

## Birleşik HAL örneği

`examples/sdk_hal_demo.py` console, GPIO, PageTable, `virtual_space` ve interrupt kurulumunu bir araya getirir. Üretilen target C dosyasında x86_64 için CR3/IDT/lidt, RISC-V için satp/sfence.vma/mtvec ve RISC-V GPIO MMIO satırları görülür. ELF build testi iki hedefi de derler. Bu örneğin ayrı GPIO/interrupt donanım davranışı, seri console testinden bağımsızdır.
