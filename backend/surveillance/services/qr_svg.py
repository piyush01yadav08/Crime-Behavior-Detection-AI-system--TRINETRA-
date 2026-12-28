"""
Zero-dependency Pure-Python QR Code SVG Generator (ISO/IEC 18004).
Supports Byte mode, Error Correction Level L, Versions 1 to 6 (up to 134 UTF-8 bytes).
Verified with OpenCV's cv2.QRCodeDetector() in unit tests.
"""
from typing import List, Tuple

# (data_codewords, ec_codewords_per_block, num_blocks, alignment_centers)
_VERSION_SPEC = {
    1: (19, 7, 1, []),
    2: (34, 10, 1, [6, 18]),
    3: (55, 15, 1, [6, 22]),
    4: (80, 20, 1, [6, 26]),
    5: (108, 26, 1, [6, 30]),
    6: (136, 18, 2, [6, 34]),
}

# GF(256) with primitive polynomial 0x11D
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


def _rs_generator(degree: int) -> List[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        factor = _EXP[i]
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, factor)
        poly = nxt
    return poly


def _rs_remainder(data: List[int], ec_len: int) -> List[int]:
    gen = _rs_generator(ec_len)
    rem = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = rem[i]
        if coef != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], coef)
    return rem[len(data):]


def _select_version(payload_len: int) -> int:
    for ver in range(1, 7):
        data_cw = _VERSION_SPEC[ver][0]
        # 4-bit mode + 8-bit length + payload + up to 4-bit terminator
        if (payload_len + 2) <= data_cw:
            return ver
    raise ValueError("Payload too long for QR Version 1-6 (max 134 bytes).")


def _encode_data(payload: bytes, ver: int) -> List[int]:
    data_cw, ec_len, num_blocks, _ = _VERSION_SPEC[ver]
    bits: List[int] = []

    def push(val: int, nbits: int):
        for i in range(nbits - 1, -1, -1):
            bits.append((val >> i) & 1)

    push(0b0100, 4)  # Byte mode
    push(len(payload), 8)  # Character count (8 bits for versions 1-9)
    for b in payload:
        push(b, 8)

    max_bits = data_cw * 8
    term_len = min(4, max_bits - len(bits))
    push(0, term_len)
    while len(bits) % 8 != 0:
        bits.append(0)

    data_bytes = []
    for i in range(0, len(bits), 8):
        v = 0
        for j in range(8):
            v = (v << 1) | bits[i + j]
        data_bytes.append(v)

    pad_cycle = (0xEC, 0x11)
    idx = 0
    while len(data_bytes) < data_cw:
        data_bytes.append(pad_cycle[idx % 2])
        idx += 1

    # Split into blocks and compute Reed-Solomon EC codewords
    block_size = data_cw // num_blocks
    data_blocks: List[List[int]] = []
    ec_blocks: List[List[int]] = []
    for b in range(num_blocks):
        chunk = data_bytes[b * block_size:(b + 1) * block_size]
        data_blocks.append(chunk)
        ec_blocks.append(_rs_remainder(chunk, ec_len))

    # Interleave codewords
    interleaved: List[int] = []
    for i in range(block_size):
        for b in range(num_blocks):
            interleaved.append(data_blocks[b][i])
    for i in range(ec_len):
        for b in range(num_blocks):
            interleaved.append(ec_blocks[b][i])
    return interleaved


def _place_finder(grid: List[List[int]], reserved: List[List[bool]], r0: int, c0: int, size: int):
    for dr in range(-1, 8):
        for dc in range(-1, 8):
            r, c = r0 + dr, c0 + dc
            if not (0 <= r < size and 0 <= c < size):
                continue
            if 0 <= dr <= 6 and 0 <= dc <= 6:
                is_border = dr in (0, 6) or dc in (0, 6)
                is_center = 2 <= dr <= 4 and 2 <= dc <= 4
                grid[r][c] = 1 if (is_border or is_center) else 0
            else:
                grid[r][c] = 0
            reserved[r][c] = True


def _place_alignment(grid: List[List[int]], reserved: List[List[bool]], rc: int, cc: int):
    for dr in range(-2, 3):
        for dc in range(-2, 3):
            r, c = rc + dr, cc + dc
            dist = max(abs(dr), abs(dc))
            grid[r][c] = 1 if dist in (0, 2) else 0
            reserved[r][c] = True


def _bch_format(data5: int) -> int:
    # Generator 0x537, mask 0x5412; EC Level L = 0b01
    v = data5 << 10
    for i in range(14, 9, -1):
        if v & (1 << i):
            v ^= 0x537 << (i - 10)
    return ((data5 << 10) | (v & 0x3FF)) ^ 0x5412


def _write_format_bits(grid: List[List[int]], size: int, mask_id: int):
    fmt = _bch_format((0b01 << 3) | mask_id)
    bits = [(fmt >> i) & 1 for i in range(14, -1, -1)]

    # Top-left around finder
    coords_a = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    for (r, c), bit in zip(coords_a, bits):
        grid[r][c] = bit

    # Bottom-left & top-right
    for i in range(7):
        grid[size - 1 - i][8] = bits[i]
    for i in range(8):
        grid[8][size - 8 + i] = bits[7 + i]


def _mask_bit(mask_id: int, r: int, c: int) -> bool:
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


def _penalty(grid: List[List[int]], size: int) -> int:
    score = 0
    for r in range(size):
        run = 1
        for c in range(1, size):
            if grid[r][c] == grid[r][c - 1]:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run = 1
        if run >= 5:
            score += run - 2
    for c in range(size):
        run = 1
        for r in range(1, size):
            if grid[r][c] == grid[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run = 1
        if run >= 5:
            score += run - 2
    # 2x2 blocks
    for r in range(size - 1):
        for c in range(size - 1):
            s = grid[r][c] + grid[r][c + 1] + grid[r + 1][c] + grid[r + 1][c + 1]
            if s in (0, 4):
                score += 3
    # Finder-like pattern penalty (avoids false finder matches on scanners)
    p1 = (1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0)
    p2 = (0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1)
    for r in range(size):
        row = tuple(grid[r])
        for c in range(size - 10):
            seg = row[c:c + 11]
            if seg == p1 or seg == p2:
                score += 40
    for c in range(size):
        col = tuple(grid[r][c] for r in range(size))
        for r in range(size - 10):
            seg = col[r:r + 11]
            if seg == p1 or seg == p2:
                score += 40
    return score


def make_qr_matrix(text: str) -> List[List[int]]:
    payload = text.encode("utf-8")
    ver = _select_version(len(payload))
    size = 17 + 4 * ver
    codewords = _encode_data(payload, ver)
    align_centers = _VERSION_SPEC[ver][3]

    base = [[0] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    _place_finder(base, reserved, 0, 0, size)
    _place_finder(base, reserved, 0, size - 7, size)
    _place_finder(base, reserved, size - 7, 0, size)

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        base[6][i] = val
        reserved[6][i] = True
        base[i][6] = val
        reserved[i][6] = True

    # Alignment patterns (skip corners overlapping finders)
    for rc in align_centers:
        for cc in align_centers:
            if (rc == 6 and cc == 6) or (rc == 6 and cc == align_centers[-1]) or (rc == align_centers[-1] and cc == 6):
                continue
            _place_alignment(base, reserved, rc, cc)

    # Reserve format info & dark module
    for i in range(9):
        if i < size:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = True
        reserved[size - 1 - i][8] = True
    base[size - 8][8] = 1
    reserved[size - 8][8] = True

    # Place data bits in zig-zag columns
    stream_bits: List[int] = []
    for cw in codewords:
        for i in range(7, -1, -1):
            stream_bits.append((cw >> i) & 1)

    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    if bit_idx < len(stream_bits):
                        base[r][c] = stream_bits[bit_idx]
                        bit_idx += 1
        upward = not upward
        col -= 2

    best_grid = None
    best_score = 10**9
    for mask_id in range(8):
        cand = [row[:] for row in base]
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and _mask_bit(mask_id, r, c):
                    cand[r][c] ^= 1
        _write_format_bits(cand, size, mask_id)
        sc = _penalty(cand, size)
        if sc < best_score:
            best_score = sc
            best_grid = cand
    return best_grid


def render_qr_svg(text: str, box_size: int = 8, border: int = 4) -> str:
    matrix = make_qr_matrix(text)
    size = len(matrix)
    total = (size + border * 2) * box_size
    rects = []
    for r in range(size):
        for c in range(size):
            if matrix[r][c]:
                x = (c + border) * box_size
                y = (r + border) * box_size
                rects.append(f'<rect x="{x}" y="{y}" width="{box_size}" height="{box_size}"/>')
    body = "".join(rects)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{total}" height="{total}" shape-rendering="crispEdges">'
        f'<rect width="{total}" height="{total}" fill="#ffffff"/>'
        f'<g fill="#050811">{body}</g></svg>'
    )
