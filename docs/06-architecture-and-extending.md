# 06 — Mimari ve genişletme

Vitrify derlemesi Python kaynağını AST’ye çevirir, izinli yapıları doğrular, bazı AST çağrılarını comptime sabitlerine indirger ve target-aware C üretir. Bare-metal build bu C’yi startup assembly’siyle birlikte Clang/LLD üzerinden ELF’e dönüştürür.

## Bileşenler

| Yol | Sorumluluk |
|---|---|
| `vitrify/frontend/parser.py` | AST alt kümesini, importları, annotation’ları ve null akışını doğrular; kaynak satırlı hatalar verir. |
| `vitrify/frontend/types.py` | `StaticType`, `PointerType`, `ArrayType`, C type mapping’i ve Vitrify hata sınıfları. |
| `vitrify/backend/comptime.py` | `@comptime` fonksiyonları için kısıtlı, allowlist’li AST evaluator; sonuçları sabit AST literal’larına indirger. |
| `vitrify/backend/codegen.py` | C11/GNU C üretimi, target lowering, source `#line`, array bounds guard ve SDK intrinsic’leri. |
| `vitrify/targets/__init__.py` | Target profilleri, Clang komutları, LLD ve QEMU bilgisi. |
| `vitrify/targets/x86_64/` | x86 startup assembly ve linker script. |
| `vitrify/targets/riscv64/` | RISC-V startup assembly ve linker script. |
| `vitrify/sdk/` | Runtime import yüzeyi; donanım işlemleri codegen’de karşılanır. |
| `vitrify/cli.py` | `build`, `run`, `debug` komutları ve QEMU/GDB orkestrasyonu. |

Build akışı `VitrifyParser.parse_file` → `backend.codegen.generate` → target build’inde `build_elf` şeklindedir. `generate` önce comptime lowering uygular, sonra `CGenerator`’ı çağırır. Parser doğrulaması comptime evaluator’dan önce yapılır.

## Yeni target ekleme

Yeni hedef için sadece bir triple eklemek yeterli değildir. En az şu alanlar belirlenmelidir:

1. `TARGETS` içine target adı, Clang triple, LLD emulation, compile flags, QEMU binary/args ve target directory ekleyin.
2. `vitrify/targets/<target>/boot.s` içinde doğru giriş modu, stack, BSS ve ABI hazırlayın.
3. `linker.ld` içinde memory layout, entry point ve gerekli note/segment tanımlarını yapın.
4. `codegen.py` target-specific lowering’lerini genişletin. Privileged register, interrupt ABI, console ve page-table biçimlerini açıkça ayırın.
5. Örnek ELF’i üretip `readelf -h`, linker map veya uygun QEMU ile doğrulayın.
6. Her iki mevcut target testini koruyun. Yeni target için parser/codegen unit testi, cross-compile ve gerçek emülatör testi ekleyin.

ARM Cortex-M gibi hedeflerde reset vector, vector table, exception ABI, linker memory region’ları ve QEMU machine modeli ayrı tasarlanmalıdır. RISC-V veya x86 lowering’ini doğrudan kopyalamayın.

## SDK sürücüsü ekleme

Yeni sürücüde API sembollerini `vitrify/sdk/<module>.py` içine ekleyin. Host fonksiyonu privileged I/O’yu denememeli; IDE yüzeyi olarak kalmalı ve doğrudan host çağrısında açık `NotImplementedError` vermelidir.

Ardından:

1. `parser.py` import whitelist’ine modül/sembolleri, gerekiyorsa çağrı şekli doğrulamasını ekleyin.
2. `codegen.py` import tespitini ve hedefe özgü C/asm lowering’ini ekleyin.
3. Her target için C üretim testleri yazın. Derlenebilirlik testinde `clang -Wall -Wextra -Werror` kullanın.
4. MMIO register offset, access width, volatile semantics, reset state ve pin/vector mapping’i kaynaklı donanım dokümanına göre doğrulayın.
5. QEMU peripheral’emülasyonu yoksa compile-only doğrulamayı donanım davranışı kanıtı olarak sunmayın.

## Test ve hata ayıklama

Değişikliklerden sonra proje kökünde `pytest -v` çalıştırın. Hedefe özel değişikliklerde her ilgili hedef için ELF üretin. QEMU testlerinde seri çıktı veya register/davranış kanıtı alın. Üretilmiş C ve ELF geçici çıktıdır; kaynak paketine alınmaları gerekmez.
