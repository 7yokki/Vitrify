# 05 — Derleme zamanı güvenliği ve comptime

Bu bölüm Faz 5’in uygulanmış davranışını açıklar. Bounds hataları için özel `VitrifyBoundsError` sınıfı yoktur. Parser `VitrifyTypeError` üretir ve hata metninde kaynak yolu/satırı bulunur.

## Sabit ve dinamik array indeksleri

`Array[T, N]` boyutu derleme zamanında bilinir. Sabit tamsayı indeksinin `[0, N)` aralığında olması gerekir.

```python
from vitrify import Array, u8

data: Array[u8, 4]


def invalid() -> u8:
    return data[4]  # Derleme hatası: array index 4 is out of bounds for length 4.
```

Negatif sabit indeks de reddedilir. Dinamik integer indeks için güvenli codegen varsayılan olarak `size_t` cast’i ve trap kontrolü koyar:

```c
({ size_t _vitrify_idx = (size_t)(i);
   if (_vitrify_idx >= 4) { __builtin_trap(); }
   data[_vitrify_idx]; })
```

Bu, unsigned aralığı aşan değerleri ve negatif değerin unsigned dönüşümünü yakalar. Kontrol `Array` açıklamasıyla statik olarak bilinen uzunlukta diziler içindir. Pointer’ların uzunluk bilgisi yoktur; pointer subscript’e bounds check uygulanmaz. İndeks ifadesi codegen’de bir kez temp’e alınır.

## Pointer null-flow analizi

Parser, fonksiyon içindeki `ptr[T]` bildiriminin `None` ile başlatıldığını izler. Pointer, koşulun true dalında aşağıdaki biçimlerden biriyle korunmalıdır:

```python
if p is not None:
    value: u32 = volatile_read(p)
```

`if p != None:` biçimi de kabul edilir. Bu kontrol olmadan `volatile_read(p)` veya `p[index]` parser tarafından derleme hatasına çevrilir. Null kontrolü olmayan pointer’lar ya da genel alias/lifetime analizi bu prototipin kapsamı dışındadır. Analiz, None ataması ve sürekli akış içindeki tanınan doğrudan guard kalıbına odaklanır; pointer değerini güvenli kılan genel bir kanıt sistemi değildir.

## `@comptime` fonksiyonları

`@comptime` fonksiyonları compiler’ın allowlist’li AST evaluator’ında çağrı argümanları sabit olduğunda değerlendirilir. Python `eval`, `exec`, import veya kullanıcı kodunu genel Python interpreter’ında çalıştırma yoktur. Evaluator kapalı izin listesi kullandığından kabul edilmeyen AST işlemi derleme zamanı `VitrifyTypeError` üretir.

Desteklenen evaluator işlemleri:

- Sabit integer/string/bool değerleri, yerel değişken ataması ve geri dönüş.
- `+`, `-`, `*`, `//`, `%`, bitwise AND/OR/XOR ve shift işlemleri.
- Tekli `-`, `~`, `not`; tek karşılaştırma.
- `range`, `len`, `ord`, liste literal’ı ve listeye `append`.
- `for` döngüsü ve `if/else`.

Dosya sistemi, ağ, subprocess, import, attribute/method whitelist’i dışında çağrı, recursion, while, exception, closure/global erişimi ve keyfi side effect desteklenmez. Fonksiyon parametreleri çağrı anında sabit AST constant olmalıdır. Sonuç listesi literal `Array[T, N]` initializer’ına, scalar sonuç C literal’ına dönüşür.

## CRC32 kullanım örneği

`examples/comptime_crc32.py` gerçek reflected CRC-32 polinomu `0xEDB88320` ile 256 elemanlı lookup tablosu hesaplar. Tablo C’ye doğrudan sabit olarak gömülür:

```c
static const uint32_t CRC_TABLE[256] = {
    0x00000000U, 0x77073096U, 0xee0e612cU, 0x990951baU,
    /* ... toplam 256 değer ... */
};
static uint32_t CRC_VALUE = 0x628e866f;
```

CRC hesabı da build sırasında yapılır. Üretilen C’de tablo oluşturma `for` döngüsü bulunmaz. Runtime örneği sonucu seri console’a yazdırır.

```sh
vitrify build examples/comptime_crc32.py --target riscv64
vitrify run examples/comptime_crc32.py --target riscv64
```

Örnek QEMU çıktısı `CRC32(Vitrify) = 628e866f` biçimindedir. Değer Python `zlib.crc32(b"Vitrify")` sonucu olan `0x628e866f` ile aynıdır.
