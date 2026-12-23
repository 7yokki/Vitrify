# Vitrify

<p align="center">
  <img src="https://ik.imagekit.io/ttoe5x8lxu/logo.png" alt="Logo" width="256">
</p>

Vitrify, statik tür açıklamalı Python alt kümesini C’ye, ardından x86_64 veya RISC-V bare-metal ELF’e dönüştüren bir derleyici prototipidir. Amaç, donanım kodunda Python’un okunabilirliğini kullanırken hedefe özgü C ve assembly üretimini derleyiciye bırakmaktır.

Vitrify tam Python uygulamaz. Kaynak kodu parser’ın izin verdiği alt kümeyle sınırlıdır. Üretilen C, `clang` ile hedef mimariye göre derlenir ve `ld.lld` ile linklenir. Gerçek donanım erişimi QEMU ya da uygun fiziksel donanım gerektirir.

## Kurulum

Ubuntu/Debian tabanlı sistemlerde araç zincirini kurun:

```sh
sudo apt-get update
sudo apt-get install -y python3 python3-pip clang lld qemu-system-x86 qemu-system-misc gdb-multiarch
python3 -m pip install -e .
```

Geliştirme testleri için:

```sh
python3 -m pip install -e '.[dev]'
```

`vitrify` komutu Python paketinin console entry point’idir. Kurulumdan sonra komut PATH içinde kullanılabilir olmalıdır.

## Hızlı başlangıç

C çıktısı üretin:

```sh
vitrify build examples/hello.py
```

Hedef ELF üretin ve QEMU’da çalıştırın:

```sh
vitrify build examples/sdk_boot.py --target x86_64
vitrify run examples/sdk_boot.py --target x86_64
```

RISC-V virt makinesi için:

```sh
vitrify build examples/sdk_boot.py --target riscv64
vitrify run examples/sdk_boot.py --target riscv64
```

Bare-metal `run` komutu QEMU’yu foreground’da başlatır. QEMU seri çıktısı terminale gelir. Örnek kernel idle loop’ta kalabileceğinden `timeout 3s vitrify run ...` biçimi test ve otomasyon için uygundur.

## CLI özeti

| Komut | Davranış |
|---|---|
| `vitrify build SOURCE` | Hedef verilmezse C üretir. |
| `vitrify build SOURCE --target x86_64` | C üretir, x86_64 freestanding ELF derler ve linkler. |
| `vitrify build SOURCE --target riscv64` | RISC-V freestanding ELF üretir. |
| `vitrify build SOURCE -o OUTPUT` | C veya ELF çıktı konumunu belirler. |
| `vitrify run SOURCE` | C’yi yerel derleyiciyle derler ve host üzerinde çalıştırır. |
| `vitrify run SOURCE --target TARGET` | ELF üretir ve QEMU’da başlatır. |
| `vitrify debug SOURCE --target TARGET --port 1234` | QEMU’yu GDB stub ile duraklatıp `gdb-multiarch` ile `main` noktasına bağlanır. |

Hedef derlemesi `clang`, `ld.lld` ve hedefe uygun linker scripti kullanır. C kaynak dosyası, ELF derlemesi sırasında kaynak yanına `.c` uzantısıyla yazılır.

## Örnekler

- `examples/hello.py`: en küçük host programı.
- `examples/hello_kernel.py`: temel bare-metal örneği.
- `examples/core_features.py`: pointer, dizi, string, bitwise ve interrupt ABI örüntüleri.
- `examples/sdk_boot.py`: SDK console üzerinden seri porta yazma.
- `examples/sdk_hal_demo.py`: GPIO, sayfa eşleme ve kesme kurulumunun bir arada kullanımı.
- `examples/comptime_crc32.py`: `@comptime` ile tablo üretimi ve CRC32 sabiti.

## Dokümantasyon haritası

- [01 — Dil başvurusu](docs/01-language-reference.md): türler, ifadeler, kontrol akışı ve desteklenmeyen Python özellikleri.
- [02 — Donanım primitive’leri](docs/02-hardware-primitives.md): packed/alignment, volatile erişim, inline assembly ve debug kaynak eşlemesi.
- [03 — Hedefler ve hata ayıklama](docs/03-targets-and-debugging.md): x86_64/RISC-V profilleri, QEMU ve GDB.
- [04 — SDK/HAL rehberi](docs/04-sdk-hal-guide.md): console, memory, interrupts ve GPIO API’leri.
- [05 — Güvenlik ve comptime](docs/05-safety-and-comptime.md): bounds, null-flow ve derleme zamanı değerlendirme.
- [06 — Mimari ve genişletme](docs/06-architecture-and-extending.md): parser, evaluator, codegen ve yeni hedef/sürücü ekleme.

## Testler

Proje kökünde tam regresyon paketi:

```sh
pytest -v
```

Testler parser ve C üretimini, hedef ELF’lerini, Faz 4 HAL çıktısını ve Faz 5 bounds/null/comptime davranışını kapsar. QEMU testleri gerçek hedef emülatörünü başlatır.

## Sürüm ve kapsam

Bu depo `0.1.0` prototip sürümüdür. Desteklenen dil ve hedef kapsamı için başvuru dokümanlarına bakın. Privileged register, interrupt, MMIO ve adres eşlemeleri yanlış kullanılırsa kernel’i kilitleyebilir veya fault oluşturabilir.
