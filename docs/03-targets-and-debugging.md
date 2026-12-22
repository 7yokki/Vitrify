# 03 — Hedefler ve hata ayıklama

Vitrify şu iki bare-metal profiliyle gelir: x86_64 ve RISC-V 64-bit. Her profil Clang target triple, assembly başlangıç kodu, linker scripti ve QEMU makine ayarlarını tanımlar.

## x86_64 profili

Profil triple’ı `x86_64-unknown-none-elf`, LLD emulation’ı `elf_x86_64`’tür. Derleme freestanding bayraklarıyla yapılır; `-mno-red-zone` ve `-mcmodel=kernel` de kullanılır. `vitrify/targets/x86_64/boot.s` başlangıç kodunu, `linker.ld` ELF yerleşimini tanımlar. QEMU `pc` makinesiyle çalıştırılır. Boot girişi PVH/Multiboot2-uyumlu başlangıç yolunu içerir.

```sh
vitrify build examples/sdk_boot.py --target x86_64
file examples/sdk_boot.x86_64.elf
readelf -h examples/sdk_boot.x86_64.elf
vitrify run examples/sdk_boot.py --target x86_64
```

## RISC-V profili

Profil triple’ı `riscv64-unknown-none-elf`, LLD emulation’ı `elf64lriscv`’tir. Compiler `rv64imac`, `lp64` ve `medany` seçeneklerini kullanır. `vitrify/targets/riscv64/boot.s` ve `linker.ld` QEMU `virt` platformunda `0x80000000` giriş/bağlantı yerleşimini kurar. QEMU `-bios none` ile açılır.

```sh
vitrify build examples/sdk_boot.py --target riscv64
readelf -h examples/sdk_boot.riscv64.elf
vitrify run examples/sdk_boot.py --target riscv64
```

## Build, run ve çıktı dosyaları

`vitrify build SOURCE` hedef belirtilmezse C üretir. `--target TARGET` verilirse C’yi üretir, Clang ile object derler ve LLD ile startup assembly’ye bağlar. Varsayılan ELF dosya adı `SOURCE.target.elf` biçimindedir. `-o` çıktı yolunu değiştirebilir.

Bare-metal `vitrify run` aynı build adımını çağırır ve QEMU’yu `-nographic`, `-no-reboot`, seri port stdout yönlendirmesiyle başlatır. Program kernel idle loop’ta bekliyorsa QEMU kendiliğinden kapanmaz. Örnek testlerde bu nedenle `timeout` kullanılır.

```sh
timeout 3s vitrify run examples/sdk_boot.py --target riscv64
```

## QEMU GDB stub ile hata ayıklama

`vitrify debug` hedef ELF’i oluşturur, QEMU’yu `-S` ile başlangıçta durdurur ve seçilen porttaki GDB stub’a bağlanır. Komut breakpoint’i `main` fonksiyonuna koyar, devam eder, satır bilgisini ve backtrace’i yazdırır.

```sh
vitrify debug examples/hello_kernel.py --target x86_64 --port 1234
vitrify debug examples/hello_kernel.py --target riscv64 --port 1236
```

Komut `gdb-multiarch` ve target mimariye uygun `set architecture` kullanır. `-g` debug bilgisi derlemeye dahil edilir. Oturum bittiğinde QEMU kapatılır.

Kendi GDB oturumunuzu kurmak için QEMU’yu `-S -gdb tcp::PORT` ile başlatın, sonra ELF’i yükleyin:

```sh
gdb-multiarch examples/hello_kernel.x86_64.elf
(gdb) set architecture i386:x86-64
(gdb) target remote :1234
(gdb) break main
(gdb) continue
(gdb) info line main
(gdb) list
```

Kaynak eşlemesi `#line` direktifleri ve DWARF üzerinden C statement’larını Python dosya/satırlarına bağlar. Bu, Python VM debug’ı değildir; CPU’nun üretilen machine code üzerinde çalışmasını izlersiniz.
