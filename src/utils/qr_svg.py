"""
qr_svg.py — Saf Python, bağımlılıksız ISO/IEC 18004 QR Kod SVG üreticisi (Sürüm 1–10, Byte modu, ECC-M).

UYAP UDF alt bilgisindeki doğrulama kodu (uyapdogrulamakodu / webID) için
istemci tarafında keskin vektörel <svg> QR kodu üretir.
"""

from __future__ import annotations

import html as _html
import logging

_logger = logging.getLogger("EypPort")

# Sürüm 1..10 için ECC Level M (total_codewords, ec_per_block, num_blocks_g1, data_cw_g1, num_blocks_g2, data_cw_g2)
_VERSION_TABLE_M: dict[int, tuple[int, int, int, int, int, int]] = {
    1:  (26,  10, 1, 16, 0, 0),
    2:  (44,  16, 1, 28, 0, 0),
    3:  (70,  26, 1, 44, 0, 0),
    4:  (100, 18, 2, 32, 0, 0),
    5:  (134, 24, 2, 43, 0, 0),
    6:  (172, 16, 4, 27, 0, 0),
    7:  (196, 18, 4, 31, 0, 0),
    8:  (242, 22, 2, 38, 2, 39),
    9:  (292, 22, 3, 36, 2, 37),
    10: (346, 26, 4, 43, 1, 44),
}

_ALIGNMENT_POSITIONS: dict[int, list[int]] = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
}

# GF(256) log / antilog tabloları (polinom 0x11D)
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
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        root = _EXP[i]
        nxt = [0] * (len(poly) + 1)
        for j, c in enumerate(poly):
            nxt[j] ^= c
            nxt[j + 1] ^= _gf_mul(c, root)
        poly = nxt
    return poly


def _rs_encode(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator(ec_len)
    rem = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = rem[i]
        if coef != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], coef)
    return rem[len(data):]


def _format_bits_m(mask: int) -> int:
    """ECC M (00) + mask (3 bit) için 15-bit BCH + XOR 0x5412 format bilgisi."""
    data = (0b00 << 3) | (mask & 0b111)
    rem = data << 10
    for i in range(14, 9, -1):
        if rem & (1 << i):
            rem ^= 0x537 << (i - 10)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version: int) -> int:
    """Sürüm >= 7 için 18-bit Golay sürüm bilgisi."""
    rem = version << 12
    for i in range(17, 11, -1):
        if rem & (1 << i):
            rem ^= 0x1F25 << (i - 12)
    return (version << 12) | rem


def _select_version(byte_len: int) -> int:
    for v in range(1, 11):
        _, _, n1, d1, n2, d2 = _VERSION_TABLE_M[v]
        total_data_cw = n1 * d1 + n2 * d2
        count_bits = 8 if v <= 9 else 16
        capacity_bytes = (total_data_cw * 8 - 4 - count_bits) // 8
        if byte_len <= capacity_bytes:
            return v
    raise ValueError("QR payload too long for versions 1-10")


def _encode_codewords(payload: bytes, version: int) -> list[int]:
    _, ec_len, n1, d1, n2, d2 = _VERSION_TABLE_M[version]
    total_data_cw = n1 * d1 + n2 * d2
    bits: list[int] = []

    def push_bits(val: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((val >> shift) & 1)

    # Byte mode (0100)
    push_bits(0b0100, 4)
    push_bits(len(payload), 8 if version <= 9 else 16)
    for b in payload:
        push_bits(b, 8)

    # Terminator & byte padding
    max_bits = total_data_cw * 8
    term = min(4, max_bits - len(bits))
    push_bits(0, term)
    while len(bits) % 8 != 0:
        bits.append(0)

    data_cw = [0] * (len(bits) // 8)
    for i in range(len(data_cw)):
        v = 0
        for b in bits[i * 8:(i + 1) * 8]:
            v = (v << 1) | b
        data_cw[i] = v

    pad_bytes = (0xEC, 0x11)
    pi = 0
    while len(data_cw) < total_data_cw:
        data_cw.append(pad_bytes[pi & 1])
        pi += 1

    # Split into blocks and interleave
    blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    offset = 0
    for count, size in ((n1, d1), (n2, d2)):
        for _ in range(count):
            blk = data_cw[offset:offset + size]
            offset += size
            blocks.append(blk)
            ec_blocks.append(_rs_encode(blk, ec_len))

    result: list[int] = []
    max_d = max(len(b) for b in blocks)
    for i in range(max_d):
        for b in blocks:
            if i < len(b):
                result.append(b[i])
    for i in range(ec_len):
        for eb in ec_blocks:
            result.append(eb[i])
    return result


def _build_matrix(payload: bytes) -> list[list[int]]:
    version = _select_version(len(payload))
    size = 17 + 4 * version
    codewords = _encode_codewords(payload, version)

    # None = boş veri hücresi, 0/1 = sabit fonksiyon deseni
    mat: list[list[int | None]] = [[None] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_fn(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            mat[r][c] = val
            is_func[r][c] = True

    def place_finder(r0: int, c0: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    v = 1 if (dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)) else 0
                else:
                    v = 0
                set_fn(r, c, v)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Alignment patterns
    aligns = _ALIGNMENT_POSITIONS[version]
    for r0 in aligns:
        for c0 in aligns:
            if is_func[r0][c0]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    v = 1 if (max(abs(dr), abs(dc)) in (0, 2)) else 0
                    set_fn(r0 + dr, c0 + dc, v)

    # Timing patterns
    for i in range(8, size - 8):
        bit = 1 if (i % 2 == 0) else 0
        if not is_func[6][i]:
            set_fn(6, i, bit)
        if not is_func[i][6]:
            set_fn(i, 6, bit)

    # Dark module & format info placeholders
    for i in range(9):
        if not is_func[8][i]:
            set_fn(8, i, 0)
        if not is_func[i][8]:
            set_fn(i, 8, 0)
    for i in range(8):
        set_fn(8, size - 1 - i, 0)
    for i in range(7):
        set_fn(size - 1 - i, 8, 0)
    set_fn(size - 8, 8, 1)

    # Version info (>= 7)
    if version >= 7:
        vbits = _version_bits(version)
        for i in range(18):
            bit = (vbits >> i) & 1
            r = i // 3
            c = size - 11 + (i % 3)
            set_fn(r, c, bit)
            set_fn(c, r, bit)

    # Place data bits in zig-zag order
    bit_stream = []
    for cw in codewords:
        for s in range(7, -1, -1):
            bit_stream.append((cw >> s) & 1)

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
                if not is_func[r][c]:
                    mat[r][c] = bit_stream[bi] if bi < len(bit_stream) else 0
                    bi += 1
        col -= 2
        up = not up

    def apply_format(grid: list[list[int]], mask_id: int) -> None:
        fb = _format_bits_m(mask_id)
        for i in range(6):
            grid[8][i] = (fb >> (14 - i)) & 1
        grid[8][7] = (fb >> 8) & 1
        grid[8][8] = (fb >> 7) & 1
        grid[7][8] = (fb >> 6) & 1
        for i in range(6):
            grid[5 - i][8] = (fb >> (5 - i)) & 1
        for i in range(8):
            grid[8][size - 1 - i] = (fb >> i) & 1
        for i in range(7):
            grid[size - 1 - i][8] = (fb >> (14 - i)) & 1

    def mask_cond(m: int, r: int, c: int) -> bool:
        if m == 0: return (r + c) % 2 == 0
        if m == 1: return r % 2 == 0
        if m == 2: return c % 3 == 0
        if m == 3: return (r + c) % 3 == 0
        if m == 4: return ((r // 2) + (c // 3)) % 2 == 0
        if m == 5: return ((r * c) % 2) + ((r * c) % 3) == 0
        if m == 6: return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
        return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0

    def penalty(grid: list[list[int]]) -> int:
        score = 0
        # Rule 1: 5+ same-color runs
        for r in range(size):
            run_c = grid[r][0]
            run_l = 1
            for c in range(1, size):
                if grid[r][c] == run_c:
                    run_l += 1
                else:
                    if run_l >= 5:
                        score += 3 + (run_l - 5)
                    run_c = grid[r][c]
                    run_l = 1
            if run_l >= 5:
                score += 3 + (run_l - 5)
        for c in range(size):
            run_c = grid[0][c]
            run_l = 1
            for r in range(1, size):
                if grid[r][c] == run_c:
                    run_l += 1
                else:
                    if run_l >= 5:
                        score += 3 + (run_l - 5)
                    run_c = grid[r][c]
                    run_l = 1
            if run_l >= 5:
                score += 3 + (run_l - 5)
        # Rule 2: 2x2 blocks
        for r in range(size - 1):
            for c in range(size - 1):
                v = grid[r][c]
                if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                    score += 3
        # Rule 3: Finder-like patterns (10111010000 or 00001011101)
        pat_a = (1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0)
        pat_b = (0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1)
        for r in range(size):
            row = grid[r]
            for c in range(size - 10):
                seg = tuple(row[c:c + 11])
                if seg == pat_a or seg == pat_b:
                    score += 40
        for c in range(size):
            for r in range(size - 10):
                seg = tuple(grid[r + k][c] for k in range(11))
                if seg == pat_a or seg == pat_b:
                    score += 40
        # Rule 4: Dark/light balance deviation from 50%
        dark = sum(sum(row) for row in grid)
        total = size * size
        percent = (dark * 100) / total if total else 50.0
        k = int(abs(percent - 50.0) // 5)
        score += k * 10
        return score

    best_grid: list[list[int]] = []
    best_score = 10**9
    for m in range(8):
        cand = [
            [
                (mat[r][c] ^ (1 if (not is_func[r][c] and mask_cond(m, r, c)) else 0))  # type: ignore[operator]
                for c in range(size)
            ]
            for r in range(size)
        ]
        apply_format(cand, m)
        sc = penalty(cand)
        if sc < best_score:
            best_score = sc
            best_grid = cand
    return best_grid


def generate_qr_svg(data: str, quiet_zone: int = 4, css_class: str = "udf-validation-qr") -> str:
    """Verilen metin için ISO/IEC 18004 uyumlu (quiet_zone=4) tek <path>'li QR SVG döndürür."""
    text = (data or "").strip()
    if not text:
        return ""
    try:
        matrix = _build_matrix(text.encode("utf-8"))
    except Exception as exc:
        _logger.warning("[qr_svg] QR kod üretilemedi (uzunluk=%d): %s", len(text), exc)
        return ""
    n = len(matrix)
    qz = max(0, int(quiet_zone))
    vb = n + 2 * qz
    cmds: list[str] = []
    for r, row in enumerate(matrix):
        c = 0
        while c < n:
            if row[c]:
                start = c
                while c < n and row[c]:
                    c += 1
                cmds.append(f"M{start + qz},{r + qz}h{c - start}v1h-{c - start}z")
            else:
                c += 1
    path_d = "".join(cmds)
    safe_class = _html.escape(css_class or "udf-validation-qr", quote=True)
    return (
        f'<svg class="{safe_class}" xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {vb} {vb}" shape-rendering="crispEdges" aria-label="UYAP Doğrulama QR Kodu">'
        f'<rect width="{vb}" height="{vb}" fill="#ffffff"/>'
        f'<path d="{path_d}" fill="#111111"/>'
        f'</svg>'
    )
