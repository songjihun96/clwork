"""앱 아이콘(픽셀아트: 책상 앞 직원)을 표준 라이브러리만으로 만든다.

만드는 것: frontend/public/icon-192.png, icon-512.png, favicon.png, scripts/aiw.ico(바로가기용)
다시 만들기: backend/.venv/Scripts/python.exe scripts/make_icons.py
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 16x16 그림. 글자 하나가 한 칸.
ART = [
    "................",
    "................",
    "......hhhh......",
    ".....hhhhhh.....",
    ".....hssssh.....",
    ".....sesses.....",
    "......ssss......",
    "....bbbbbbbb....",
    "...bbbbbbbbbb...",
    "..mmmmmmmmmmmm..",
    "..mccccccccccm..",
    "..mcllccclllcm..",
    "..mccccccccccm..",
    "..mmmmmmmmmmmm..",
    "dddddddddddddddd",
    "..dd........dd..",
]
ART = [row.ljust(16, ".")[:16] for row in ART]
PAL = {
    ".": (0x12, 0x16, 0x2B),  # 배경(화면 --bg)
    "h": (0x3A, 0x2A, 0x22),  # 머리카락
    "s": (0xF2, 0xC6, 0x9B),  # 얼굴
    "e": (0x22, 0x22, 0x33),  # 눈
    "b": (0x3D, 0x6C, 0xF5),  # 옷(화면 --accent)
    "m": (0x2E, 0x37, 0x67),  # 모니터 테
    "c": (0x5A, 0x86, 0xFF),  # 모니터 화면
    "l": (0xE8, 0xEC, 0xFA),  # 화면 글줄
    "d": (0x8A, 0x5A, 0x3B),  # 책상
}


def png(size: int) -> bytes:
    cell = size / 16
    rows = []
    for y in range(size):
        r = bytearray([0])  # 필터 없음
        for x in range(size):
            r += bytes(PAL[ART[int(y / cell)][int(x / cell)]])
        rows.append(bytes(r))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def ico(sizes: list[int]) -> bytes:
    """PNG 를 담은 .ico (Windows Vista 이후 지원)."""
    imgs = [png(s) for s in sizes]
    head = struct.pack("<HHH", 0, 1, len(imgs))
    off = 6 + 16 * len(imgs)
    dirs, body = b"", b""
    for s, data in zip(sizes, imgs):
        dirs += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), off + len(body))
        body += data
    return head + dirs + body


def main() -> None:
    pub = ROOT / "frontend" / "public"
    pub.mkdir(parents=True, exist_ok=True)
    (pub / "icon-192.png").write_bytes(png(192))
    (pub / "icon-512.png").write_bytes(png(512))
    (pub / "favicon.png").write_bytes(png(32))
    (ROOT / "scripts" / "aiw.ico").write_bytes(ico([16, 32, 48, 256]))
    print("ok")


if __name__ == "__main__":
    main()
