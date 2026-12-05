"""Extra image checks used in CTFs: zsteg-style LSB sweeps, appended data,
embedded files, PNG chunk inspection (including the wrong-height trick),
strings and single bit plane rendering (stegsolve style)."""

import io
import re
import struct
import zlib

import numpy as np
from PIL import Image

from .encodings import FILE_SIGNATURES, detect_file_type
from .scoring import find_flags, is_known_flag

MAX_SCAN_BYTES = 64 * 1024
MAX_FILE_BYTES = 32 * 1024 * 1024
TERMINATOR = b"####"


def _read(path):
    with open(path, "rb") as f:
        return f.read(MAX_FILE_BYTES)


def _preview(data, n=200):
    text = data[:n].decode("latin-1")
    return "".join(c if 32 <= ord(c) < 127 or c in "\n\t" else "." for c in text)


def _printable_prefix(data):
    n = 0
    for b in data:
        if 32 <= b < 127 or b in (9, 10, 13):
            n += 1
        else:
            break
    return n


# ---------------------------------------------------------------------- #
# zsteg-style LSB sweep
# ---------------------------------------------------------------------- #

def _channel_sets(mode_has_alpha):
    sets = {"r": [0], "g": [1], "b": [2], "rgb": [0, 1, 2], "bgr": [2, 1, 0]}
    if mode_has_alpha:
        sets.update({"a": [3], "rgba": [0, 1, 2, 3], "abgr": [3, 2, 1, 0]})
    return sets


def lsb_scan(image_path, pattern=None, max_hits=25):
    """Read bits in many orders and report anything that looks like data."""
    with Image.open(image_path) as img:
        has_alpha = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
        pixels = np.array(img.convert("RGBA" if has_alpha else "RGB"), dtype=np.uint8)

    hits = []
    need_bits = MAX_SCAN_BYTES * 8
    for order in ("row", "col"):
        arr = pixels if order == "row" else pixels.transpose(1, 0, 2)
        for cname, idx in _channel_sets(has_alpha).items():
            values = arr[:, :, idx].reshape(-1)
            for bits in ([0], [1], [1, 0]):
                take = min(values.size, -(-need_bits // len(bits)))
                v = values[:take]
                stream = np.stack([(v >> b) & 1 for b in bits], axis=-1).reshape(-1).astype(np.uint8)
                stream = stream[: len(stream) - len(stream) % 8]
                for bitorder in ("msb", "lsb"):
                    data = np.packbits(stream, bitorder="big" if bitorder == "msb" else "little").tobytes()
                    hit = _inspect_stream(data, pattern)
                    if hit:
                        label = f"b{''.join(str(b) for b in bits)},{cname},{bitorder},{'xy' if order == 'row' else 'yx'}"
                        hit["config"] = label
                        hits.append(hit)

    hits.sort(key=lambda h: h["rank"], reverse=True)
    for h in hits:
        h.pop("rank")
    return hits[:max_hits]


def _inspect_stream(data, pattern):
    text = data.decode("latin-1")
    flags = find_flags(text, pattern)
    ftype = detect_file_type(data)
    prefix = _printable_prefix(data)
    term = data.find(TERMINATOR)

    if not (flags or ftype or prefix >= 8):
        return None
    known = any(is_known_flag(f) for f in flags) or bool(pattern and flags)
    rank = (60 if flags else 0) + (60 if known else 0) + (40 if ftype else 0) + min(prefix, 200) / 10
    hit = {"rank": rank, "preview": _preview(data)}
    if flags:
        hit["flags"] = flags
    if ftype:
        hit["file_type"] = ftype
    if prefix >= 8:
        end = term if 0 <= term <= prefix else prefix
        hit["text"] = data[:min(end, 2000)].decode("latin-1")
    return hit


# ---------------------------------------------------------------------- #
# Appended and embedded data
# ---------------------------------------------------------------------- #

def _png_end(data):
    pos = 8
    while pos + 12 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        pos += 12 + length
        if ctype == b"IEND":
            return pos
    return None


def _jpeg_end(data):
    """Offset just after the EOI marker of the main image."""
    pos = 2
    n = len(data)
    while pos + 4 <= n:
        if data[pos] != 0xFF:
            return None
        marker = data[pos + 1]
        if marker == 0xFF:  # fill byte
            pos += 1
            continue
        if marker == 0xD8 or 0xD0 <= marker <= 0xD7 or marker == 0x01:
            pos += 2
            continue
        if marker == 0xD9:
            return pos + 2
        seg_len = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        pos += 2 + seg_len
        if marker == 0xDA:  # start of scan: walk entropy-coded data
            while pos + 1 < n:
                if data[pos] == 0xFF and data[pos + 1] not in (0x00,) and not (0xD0 <= data[pos + 1] <= 0xD7):
                    break
                pos += 1
    return None


def _gif_end(data):
    end = data.rfind(b"\x3b")
    return end + 1 if end > 0 else None


def _bmp_end(data):
    if len(data) >= 6:
        size = struct.unpack("<I", data[2:6])[0]
        if 0 < size <= len(data):
            return size
    return None


def trailing_data(path, pattern=None):
    """Find bytes stored after the image's official end marker."""
    data = _read(path)
    ftype = detect_file_type(data)
    finder = {"png": _png_end, "jpeg": _jpeg_end, "gif": _gif_end, "bmp": _bmp_end}.get(ftype)
    end = finder(data) if finder else None
    if end is None or end >= len(data):
        return {"format": ftype, "found": False}
    extra = data[end:]
    text = extra.decode("latin-1")
    result = {
        "format": ftype,
        "found": True,
        "offset": end,
        "length": len(extra),
        "preview": _preview(extra),
        "hex": extra[:64].hex(),
    }
    inner = detect_file_type(extra)
    if inner:
        result["file_type"] = inner
    flags = find_flags(text, pattern)
    if flags:
        result["flags"] = flags
    return result


def embedded_files(path, max_hits=20):
    """binwalk-lite: file signatures that appear after offset 0."""
    data = _read(path)
    hits = []
    for magic, name in FILE_SIGNATURES:
        if len(magic) < 3:
            continue  # 'BM' and 'MZ' are too short to search for blindly
        start = 1
        while len(hits) < max_hits:
            i = data.find(magic, start)
            if i < 0:
                break
            hits.append({"offset": i, "file_type": name})
            start = i + 1
    hits.sort(key=lambda h: h["offset"])
    return hits[:max_hits]


# ---------------------------------------------------------------------- #
# PNG chunks
# ---------------------------------------------------------------------- #

def png_chunks(path, pattern=None):
    data = _read(path)
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return {"is_png": False}

    chunks = []
    texts = {}
    pos = 8
    ihdr_fix = None
    while pos + 12 <= len(data) and len(chunks) < 500:
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        crc = data[pos + 8 + length:pos + 12 + length]
        if len(crc) < 4:
            chunks.append({"type": ctype.decode("latin-1"), "length": length, "truncated": True})
            break
        actual = zlib.crc32(ctype + body) & 0xFFFFFFFF
        stored = struct.unpack(">I", crc)[0]
        chunks.append({
            "type": ctype.decode("latin-1"),
            "offset": pos,
            "length": length,
            "crc_ok": actual == stored,
        })
        if ctype == b"IHDR" and actual != stored and length == 13:
            ihdr_fix = _fix_ihdr(body, stored)
        if ctype in (b"tEXt", b"zTXt", b"iTXt"):
            key, value = _decode_text_chunk(ctype, body)
            texts[key] = value
        pos += 12 + length
        if ctype == b"IEND":
            break

    result = {"is_png": True, "chunks": chunks}
    if texts:
        result["text_chunks"] = texts
        flags = find_flags(" ".join(texts.values()), pattern)
        if flags:
            result["flags"] = flags
    if ihdr_fix:
        result["ihdr_fix"] = ihdr_fix
    return result


def _decode_text_chunk(ctype, body):
    try:
        if ctype == b"tEXt":
            key, _, value = body.partition(b"\x00")
            return key.decode("latin-1"), value.decode("latin-1")
        if ctype == b"zTXt":
            key, _, rest = body.partition(b"\x00")
            return key.decode("latin-1"), zlib.decompress(rest[1:]).decode("latin-1")
        key, _, rest = body.partition(b"\x00")
        compressed, rest = rest[0], rest[2:]
        _lang, _, rest = rest.partition(b"\x00")
        _tkey, _, text = rest.partition(b"\x00")
        if compressed:
            text = zlib.decompress(text)
        return key.decode("latin-1"), text.decode("utf-8", errors="replace")
    except Exception:
        return ctype.decode("latin-1"), "(could not decode)"


def _fix_ihdr(body, stored_crc, limit=8192):
    """Brute force width/height that match the stored IHDR CRC.

    A classic CTF trick: the height (or width) is lowered so part of the
    image is hidden, but the CRC still matches the original size.
    """
    width, height = struct.unpack(">II", body[:8])
    rest = body[8:]
    for h in range(1, limit + 1):
        if zlib.crc32(b"IHDR" + struct.pack(">II", width, h) + rest) & 0xFFFFFFFF == stored_crc:
            return {"original": [width, height], "correct": [width, h], "changed": "height"}
    for w in range(1, limit + 1):
        if zlib.crc32(b"IHDR" + struct.pack(">II", w, height) + rest) & 0xFFFFFFFF == stored_crc:
            return {"original": [width, height], "correct": [w, height], "changed": "width"}
    return {"original": [width, height], "correct": None}


def fix_png_dimensions(path, width, height):
    """Return PNG bytes with IHDR width/height replaced and the CRC recomputed."""
    data = bytearray(_read(path))
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or data[12:16] != b"IHDR":
        raise ValueError("Not a PNG with an IHDR chunk")
    data[16:24] = struct.pack(">II", int(width), int(height))
    crc = zlib.crc32(bytes(data[12:29])) & 0xFFFFFFFF
    data[29:33] = struct.pack(">I", crc)
    return bytes(data)


# ---------------------------------------------------------------------- #
# Strings and bit planes
# ---------------------------------------------------------------------- #

def strings(path, min_length=6, limit=200, pattern=None):
    data = _read(path)
    found = [m.group().decode("ascii") for m in re.finditer(rb"[\x20-\x7e]{%d,}" % min_length, data)]
    flags = find_flags("\n".join(found), pattern)
    result = {"count": len(found), "strings": found[:limit]}
    if flags:
        result["flags"] = flags
    return result


CHANNELS = {"r": 0, "g": 1, "b": 2, "a": 3}


def render_bit_plane(path, channel="r", bit=0):
    """Render one bit plane as a black and white PNG (bytes)."""
    if not 0 <= int(bit) <= 7:
        raise ValueError("bit must be between 0 and 7")
    with Image.open(path) as img:
        if channel == "gray":
            values = np.array(img.convert("L"), dtype=np.uint8)
        elif channel in CHANNELS:
            values = np.array(img.convert("RGBA"), dtype=np.uint8)[:, :, CHANNELS[channel]]
        else:
            raise ValueError("channel must be r, g, b, a or gray")
    plane = (((values >> int(bit)) & 1) * 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(plane, "L").save(buf, "PNG")
    return buf.getvalue()


def full_scan(path, pattern=None):
    """Run every CTF image check and collect flags in one place."""
    out = {}
    for name, fn in (
        ("lsb_scan", lambda: lsb_scan(path, pattern)),
        ("trailing_data", lambda: trailing_data(path, pattern)),
        ("embedded_files", lambda: embedded_files(path)),
        ("png_chunks", lambda: png_chunks(path, pattern)),
        ("strings", lambda: strings(path, pattern=pattern)),
    ):
        try:
            out[name] = fn()
        except Exception as e:
            out[name] = {"error": str(e)}

    flags = []
    def collect(obj):
        if isinstance(obj, dict):
            flags.extend(obj.get("flags", []))
            for v in obj.values():
                collect(v)
        elif isinstance(obj, list):
            for v in obj:
                collect(v)
    collect(out)
    flags = list(dict.fromkeys(flags))
    # With a custom pattern every match counts; otherwise only well known
    # prefixes (flag{, CTF{, HTB{...) are reported as flags.
    out["flags"] = [f for f in flags if pattern or is_known_flag(f)]
    out["possible_flags"] = [f for f in flags if f not in out["flags"]][:20]
    return out
