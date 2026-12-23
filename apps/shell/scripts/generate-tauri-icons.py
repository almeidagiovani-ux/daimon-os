from __future__ import annotations

import math
from pathlib import Path
import struct
import zlib


ICON_DIRECTORY = Path(__file__).resolve().parents[1] / "src-tauri" / "icons"
SCALE = 4


def inside_rounded_square(x: float, y: float) -> bool:
    radius = 0.22
    nearest_x = min(max(x, radius), 1.0 - radius)
    nearest_y = min(max(y, radius), 1.0 - radius)
    return (x - nearest_x) ** 2 + (y - nearest_y) ** 2 <= radius**2


def in_ring(distance: float, radius: float, thickness: float) -> bool:
    return abs(distance - radius) <= thickness / 2


def in_ellipse_ring(x: float, y: float, angle: float) -> bool:
    dx = x - 0.5
    dy = y - 0.5
    cosine = math.cos(angle)
    sine = math.sin(angle)
    along = dx * cosine + dy * sine
    across = -dx * sine + dy * cosine
    value = math.sqrt((along / 0.30) ** 2 + (across / 0.16) ** 2)
    return abs(value - 1) <= 0.008


def sample(x: float, y: float) -> tuple[int, int, int, int]:
    if not inside_rounded_square(x, y):
        return (0, 0, 0, 0)
    color = (24, 24, 21, 255)
    if in_ring(math.hypot(x - 0.5, y - 0.5), 0.342, 0.009):
        color = (182, 142, 69, 255)
    if in_ellipse_ring(x, y, math.pi / 4) or in_ellipse_ring(x, y, -math.pi / 4):
        color = (231, 189, 97, 230)
    for dot_x, dot_y, radius in ((0.68, 0.32, 0.030), (0.32, 0.68, 0.030), (0.5, 0.5, 0.022)):
        if math.hypot(x - dot_x, y - dot_y) <= radius:
            color = (241, 211, 141, 255)
    return color


def png_chunk(kind: bytes, payload: bytes) -> bytes:
    checksum = zlib.crc32(kind + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)


def make_png(size: int) -> bytes:
    high_size = size * SCALE
    high = bytearray(high_size * high_size * 4)
    for y in range(high_size):
        normalized_y = (y + 0.5) / high_size
        for x in range(high_size):
            normalized_x = (x + 0.5) / high_size
            pixel = sample(normalized_x, normalized_y)
            offset = (y * high_size + x) * 4
            high[offset : offset + 4] = bytes(pixel)

    pixels = bytearray(size * size * 4)
    sample_count = SCALE * SCALE
    for y in range(size):
        for x in range(size):
            totals = [0, 0, 0, 0]
            for sub_y in range(SCALE):
                for sub_x in range(SCALE):
                    high_offset = ((y * SCALE + sub_y) * high_size + x * SCALE + sub_x) * 4
                    for channel in range(4):
                        totals[channel] += high[high_offset + channel]
            offset = (y * size + x) * 4
            pixels[offset : offset + 4] = bytes(round(value / sample_count) for value in totals)

    rows = bytearray()
    stride = size * 4
    for y in range(size):
        rows.append(0)
        rows.extend(pixels[y * stride : (y + 1) * stride])
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header) + png_chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + png_chunk(b"IEND", b"")


def make_ico(images: list[tuple[int, bytes]]) -> bytes:
    directory_header = struct.pack("<HHH", 0, 1, len(images))
    entries = bytearray()
    payload = bytearray()
    first_offset = 6 + 16 * len(images)
    for size, png in images:
        entries.extend(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), first_offset + len(payload)))
        payload.extend(png)
    return directory_header + entries + payload


def main() -> None:
    ICON_DIRECTORY.mkdir(parents=True, exist_ok=True)
    images = {size: make_png(size) for size in (32, 128, 256)}
    (ICON_DIRECTORY / "32x32.png").write_bytes(images[32])
    (ICON_DIRECTORY / "128x128.png").write_bytes(images[128])
    (ICON_DIRECTORY / "128x128@2x.png").write_bytes(images[256])
    (ICON_DIRECTORY / "icon.ico").write_bytes(make_ico([(32, images[32]), (128, images[128]), (256, images[256])]))


if __name__ == "__main__":
    main()
