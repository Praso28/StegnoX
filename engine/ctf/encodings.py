"""Encoding detection: try common CTF encodings recursively (CyberChef 'magic' style)."""

import base64
import binascii
import bz2
import gzip
import html
import re
import urllib.parse
import zlib

from .ciphers import caesar, morse_decode
from .scoring import english_score, find_flags, is_known_flag, printable_ratio

B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

FILE_SIGNATURES = [
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpeg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"BM", "bmp"),
    (b"PK\x03\x04", "zip"),
    (b"%PDF", "pdf"),
    (b"\x1f\x8b", "gzip"),
    (b"BZh", "bzip2"),
    (b"7z\xbc\xaf\x27\x1c", "7z"),
    (b"Rar!\x1a\x07", "rar"),
    (b"\x7fELF", "elf"),
    (b"MZ", "exe"),
    (b"RIFF", "riff (wav/avi/webp)"),
    (b"ID3", "mp3"),
    (b"OggS", "ogg"),
    (b"\xfd7zXZ\x00", "xz"),
]


def detect_file_type(data):
    if len(data) > 2 and data[0] == 0x78 and data[1] in (0x01, 0x5E, 0x9C, 0xDA):
        return "zlib"
    for magic, name in FILE_SIGNATURES:
        if data.startswith(magic):
            if magic == b"BM" and len(data) < 26:
                continue
            if magic == b"MZ" and len(data) < 64:
                continue
            return name
    return None


def _text(data):
    return data.decode("utf-8", errors="strict")


def _clean(s):
    return re.sub(r"\s+", "", s)


def b64(data):
    s = _clean(_text(data))
    if not re.fullmatch(r"[A-Za-z0-9+/_-]+={0,2}", s) or len(s) < 4:
        raise ValueError
    s = s.replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    return base64.b64decode(s, validate=True)


def b32(data):
    s = _clean(_text(data)).upper()
    if not re.fullmatch(r"[A-Z2-7]+=*", s) or len(s) < 8:
        raise ValueError
    s += "=" * (-len(s) % 8)
    return base64.b32decode(s)


def b58(data):
    s = _clean(_text(data))
    if not s or any(c not in B58_ALPHABET for c in s) or len(s) < 4:
        raise ValueError
    n = 0
    for c in s:
        n = n * 58 + B58_ALPHABET.index(c)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return b"\x00" * (len(s) - len(s.lstrip("1"))) + raw


def b85(data):
    s = _clean(_text(data))
    if s.startswith("<~") and s.endswith("~>"):
        return base64.a85decode(s, adobe=True)
    if len(s) < 5:
        raise ValueError
    try:
        return base64.b85decode(s)
    except ValueError:
        return base64.a85decode(s)


def hex_decode(data):
    s = _text(data).strip()
    s = re.sub(r"(0x|\\x|[\s:,])", "", s, flags=re.I)
    if not re.fullmatch(r"[0-9a-fA-F]+", s) or len(s) % 2 or len(s) < 4:
        raise ValueError
    return bytes.fromhex(s)


def binary_decode(data):
    s = _clean(_text(data))
    if not re.fullmatch(r"[01]+", s) or len(s) % 8 or len(s) < 8:
        raise ValueError
    return int(s, 2).to_bytes(len(s) // 8, "big")


def octal_decode(data):
    toks = re.split(r"[\s,\\]+", _text(data).strip())
    toks = [t for t in toks if t]
    if len(toks) < 2 or not all(re.fullmatch(r"[0-7]{1,3}", t) and int(t, 8) < 256 for t in toks):
        raise ValueError
    return bytes(int(t, 8) for t in toks)


def decimal_decode(data):
    toks = [t for t in re.split(r"[\s,]+", _text(data).strip()) if t]
    if len(toks) < 2 or not all(t.isdigit() and int(t) < 256 for t in toks):
        raise ValueError
    return bytes(int(t) for t in toks)


def url_decode(data):
    s = _text(data)
    if "%" not in s and "+" not in s:
        raise ValueError
    out = urllib.parse.unquote_plus(s)
    if out == s:
        raise ValueError
    return out.encode("utf-8")


def html_decode(data):
    s = _text(data)
    out = html.unescape(s)
    if out == s:
        raise ValueError
    return out.encode("utf-8")


def rot13(data):
    s = _text(data)
    if not re.search(r"[A-Za-z]", s):
        raise ValueError
    return caesar(s, 13).encode("utf-8")


def morse(data):
    s = _text(data).strip()
    if not re.fullmatch(r"[.\-_/|\s]+", s) or not re.search(r"[.\-]", s):
        raise ValueError
    return morse_decode(s).encode("utf-8")


def reverse(data):
    return data[::-1]


def decompress(data):
    for fn in (gzip.decompress, zlib.decompress, bz2.decompress):
        try:
            return fn(data)
        except Exception:
            continue
    raise ValueError


DECODERS = {
    "base64": b64,
    "base32": b32,
    "base58": b58,
    "base85": b85,
    "hex": hex_decode,
    "binary": binary_decode,
    "octal": octal_decode,
    "decimal": decimal_decode,
    "url": url_decode,
    "html_entities": html_decode,
    "morse": morse,
    "rot13": rot13,
    "decompress": decompress,
    "reverse": reverse,
}

# Decoders that always succeed and can loop; only tried as a last step.
_WEAK = {"rot13", "reverse"}


def decode(name, data):
    """Apply one named decoder to text or bytes and return bytes."""
    if name not in DECODERS:
        raise ValueError(f"Unknown decoder: {name}")
    if isinstance(data, str):
        data = data.encode("utf-8")
    try:
        return DECODERS[name](data)
    except (ValueError, UnicodeDecodeError, binascii.Error, OSError, EOFError):
        raise ValueError(f"Input is not valid {name}")


def _describe(data, path, pattern):
    text = data.decode("utf-8", errors="replace")
    ratio = printable_ratio(data)
    flags = find_flags(text, pattern)
    ftype = detect_file_type(data)
    known = any(is_known_flag(f) for f in flags) or (pattern and flags)
    score = (ratio * 4 + english_score(text[:2000]) + (6 if flags else 0) + (8 if known else 0)
             + (3 if ftype else 0))
    score -= 0.2 * len(path)
    item = {
        "path": path,
        "text": text[:4000],
        "length": len(data),
        "printable": round(ratio, 3),
        "score": round(score, 3),
    }
    if flags:
        item["flags"] = flags
    if known:
        item["known_flag"] = True
    if ftype:
        item["file_type"] = ftype
    return item


def magic(data, pattern=None, max_depth=4, max_results=10, max_nodes=300):
    """Search chains of decoders and rank the outputs.

    Returns a list of results, best first. Each has the decoder ``path``.
    """
    if isinstance(data, str):
        data = data.encode("utf-8")

    seen = {data}
    frontier = [(data, [])]
    results = []
    nodes = 0

    for depth in range(max_depth):
        next_frontier = []
        for current, path in frontier:
            for name, fn in DECODERS.items():
                # rot13 and reverse undo themselves; everything else may repeat
                # (base64 of base64 is common).
                if name in _WEAK and path and path[-1] in _WEAK:
                    continue
                try:
                    out = fn(current)
                except Exception:
                    continue
                if not out or out in seen:
                    continue
                nodes += 1
                seen.add(out)
                new_path = path + [name]
                item = _describe(out, new_path, pattern)
                # Weak transforms only count when they reveal something.
                if name in _WEAK and not item.get("flags"):
                    if item["printable"] >= 0.85:
                        next_frontier.append((out, new_path))
                    continue
                if item["printable"] >= 0.6 or item.get("file_type") or item.get("flags"):
                    results.append(item)
                if item["printable"] > 0.85 or item.get("file_type") in ("gzip", "bzip2", "zlib", "xz") or name == "decompress":
                    next_frontier.append((out, new_path))
                if nodes >= max_nodes:
                    break
            if nodes >= max_nodes:
                break
        if any(r.get("known_flag") for r in results) or not next_frontier or nodes >= max_nodes:
            break
        frontier = next_frontier[:40]

    results.sort(key=lambda r: r["score"], reverse=True)
    for r in results:
        r.pop("known_flag", None)
    return results[:max_results]
