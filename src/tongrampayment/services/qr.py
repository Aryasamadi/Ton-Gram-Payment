"""Pure-Python QR Code encoder (ISO/IEC 18004, Byte mode, Error Correction Level L, versions 1-10).

Zero external dependencies: renders crisp inline SVG (for Web Checkout) and 1-bit grayscale PNG
(via stdlib zlib/struct, for Telegram sendPhoto). Supports UTF-8 payloads up to 271 bytes.
"""
from __future__ import annotations

import struct
import zlib

# (version, total_codewords, ec_cw_per_block, group1_blocks, group1_data_cw, group2_blocks, group2_data_cw, align_pos)
_VERSIONS: tuple[tuple[int, int, int, int, int, int, int, tuple[int, ...]], ...] = (
    (1, 26, 7, 1, 19, 0, 0, ()),
    (2, 44, 10, 1, 34, 0, 0, (6, 18)),
    (3, 70, 15, 1, 55, 0, 0, (6, 22)),
    (4, 100, 20, 1, 80, 0, 0, (6, 26)),
    (5, 134, 26, 1, 108, 0, 0, (6, 30)),
    (6, 172, 18, 2, 68, 0, 0, (6, 34)),
    (7, 196, 20, 2, 78, 0, 0, (6, 22, 38)),
    (8, 242, 24, 2, 97, 0, 0, (6, 24, 42)),
    (9, 292, 30, 2, 116, 0, 0, (6, 26, 46)),
    (10, 346, 18, 2, 68, 2, 69, (6, 28, 50)),
)

# Precomputed GF(256) exp/log tables with primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11D).
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        root = _EXP[i]
        for j, c in enumerate(poly):
            nxt[j] ^= c
            nxt[j + 1] ^= _gf_mul(c, root)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator(ec_len)
    rem = [0] * ec_len
    for b in data:
        factor = b ^ rem.pop(0)
        rem.append(0)
        if factor:
            for i in range(ec_len):
                rem[i] ^= _gf_mul(gen[i + 1], factor)
    return rem


def _bch_format(ec_bits: int, mask: int) -> int:
    data = (ec_bits << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _bch_version(ver: int) -> int:
    rem = ver
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
    return (ver << 12) | rem


def _choose_version(byte_len: int) -> tuple[int, int, int, int, int, int, int, tuple[int, ...]]:
    for spec in _VERSIONS:
        ver, _tot, _ec, b1, d1, b2, d2, _al = spec
        data_cw = b1 * d1 + b2 * d2
        cc_bits = 8 if ver <= 9 else 16
        cap_bytes = (data_cw * 8 - 4 - cc_bits) // 8
        if byte_len <= cap_bytes:
            return spec
    raise ValueError("QR payload too long (max 271 UTF-8 bytes)")


def _encode_codewords(payload: bytes, spec: tuple[int, int, int, int, int, int, int, tuple[int, ...]]) -> list[int]:
    ver, _tot, ec_len, b1, d1, b2, d2, _al = spec
    data_cw = b1 * d1 + b2 * d2
    bits: list[int] = []

    def push(val: int, width: int) -> None:
        for i in range(width - 1, -1, -1):
            bits.append((val >> i) & 1)

    push(0b0100, 4)  # Byte mode
    push(len(payload), 8 if ver <= 9 else 16)
    for b in payload:
        push(b, 8)
    # Terminator & byte alignment
    rem_bits = data_cw * 8 - len(bits)
    push(0, min(4, rem_bits))
    if len(bits) % 8:
        push(0, 8 - (len(bits) % 8))
    cws = [int("".join(str(x) for x in bits[i:i + 8]), 2) for i in range(0, len(bits), 8)]
    pad = (0xEC, 0x11)
    pi = 0
    while len(cws) < data_cw:
        cws.append(pad[pi])
        pi ^= 1
    # Split into blocks and interleave
    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    pos = 0
    for count, size in ((b1, d1), (b2, d2)):
        for _ in range(count):
            blk = cws[pos:pos + size]
            pos += size
            data_blocks.append(blk)
            ec_blocks.append(_rs_remainder(blk, ec_len))
    out: list[int] = []
    max_d = max(len(b) for b in data_blocks)
    for i in range(max_d):
        for blk in data_blocks:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_len):
        for blk in ec_blocks:
            out.append(blk[i])
    return out


def encode_matrix(text: str) -> list[list[bool]]:
    """Return a square boolean matrix (True = dark module) for ``text``."""
    payload = text.encode("utf-8")
    spec = _choose_version(len(payload))
    ver, _tot, _ec, _b1, _d1, _b2, _d2, aligns = spec
    size = 17 + 4 * ver
    grid: list[list[bool | None]] = [[None] * size for _ in range(size)]
    func = [[False] * size for _ in range(size)]

    def set_fn(r: int, c: int, val: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            grid[r][c] = val
            func[r][c] = True

    # Finder patterns + separators
    for fr, fc in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = fr + dr, fc + dc
                if 0 <= r < size and 0 <= c < size:
                    dark = (0 <= dr <= 6 and 0 <= dc <= 6 and (
                        dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                    ))
                    set_fn(r, c, dark)

    # Alignment patterns
    for ar in aligns:
        for ac in aligns:
            if func[ar][ac]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    set_fn(ar + dr, ac + dc, dark)

    # Timing patterns
    for i in range(8, size - 8):
        if not func[6][i]:
            set_fn(6, i, i % 2 == 0)
        if not func[i][6]:
            set_fn(i, 6, i % 2 == 0)

    # Dark module & reserve format info
    set_fn(size - 8, 8, True)
    for i in range(9):
        if not func[8][i]:
            func[8][i] = True
        if not func[i][8]:
            func[i][8] = True
    for i in range(8):
        func[8][size - 1 - i] = True
        func[size - 1 - i][8] = True

    # Version info (ver >= 7)
    if ver >= 7:
        vbits = _bch_version(ver)
        for i in range(18):
            bit = bool((vbits >> i) & 1)
            r, c = i // 3, size - 11 + (i % 3)
            set_fn(r, c, bit)
            set_fn(c, r, bit)

    # Place data bits in zig-zag columns
    codewords = _encode_codewords(payload, spec)
    bits = [(cw >> i) & 1 for cw in codewords for i in range(7, -1, -1)]
    bi = 0
    col = size - 1
    up = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not func[r][c]:
                    grid[r][c] = bool(bits[bi]) if bi < len(bits) else False
                    bi += 1
        col -= 2
        up = not up

    # Evaluate masks 0..7 and pick lowest penalty
    masks = (
        lambda r, c: (r + c) % 2 == 0,
        lambda r, c: r % 2 == 0,
        lambda r, c: c % 3 == 0,
        lambda r, c: (r + c) % 3 == 0,
        lambda r, c: (r // 2 + c // 3) % 2 == 0,
        lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
        lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
        lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
    )

    best_score = 10 ** 9
    best_mat: list[list[bool]] = []
    for m_idx, m_fn in enumerate(masks):
        mat = [[bool(grid[r][c]) ^ (not func[r][c] and m_fn(r, c)) for c in range(size)] for r in range(size)]
        fb = _bch_format(0b01, m_idx)  # EC Level L = 01
        # Write format bits
        for i in range(6):
            mat[8][i] = bool((fb >> (14 - i)) & 1)
        mat[8][7] = bool((fb >> 8) & 1)
        mat[8][8] = bool((fb >> 7) & 1)
        mat[7][8] = bool((fb >> 6) & 1)
        for i in range(6):
            mat[5 - i][8] = bool((fb >> (5 - i)) & 1)
        for i in range(7):
            mat[size - 1 - i][8] = bool((fb >> (14 - i)) & 1)
        for i in range(8):
            mat[8][size - 8 + i] = bool((fb >> (7 - i)) & 1)
        score = _penalty(mat)
        if score < best_score:
            best_score = score
            best_mat = mat
    return best_mat


def _penalty(mat: list[list[bool]]) -> int:
    n = len(mat)
    score = 0
    for r in range(n):
        run = 1
        for c in range(1, n):
            if mat[r][c] == mat[r][c - 1]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    for c in range(n):
        run = 1
        for r in range(1, n):
            if mat[r][c] == mat[r - 1][c]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    for r in range(n - 1):
        for c in range(n - 1):
            v = mat[r][c]
            if v == mat[r][c + 1] == mat[r + 1][c] == mat[r + 1][c + 1]:
                score += 3
    dark = sum(1 for row in mat for v in row if v)
    k = abs(dark * 20 - n * n * 10) // (n * n)
    score += k * 10
    return score


def qr_svg(text: str, *, scale: int = 5, border: int = 3) -> str:
    """Render ``text`` as a compact inline SVG QR code."""
    mat = encode_matrix(text)
    n = len(mat)
    dim = (n + 2 * border) * scale
    paths = []
    for r, row in enumerate(mat):
        y = (r + border) * scale
        for c, dark in enumerate(row):
            if dark:
                x = (c + border) * scale
                paths.append(f"M{x},{y}h{scale}v{scale}h-{scale}z")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" width="{dim}" height="{dim}" '
            f'shape-rendering="crispEdges"><rect width="100%" height="100%" fill="#fff"/>'
            f'<path fill="#000" d="{"".join(paths)}"/></svg>')


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def qr_png(text: str, *, scale: int = 8, border: int = 4) -> bytes:
    """Render ``text`` as a grayscale PNG image (bytes), suitable for Telegram sendPhoto."""
    mat = encode_matrix(text)
    n = len(mat)
    dim = (n + 2 * border) * scale
    white_row = b"\x00" + b"\xff" * dim
    rows = [white_row] * (border * scale)
    pad = b"\xff" * (border * scale)
    for row in mat:
        line = bytearray(b"\x00")
        line.extend(pad)
        for dark in row:
            line.extend((b"\x00" if dark else b"\xff") * scale)
        line.extend(pad)
        bline = bytes(line)
        rows.extend([bline] * scale)
    rows.extend([white_row] * (border * scale))
    raw = b"".join(rows)
    ihdr = struct.pack(">IIBBBBB", dim, dim, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"IDAT", zlib.compress(raw, 6))
            + _png_chunk(b"IEND", b""))
