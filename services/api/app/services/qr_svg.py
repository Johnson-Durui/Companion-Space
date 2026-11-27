"""Zero-dependency pure-Python ISO/IEC 18004 QR Code encoder (Byte mode, ECC-M, Versions 1-10)."""

from __future__ import annotations

# ISO/IEC 18004 Table 9 — Error Correction Level M parameters for Versions 1..10:
# version: (total_data_codewords, ec_per_block, group1_blocks, group1_data, group2_blocks, group2_data)
_VERSION_M_SPECS: dict[int, tuple[int, int, int, int, int, int]] = {
    1: (16, 10, 1, 16, 0, 0),
    2: (28, 16, 1, 28, 0, 0),
    3: (44, 26, 1, 44, 0, 0),
    4: (64, 18, 2, 32, 0, 0),
    5: (86, 24, 2, 43, 0, 0),
    6: (108, 16, 4, 27, 0, 0),
    7: (124, 18, 4, 31, 0, 0),
    8: (154, 22, 2, 38, 2, 39),
    9: (182, 22, 3, 36, 2, 37),
    10: (216, 26, 4, 43, 1, 44),
}

_ALIGNMENT_CENTERS: dict[int, tuple[int, ...]] = {
    1: (),
    2: (6, 18),
    3: (6, 22),
    4: (6, 26),
    5: (6, 30),
    6: (6, 34),
    7: (6, 22, 38),
    8: (6, 24, 42),
    9: (6, 26, 46),
    10: (6, 28, 50),
}

_REMAINDER_BITS: dict[int, int] = {
    1: 0, 2: 7, 3: 7, 4: 7, 5: 7, 6: 7, 7: 0, 8: 0, 9: 0, 10: 0,
}

# GF(256) with primitive polynomial 0x11D
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        root = _GF_EXP[i]
        nxt = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, root)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_generator(ec_count)
    reg = [0] * ec_count
    for byte in data:
        factor = byte ^ reg[0]
        reg = reg[1:] + [0]
        if factor:
            for i in range(ec_count):
                reg[i] ^= _gf_mul(gen[i + 1], factor)
    return reg


def _choose_version(byte_len: int) -> int:
    for version in range(1, 11):
        data_cap = _VERSION_M_SPECS[version][0]
        count_bits = 8 if version <= 9 else 16
        # 4-bit mode indicator + count_bits + payload bits
        needed_bits = 4 + count_bits + byte_len * 8
        if needed_bits <= data_cap * 8:
            return version
    raise ValueError(f"QR payload too long ({byte_len} bytes; max 213 bytes for ECC-M v10)")


def _encode_data_codewords(payload: bytes, version: int) -> list[int]:
    data_cap = _VERSION_M_SPECS[version][0]
    bits: list[int] = []

    def push(val: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((val >> shift) & 1)

    push(0b0100, 4)  # Byte mode
    push(len(payload), 8 if version <= 9 else 16)
    for b in payload:
        push(b, 8)

    cap_bits = data_cap * 8
    terminator = min(4, cap_bits - len(bits))
    push(0, terminator)
    while len(bits) % 8 != 0:
        bits.append(0)

    codewords = [
        int("".join(str(bit) for bit in bits[i : i + 8]), 2)
        for i in range(0, len(bits), 8)
    ]
    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(codewords) < data_cap:
        codewords.append(pad_bytes[pad_idx % 2])
        pad_idx += 1
    return codewords


def _interleave_blocks(data_codewords: list[int], version: int) -> list[int]:
    _, ec_per_block, g1_blocks, g1_data, g2_blocks, g2_data = _VERSION_M_SPECS[version]
    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    offset = 0
    for count, length in ((g1_blocks, g1_data), (g2_blocks, g2_data)):
        for _ in range(count):
            blk = data_codewords[offset : offset + length]
            offset += length
            data_blocks.append(blk)
            ec_blocks.append(_rs_remainder(blk, ec_per_block))

    out: list[int] = []
    max_data = max(len(b) for b in data_blocks)
    for i in range(max_data):
        for blk in data_blocks:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_per_block):
        for blk in ec_blocks:
            out.append(blk[i])
    return out


def _format_bits_m(mask_id: int) -> int:
    # ECC-M indicator is 0b00
    data = (0b00 << 3) | mask_id
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ (0x537 if (rem >> 9) & 1 else 0)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version: int) -> int:
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ (0x1F25 if (rem >> 11) & 1 else 0)
    return (version << 12) | rem


def _build_function_grid(version: int) -> tuple[list[list[bool]], list[list[bool]]]:
    size = 17 + 4 * version
    modules = [[False] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, dark: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            modules[r][c] = dark
            is_func[r][c] = True

    # Finder patterns + 1-module white separators
    for fr, fc in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = fr + dr, fc + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    ring = max(abs(dr - 3), abs(dc - 3))
                    dark = ring in (0, 1, 3)
                else:
                    dark = False
                set_func(r, c, dark)

    # Timing patterns
    for i in range(8, size - 8):
        dark = i % 2 == 0
        set_func(6, i, dark)
        set_func(i, 6, dark)

    # Alignment patterns
    centers = _ALIGNMENT_CENTERS[version]
    for ar in centers:
        for ac in centers:
            if is_func[ar][ac]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    ring = max(abs(dr), abs(dc))
                    set_func(ar + dr, ac + dc, ring in (0, 2))

    # Reserve format info areas + dark module
    for i in range(9):
        if i != 6:
            set_func(8, i, False)
            set_func(i, 8, False)
    for i in range(8):
        set_func(8, size - 1 - i, False)
    for i in range(7):
        set_func(size - 1 - i, 8, False)
    set_func(4 * version + 9, 8, True)

    # Version information blocks for Version >= 7
    if version >= 7:
        vbits = _version_bits(version)
        for i in range(18):
            bit = bool((vbits >> i) & 1)
            a = size - 11 + (i % 3)
            b = i // 3
            set_func(a, b, bit)
            set_func(b, a, bit)

    return modules, is_func


def _apply_format(modules: list[list[bool]], mask_id: int) -> None:
    size = len(modules)
    bits = _format_bits_m(mask_id)
    # Bit 14 is MSB, Bit 0 is LSB.
    # Copy 1 around top-left finder
    for i in range(6):
        modules[8][i] = bool((bits >> (14 - i)) & 1)
    modules[8][7] = bool((bits >> 8) & 1)
    modules[8][8] = bool((bits >> 7) & 1)
    modules[7][8] = bool((bits >> 6) & 1)
    for i in range(6):
        modules[5 - i][8] = bool((bits >> (5 - i)) & 1)

    # Copy 2 along bottom-left and top-right
    for i in range(7):
        modules[size - 1 - i][8] = bool((bits >> (14 - i)) & 1)
    for i in range(8):
        modules[8][size - 8 + i] = bool((bits >> (7 - i)) & 1)


def _place_codewords(
    modules: list[list[bool]],
    is_func: list[list[bool]],
    codewords: list[int],
    remainder_bits: int,
) -> None:
    size = len(modules)
    bit_stream: list[bool] = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            bit_stream.append(bool((cw >> shift) & 1))
    bit_stream.extend([False] * remainder_bits)

    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[row][c]:
                    modules[row][c] = bit_stream[bit_idx] if bit_idx < len(bit_stream) else False
                    bit_idx += 1
        col -= 2
        upward = not upward


def _mask_cond(mask_id: int, r: int, c: int) -> bool:
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask_id == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask_id == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _penalty_score(modules: list[list[bool]]) -> int:
    size = len(modules)
    penalty = 0

    # Rule 1: adjacent runs >= 5
    for r in range(size):
        run_color = modules[r][0]
        run_len = 1
        for c in range(1, size):
            if modules[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = modules[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)
    for c in range(size):
        run_color = modules[0][c]
        run_len = 1
        for r in range(1, size):
            if modules[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = modules[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    # Rule 2: 2x2 blocks of same color
    for r in range(size - 1):
        for c in range(size - 1):
            v = modules[r][c]
            if v == modules[r][c + 1] == modules[r + 1][c] == modules[r + 1][c + 1]:
                penalty += 3

    # Rule 3: finder-like patterns in rows & columns
    pat1 = (True, False, True, True, True, False, True, False, False, False, False)
    pat2 = (False, False, False, False, True, False, True, True, True, False, True)
    for r in range(size):
        row = modules[r]
        for c in range(size - 10):
            seg = tuple(row[c : c + 11])
            if seg == pat1 or seg == pat2:
                penalty += 40
    for c in range(size):
        for r in range(size - 10):
            seg = tuple(modules[r + k][c] for k in range(11))
            if seg == pat1 or seg == pat2:
                penalty += 40

    # Rule 4: dark/light balance
    dark = sum(1 for row in modules for cell in row if cell)
    total = size * size
    deviation = abs(dark * 20 - total * 10) // total
    penalty += deviation * 10
    return penalty


def encode_qr_modules(text: str) -> list[str]:
    """Encode UTF-8 text into a QR matrix represented as rows of '1' (dark) / '0' (light)."""
    payload = text.encode("utf-8")
    version = _choose_version(len(payload))
    data_cw = _encode_data_codewords(payload, version)
    full_cw = _interleave_blocks(data_cw, version)
    base_modules, is_func = _build_function_grid(version)
    _place_codewords(base_modules, is_func, full_cw, _REMAINDER_BITS[version])

    size = len(base_modules)
    best_grid: list[list[bool]] | None = None
    best_penalty = 10**9
    for mask_id in range(8):
        cand = [
            [
                (not base_modules[r][c]) if (not is_func[r][c] and _mask_cond(mask_id, r, c)) else base_modules[r][c]
                for c in range(size)
            ]
            for r in range(size)
        ]
        _apply_format(cand, mask_id)
        score = _penalty_score(cand)
        if score < best_penalty:
            best_penalty = score
            best_grid = cand

    assert best_grid is not None
    return ["".join("1" if cell else "0" for cell in row) for row in best_grid]
