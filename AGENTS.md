# Vitrify — Agent Handoff

## Proje kimliği ve çalışma kuralları

Vitrify, statik tür açıklamalı Python alt kümesini C'ye, ardından x86_64 veya RISC-V bare-metal ELF'e çeviren Python-to-BareMetal C Transpiler prototipidir. CLI adı `vitrify`; ana komutlar `vitrify build`, `vitrify run`, `vitrify debug`.

Sonraki ajanın Faz 4'ten başlaması bekleniyor. **Halüsinasyon yasağı:** terminalde gerçekten çalıştırılıp sonucu görülmeyen özelliği tamamlandı/test edildi diye sunma. Her anlamlı değişiklikten sonra `pytest -v`; cross-target değişikliklerinde ayrıca `clang`/`ld.lld` ile iki mimaride gerçek ELF üretimi ve gerektiğinde QEMU/GDB doğrulaması yap. Başarısız testleri saklama; düzeltip tüm paketi yeniden çalıştır. Donanım I/O'sunu host Python'da yürütme: runtime sembolleri yalnızca import/IDE içindir, donanım primitive'leri compiler tarafından hedef C/asm'e çevrilir.

## Ortam ve araçlar

Bu checkpoint'in oluşturulduğu Cloud Sandbox Ubuntu Linux, **aarch64 host** üzerindedir. Son ölçülen sürümler: Python 3.12.3, Clang 18.1.3, LLD 18.1.3, QEMU 8.2.2 (`qemu-system-x86_64`, `qemu-system-riscv64`), GDB 15.1 (`gdb-multiarch`), pytest 9.2.0. GCC 13.3.0 de kurulu; host gcc aarch64 içindir, x86/RISC-V cross build için profillere bakıp Clang+LLD kullan.

Cross-target triple, bayrak, QEMU makinesi ve linker emulation ayarları `vitrify/targets/__init__.py` içindeki `TARGETS` sözlüğünde. x86_64 triple `x86_64-unknown-none-elf`; bayraklar `-ffreestanding -fno-stack-protector -fno-pic -fno-pie -mno-red-zone -mcmodel=kernel`. RISC-V triple `riscv64-unknown-none-elf`; bayraklar `-march=rv64imac -mabi=lp64 -mcmodel=medany -ffreestanding -fno-stack-protector -fno-pic -fno-pie`. C/assembly nesneleri Clang ile derlenir, `ld.lld` mimariye özel linker script ile bağlar. Profil linker scriptleri ve boot assembly `vitrify/targets/{x86_64,riscv64}/` altındadır.

Ortamı yeniden kurmak gerekirse Ubuntu paketleri `clang lld qemu-system-x86 qemu-system-misc gdb-multiarch gcc python3-pip`; Python bağımlılıkları `python3 -m pip install -e '.[dev]'`. Kurulumdan sonra sürümleri tekrar kontrol et; ortam zaman içinde değişebilir.

## Mevcut mimari ve dosya haritası

- `vitrify/frontend/types.py`: `u8/u16/u32/u64/usize/fn_ptr/bool`, `ptr[T]`, `Array[T,N]` ve kaynak konumu taşıyan Vitrify hataları.
- `vitrify/frontend/parser.py`: Python AST alt-kümesini doğrular, unsupported syntax/typed olmayan değişkenler için dosya-satır hatası üretir. Runtime importlarında `from vitrify import ...` biçimindeki tanınan Vitrify sembolleri kabul edilir.
- `vitrify/backend/codegen.py`: C11/GNU compiler uyumlu C üretimi, `#line` kaynak eşlemesi, target-aware interrupt/asm intrinsic codegen.
- `vitrify/runtime.py`, `vitrify/__init__.py`: IDE ve Python import/annotation değerlendirmesi için runtime tip/dekoratör/primitive sembolleri. Donanım API'leri host Python'da çağrıldığında `NotImplementedError` verir.
- `vitrify/targets/__init__.py`: hedef toolchain profilleri, Clang ile C/assembly derleme ve LLD ile ELF bağlama.
- `vitrify/targets/x86_64/boot.s`, `linker.ld`: Multiboot2/PVH girişi, long-mode hazırlığı, 1 MiB link adresi.
- `vitrify/targets/riscv64/boot.s`, `linker.ld`: QEMU `virt` boot, 0x80000000 giriş/link adresi, stack başlatma.
- `vitrify/cli.py`: C build, target ELF build, QEMU run ve QEMU GDB stub'a otomatik bağlanma.
- `examples/`: `hello.py`, `hello_kernel.py`, `mmio_demo.py`, `core_features.py` doğrulama örnekleri.
- `tests/`: Faz 1, Faz 2, Faz 3 ve Faz 3.5 regresyon/entegrasyon testleri.

### Şu ana kadarki dil kapsamı

**Faz 1:** integer/bool statik türleri, pointer/array tipleri; AST alt-kümesi; tipi belirtilmiş değişkenler; fonksiyon, if/while/return ve temel ifade C codegen; build/run/debug CLI.

**Faz 2:** `@packed`, `@align(N)`, `@interrupt`; `volatile_read/write`; inline asm; C satır direktiflerinden DWARF/Python source mapping.

**Faz 3:** x86_64 ve riscv64 freestanding ELF build pipeline, linker ve startup assembly, `--target` CLI; QEMU çalıştırma ve GDB batch bağlantısı. x86 QEMU direct-loader için PVH note var. GDB `main` breakpoint'i `examples/hello_kernel.py` satırına ulaştı; RISC-V backtrace üst frame'inde stack uyarısı görülmüş olsa da breakpoint/source mapping doğrulandı.

**Faz 3.5:** string literal'ları `ptr[u8]` biçiminde, indeksleme ve libc gerektirmeyen `len` helper'ı; `cast`/`addr_to_ptr`; `fn_ptr` (`uintptr_t`) ve fonksiyon sembol referansları; modül seviyesinde `static` scalar/pointer/array; bitwise ve `|=`, `&=`, `+=`, `-=`, shift bileşik atamaları; extended asm `outputs`/`inputs`/`clobbers`; x86 `inb/outb/lidt`, RISC-V `csrw/csrr`; hedefe göre interrupt ABI üretimi.

Önemli: asm ve port/CSR primitive'leri derleme sırasında çevrilir, testler derleme ve ELF linkini doğrular; bunlar QEMU içinde gerçek donanım davranışını emüle ettiğine/çalıştırıldığına dair tek başına kanıt değildir. `inb/outb/lidt` x86'a, `csrw/csrr` RISC-V'e özeldir. `@interrupt` hedef ABI'ye bağlıdır; x86 codegen frame-pointer parametresini otomatik düzenler, RISC-V machine interrupt için parametresiz fonksiyon bekler.

## Son doğrulanmış checkpoint

`pytest -v` en son **32 test geçti** (`32 passed in 5.39s`). Test kapsamı önceki 23 regresyon testi, Faz 3.5 runtime API ve syntax testleri, iki mimaride core feature ELF derlemesi, x86 port I/O/LIDT, RISC-V CSR ve operandlı asm cross compile testlerini içeriyor. İki ELF `file`/`readelf -h` ile doğru makine mimarisi, statik/freestanding (INTERP segmenti yok) olarak kontrol edildi. Faz 3'te iki hedef QEMU'da başlatılmış ve GDB `main` breakpoint'i Python satırına ulaştırılmıştı. Yeni değişiklik yapınca bu sonuçları otomatik olarak güncel kabul etme; testleri yeniden çalıştır.

Yaygın komutlar:

```sh
pytest -v
vitrify build examples/core_features.py --target x86_64
vitrify build examples/core_features.py --target riscv64
file examples/core_features.x86_64.elf examples/core_features.riscv64.elf
readelf -h examples/core_features.x86_64.elf
vitrify run examples/hello_kernel.py --target x86_64
vitrify debug examples/hello_kernel.py --target riscv64 --port 1236
```

## Sıradaki işler

1. **Faz 4 — `vitrify.sdk` HAL kütüphanesi:** `console`, `memory`, `interrupts`, `gpio` SDK modüllerini bu dil özellikleriyle, doğrudan Vitrify Python sözdiziminde ve x86_64/riscv64 farklarını uygun hedef soyutlamasıyla uygula. Donanım erişiminde fake/sahte çalışma iddiası kurma; gerçek QEMU aygıtı veya açıkça belirtilen mock/test ayrımı kullan.
2. **Faz 5 — `@comptime` ve compile-time güvenlik:** decorator/compiler aşamasını, statik değerlendirme ve güvenlik sınırlarını belirgin testlerle ekle.
3. **Final ZIP teslimatı:** en son tam test ve hedef doğrulamasından sonra README/kurulum yönergelerini güncelle; kaynak, test, örnek, assembly ve linker scriptlerini pakete al; `.elf`, `.o`, `.c` üretilen ara çıktıları, `__pycache__`, `.pytest_cache`, `build/` ve benzeri geçicileri hariç tut; `unzip -t`/`unzip -l` ile doğrula ve linki sun.
