from vitrify import Array, comptime, u32
from vitrify.sdk.console import print

@comptime
def crc_table() -> Array[u32, 256]:
    values = []
    for n in range(256):
        c = n
        for _ in range(8):
            if c & 1:
                c = (c >> 1) ^ 0xEDB88320
            else:
                c = c >> 1
        values.append(c)
    return values

@comptime
def crc32(text: str) -> u32:
    table = []
    for n in range(256):
        c = n
        for _ in range(8):
            if c & 1:
                c = (c >> 1) ^ 0xEDB88320
            else:
                c = c >> 1
        table.append(c)
    crc = 0xFFFFFFFF
    for i in range(len(text)):
        crc = table[(crc ^ ord(text[i])) & 0xFF] ^ (crc >> 8)
    return crc ^ 0xFFFFFFFF

CRC_TABLE: Array[u32, 256] = crc_table()
CRC_VALUE: u32 = crc32("Vitrify")


def main() -> int:
    if CRC_TABLE[0]:
        return 1
    if CRC_VALUE ^ 0x628E866F:
        return 1
    print("CRC32(Vitrify) = 628e866f\n")
    return 0
