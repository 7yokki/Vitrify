from vitrify import Array, addr_to_ptr, cast, fn_ptr, interrupt, ptr, u8, u32, u64, usize


message: ptr[u8] = "Vitrify"
id_table: Array[u64, 256]
handler_address: fn_ptr = cast(fn_ptr, interrupt_entry)
tick_count: u32 = 0


@interrupt
def interrupt_entry() -> void:
    pass


def core_features() -> u32:
    base: ptr[u8] = cast(ptr[u8], 0x10000000)
    legacy_video: ptr[u8] = addr_to_ptr(u8, 0xB8000)
    index: usize = 0
    message_length: usize = len(message)
    checksum: u32 = 0
    mask: u32 = 1
    mask |= 1 << 3
    mask &= ~2
    mask += 1
    mask -= 1
    while message[index] != 0:
        checksum += cast(u32, message[index])
        index += 1
    id_table[0] = handler_address
    tick_count += 1
    return checksum + message_length + mask + (base[0] & 0) + (legacy_video[0] & 0)


def main() -> u32:
    return 0
