# 01 — Dil başvurusu

Vitrify, Python AST’sinin doğrulanmış bir bölümünü alır. Parser kaynak dosyasını `ast` ile okur, izin verilmeyen düğümlere dosya ve satır numarası taşıyan hata verir. Her çalışma zamanı değişkeni önceden tür açıklaması almalıdır.

## Türler

| Python yazımı | C karşılığı | Kullanım |
|---|---|---|
| `u8`, `u16`, `u32`, `u64` | `uint8_t` ... `uint64_t` | Sabit genişlikli unsigned tamsayılar. |
| `int` | `int` | C tamsayısı; özellikle `main` giriş noktası için kullanılır. |
| `usize` | `size_t` | Hedef adres genişliğine uygun indeks/boyut. |
| `bool` | `bool` | C99 boolean. |
| `ptr[T]` | `T *` | Tipli pointer. |
| `Array[T, N]` | `T name[N]` | Modül veya fonksiyon kapsamındaki sabit boyutlu dizi. `N` pozitif sabit tamsayı olmalıdır. |
| `fn_ptr` | `uintptr_t` | Fonksiyon adresi saklamak için tamsayı tabanlı tip. |
| `void` | `void` | Fonksiyon dönüş tipi. |

Örnek:

```python
from vitrify import Array, ptr, u8, u32, usize

message: ptr[u8] = "Vitrify"
values: Array[u32, 4]


def first_nonzero(items: ptr[u32], count: usize) -> u32:
    i: usize = 0
    while i < count:
        if items[i] != 0:
            return items[i]
        i += 1
    return 0
```

Bu örnekte pointer dereference bounds-check edilmez; pointer uzunluğu tipte bulunmaz. Bounds koruması `Array[T, N]` için uygulanır.

## Fonksiyonlar ve ifadeler

Fonksiyonların dönüş tipi ve tüm parametre türleri zorunludur. Varsayılan parametre, `*args`, `**kwargs`, keyword-only ve değişken sayıda parametre desteklenmez.

Desteklenen ifadeler arasında sabitler, isimler, aritmetik ve bitwise işlemler, karşılaştırmalar, `and`/`or`, doğrudan fonksiyon çağrıları, attribute tabanlı izinli SDK çağrıları ve subscript bulunur. Desteklenen bileşik atamalar `+=`, `-=`, `*=`, `/=`, `%=`, `&=`, `|=`, `^=`, `<<=`, `>>=` biçimleridir.

```python
from vitrify import u32


def arithmetic(x: u32) -> u32:
    mask: u32 = 1
    mask |= 1 << 3
    mask &= ~2
    return x ^ mask
```

## Kontrol akışı

`if`/`else`, `while`, `return` ve `pass` desteklenir. `while-else`, `for-else`, `break`, `continue`, `try/except`, `yield` ve generator’lar desteklenmez. Runtime `for` döngüsü normal Vitrify fonksiyonlarında desteklenmez. `for` yalnızca `@comptime` fonksiyonlarının allowlist’inde kabul edilir.

```python
from vitrify import u32


def sum_to(n: u32) -> u32:
    i: u32 = 0
    total: u32 = 0
    while i < n:
        total += i
        i += 1
    return total
```

## Global/statik değişkenler ve yapılar

Modül seviyesindeki tür açıklamalı değişkenler C `static` nesnelerine dönüşür. Sabit dizi bildirimi `buffer: Array[u8, 32]` biçimindedir. Basit başlangıç değeri ve desteklenen statik initializer’lar codegen tarafından C initializer’a çevrilir.

`@dataclass`, `@packed` ve `@align(N)` ile sınıf alanlarından C struct üretilir. Kalıtım ve sınıf içindeki metotlar bu Vitrify alt kümesinde yoktur.

```python
from vitrify import u8, u32
from vitrify import dataclass

@dataclass
class Header:
    kind: u8
    length: u32
```

## String ve dizi işlemleri

String literal’ları NUL sonlandırılmış C string olarak üretilir ve tipli pointer bekleyen donanım API’lerinde `ptr[u8]` gibi kullanılabilir. `len(s)`, `vitrify_strlen` adlı libc gerektirmeyen helper’a çevrilir. `s[i]` C byte indekslemesidir; karakter kodlaması/Unicode semantiği uygulanmaz.

`Array[T, N]` için sabit integer indeks sınır dışındaysa parser derleme hatası verir. Dinamik indeks için varsayılan güvenli codegen şu kalıba denk kontrol ekler:

```c
size_t _vitrify_idx = (size_t)(i);
if (_vitrify_idx >= 4) { __builtin_trap(); }
arr[_vitrify_idx];
```

Sabit indeks kontrol hatası `VitrifyTypeError` olarak dosya ve satırla raporlanır. Ayrı bir `VitrifyBoundsError` sınıfı tanımlı değildir.

## Importlar

Parser doğrudan `from vitrify import ...` runtime sembollerine ve tanınan `vitrify.sdk` modüllerine izin verir. Alias kullanımı ve keyfi Python modül importları desteklenmez. Donanım importlarının Python implementasyonları IDE/type annotation yüzeyidir; çağrılar host üzerinde donanım erişimi yapmaz.

## Desteklenmeyen dinamik Python yapıları

| Yapı | Durum / alternatif |
|---|---|
| `list`, `dict`, `set` runtime kullanımı | Desteklenmez. Sabit bellek için `Array[T, N]` kullanın. |
| List comprehension, generator, lambda | Desteklenmez. |
| `append` | Yalnızca izinli `@comptime` evaluator içinde yerel listeye uygulanabilir. Runtime’da yoktur. |
| `for` | Runtime fonksiyonda yoktur; yalnızca comptime değerlendirmede sınırlı biçimde vardır. |
| Exceptions, context managers | Genel Python biçimleri yoktur. Sadece `with virtual_space(pt):` SDK biçimi tanınır. |
| Reflection, dynamic import, metaclass, inheritance | Desteklenmez. |
| Chained comparison / chained assignment | Desteklenmez. |
| Heap tahsisi ve Python object modeli | Runtime sağlamaz. |

Parser reddettiği örnekler için `VitrifySyntaxError` veya `VitrifyTypeError` üretir. Hata mesajında kaynak dosyası ve satır bulunur.
