"""Classical ciphers and XOR attacks commonly met in CTFs."""

import itertools
import math
import string

from .scoring import is_known_flag, chi_squared_letters, english_score, find_flags, ngram_score, printable_ratio, rank_letters

ALPHA = string.ascii_lowercase
MORSE = {
    ".-": "A", "-...": "B", "-.-.": "C", "-..": "D", ".": "E", "..-.": "F", "--.": "G",
    "....": "H", "..": "I", ".---": "J", "-.-": "K", ".-..": "L", "--": "M", "-.": "N",
    "---": "O", ".--.": "P", "--.-": "Q", ".-.": "R", "...": "S", "-": "T", "..-": "U",
    "...-": "V", ".--": "W", "-..-": "X", "-.--": "Y", "--..": "Z", "-----": "0",
    ".----": "1", "..---": "2", "...--": "3", "....-": "4", ".....": "5", "-....": "6",
    "--...": "7", "---..": "8", "----.": "9", ".-.-.-": ".", "--..--": ",", "..--..": "?",
    "-.-.--": "!", "-..-.": "/", "-.--.": "(", "-.--.-": ")", ".-...": "&", "---...": ":",
    "-.-.-.": ";", "-...-": "=", ".-.-.": "+", "-....-": "-", "..--.-": "_", ".-..-.": '"',
    ".--.-.": "@", ".----.": "'",
}
MORSE_REVERSE = {v: k for k, v in MORSE.items()}


def _candidate(text, label, pattern=None, **extra):
    item = {"label": label, "text": text, "score": round(rank_letters(text, pattern), 3)}
    flags = find_flags(text, pattern)
    if flags:
        item["flags"] = flags
        if pattern or any(is_known_flag(f) for f in flags):
            item["score"] = round(item["score"] + 2, 3)
    item.update(extra)
    return item


def _top(candidates, limit):
    return sorted(candidates, key=lambda c: c["score"], reverse=True)[:limit]


# ---------------------------------------------------------------------- #
# Substitution ciphers
# ---------------------------------------------------------------------- #

def caesar(text, shift):
    out = []
    for ch in text:
        if ch.islower():
            out.append(chr((ord(ch) - 97 + shift) % 26 + 97))
        elif ch.isupper():
            out.append(chr((ord(ch) - 65 + shift) % 26 + 65))
        else:
            out.append(ch)
    return "".join(out)


def caesar_bruteforce(text, pattern=None, limit=26):
    """Try all 26 shifts (shift is the decryption shift)."""
    cands = [_candidate(caesar(text, -s), f"shift {s}" + (" (ROT13)" if s == 13 else ""), pattern, shift=s)
             for s in range(26)]
    return _top(cands, limit)


def rot47(text):
    return "".join(chr(33 + (ord(c) - 33 + 47) % 94) if 33 <= ord(c) <= 126 else c for c in text)


def atbash(text):
    out = []
    for ch in text:
        if ch.islower():
            out.append(chr(219 - ord(ch)))
        elif ch.isupper():
            out.append(chr(155 - ord(ch)))
        else:
            out.append(ch)
    return "".join(out)


def affine_decrypt(text, a, b):
    a_inv = pow(a, -1, 26)
    out = []
    for ch in text:
        if ch.isalpha():
            base = 97 if ch.islower() else 65
            out.append(chr((a_inv * (ord(ch) - base - b)) % 26 + base))
        else:
            out.append(ch)
    return "".join(out)


def affine_bruteforce(text, pattern=None, limit=10):
    cands = []
    for a in (1, 3, 5, 7, 9, 11, 15, 17, 19, 21, 23, 25):
        for b in range(26):
            cands.append(_candidate(affine_decrypt(text, a, b), f"a={a}, b={b}", pattern, a=a, b=b))
    return _top(cands, limit)


def _vigenere(text, key, decrypt):
    shifts = [ord(k) - 97 for k in key.lower() if k.isalpha()]
    if not shifts:
        raise ValueError("Key must contain letters")
    out, i = [], 0
    for ch in text:
        if ch.isalpha():
            s = shifts[i % len(shifts)] * (-1 if decrypt else 1)
            base = 97 if ch.islower() else 65
            out.append(chr((ord(ch) - base + s) % 26 + base))
            i += 1
        else:
            out.append(ch)
    return "".join(out)


def vigenere_encrypt(text, key):
    return _vigenere(text, key, decrypt=False)


def vigenere_decrypt(text, key):
    return _vigenere(text, key, decrypt=True)


def _index_of_coincidence(letters):
    n = len(letters)
    if n < 2:
        return 0.0
    counts = [letters.count(c) for c in ALPHA]
    return sum(c * (c - 1) for c in counts) / (n * (n - 1))


def vigenere_crack(text, pattern=None, max_key_length=20, limit=5):
    """Recover the key with index of coincidence plus per-column chi-squared."""
    letters = "".join(c for c in text.lower() if c.isalpha())
    if len(letters) < 8:
        raise ValueError("Need at least 8 letters to crack Vigenère")
    max_len = min(max_key_length, max(1, len(letters) // 2))

    ioc = {}
    for k in range(1, max_len + 1):
        cols = [letters[i::k] for i in range(k)]
        ioc[k] = sum(_index_of_coincidence(c) for c in cols) / k
    # The right period and its multiples stand out; take the shortest of
    # those, then the rest by IoC.
    best = max(ioc.values())
    strong = sorted(k for k, v in ioc.items() if v >= 0.9 * best)
    rest = sorted((k for k in ioc if k not in strong), key=lambda k: -ioc[k])
    lengths = (strong + rest)[:limit * 2]

    cands = []
    for k in lengths:
        key = ""
        for i in range(k):
            col = letters[i::k]
            shift = min(range(26), key=lambda s: chi_squared_letters(caesar(col, -s)))
            key += ALPHA[shift]
        # Collapse keys like "abcabc" to "abc"
        for p in range(1, len(key) + 1):
            if len(key) % p == 0 and key[:p] * (len(key) // p) == key:
                key = key[:p]
                break
        if any(c["key"] == key for c in cands):
            continue
        plain = vigenere_decrypt(text, key)
        cand = _candidate(plain, f"key {key}", pattern, key=key)
        cand["key_length_ioc"] = round(ioc[k], 4)
        cands.append(cand)
    # Keep IoC order: per-column fitting makes longer keys score well on
    # any text, so the score alone would favour wrong long keys.
    return cands[:limit]


def rail_fence_decrypt(text, rails):
    if rails < 2:
        return text
    n = len(text)
    pattern = list(itertools.chain(range(rails), range(rails - 2, 0, -1)))
    idx = sorted(range(n), key=lambda i: (pattern[i % len(pattern)], i))
    out = [""] * n
    for ch, i in zip(text, idx):
        out[i] = ch
    return "".join(out)


def rail_fence_bruteforce(text, pattern=None, limit=10):
    cands = []
    for r in range(2, min(len(text), 20) + 1):
        cand = _candidate(rail_fence_decrypt(text, r), f"{r} rails", pattern, rails=r)
        cand["score"] = round(ngram_score(cand["text"], pattern), 3)
        cands.append(cand)
    return _top(cands, limit)


# ---------------------------------------------------------------------- #
# Other alphabets
# ---------------------------------------------------------------------- #

def morse_decode(text):
    words = []
    norm = text.replace("_", "-").replace("·", ".").replace("−", "-").replace("–", "-")
    norm = norm.replace("|", " / ")
    for word in norm.split("/"):
        letters = [MORSE.get(sym, "?") for sym in word.split()]
        if letters:
            words.append("".join(letters))
    return " ".join(words)


def morse_encode(text):
    return " / ".join(" ".join(MORSE_REVERSE.get(c, "?") for c in word) for word in text.upper().split())


def bacon_decode(text):
    """Bacon cipher (26 letter variant). Accepts A/B, a/b or 0/1 groups."""
    raw = "".join(c for c in text.upper() if c in "AB01")
    bits = raw.replace("A", "0").replace("B", "1")
    out = []
    for i in range(0, len(bits) - 4, 5):
        v = int(bits[i:i + 5], 2)
        out.append(ALPHA[v].upper() if v < 26 else "?")
    return "".join(out)


def a1z26_decode(text):
    out = []
    for tok in text.replace(",", " ").replace("-", " ").split():
        if tok.isdigit() and 1 <= int(tok) <= 26:
            out.append(ALPHA[int(tok) - 1])
        else:
            out.append(" ")
    return "".join(out)


# ---------------------------------------------------------------------- #
# XOR
# ---------------------------------------------------------------------- #

def xor_bytes(data, key):
    if not key:
        raise ValueError("Key must not be empty")
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def _xor_candidate(plain, label, pattern, **extra):
    text = plain.decode("latin-1")
    score = english_score(plain) + 5 * printable_ratio(plain)
    item = {"label": label, "text": text, "score": round(score, 3)}
    flags = find_flags(text, pattern)
    if flags:
        item["flags"] = flags
        item["score"] = round(item["score"] + (10 if pattern or any(is_known_flag(f) for f in flags) else 2), 3)
    item.update(extra)
    return item


def xor_single_byte_bruteforce(data, pattern=None, limit=10):
    cands = [_xor_candidate(bytes(b ^ k for b in data), f"key 0x{k:02x}", pattern, key_hex=f"{k:02x}")
             for k in range(256)]
    return _top(cands, limit)


def _hamming(a, b):
    return sum(bin(x ^ y).count("1") for x, y in zip(a, b))


def xor_repeating_crack(data, pattern=None, max_key_length=40, limit=5):
    """Repeating-key XOR: guess key sizes by Hamming distance, solve each column."""
    if len(data) < 4:
        raise ValueError("Need more data to crack repeating-key XOR")
    max_len = min(max_key_length, len(data) // 2)
    sizes = []
    for k in range(1, max_len + 1):
        blocks = [data[i:i + k] for i in range(0, len(data) - k + 1, k)][:8]
        if len(blocks) < 2:
            continue
        pairs = list(itertools.combinations(blocks, 2))
        dist = sum(_hamming(a, b) for a, b in pairs) / len(pairs) / k
        sizes.append((dist, k))
    sizes.sort()

    cands = []
    for _, k in sizes[:limit * 2]:
        key = bytearray()
        sample = data[:2048]
        for i in range(k):
            col = sample[i::k]
            key.append(max(range(256), key=lambda x: english_score(bytes(b ^ x for b in col))
                           + 5 * printable_ratio(bytes(b ^ x for b in col))))
        key = bytes(key)
        for p in range(1, len(key) + 1):
            if len(key) % p == 0 and key[:p] * (len(key) // p) == key:
                key = key[:p]
                break
        if any(c["key_hex"] == key.hex() for c in cands):
            continue
        cand = _xor_candidate(xor_bytes(data, key), f"key {key!r}", pattern, key_hex=key.hex())
        cand["score"] = round(cand["score"] - 0.1 * len(key), 3)
        cands.append(cand)
    return _top(cands, limit)


def xor_known_plaintext(data, known, pattern=None):
    """Recover a repeating key from a known prefix such as b'flag{'."""
    if not known:
        raise ValueError("Known plaintext must not be empty")
    partial = bytes(a ^ b for a, b in zip(data, known))
    cands = []
    for k in range(1, len(partial) + 1):
        key = partial[:k]
        if all(partial[i] == key[i % k] for i in range(len(partial))):
            cands.append(_xor_candidate(xor_bytes(data, key), f"key {key!r}", pattern, key_hex=key.hex()))
    return _top(cands, 5)


def shannon_entropy(data):
    if not data:
        return 0.0
    counts = [0] * 256
    for b in data:
        counts[b] += 1
    n = len(data)
    return -sum(c / n * math.log2(c / n) for c in counts if c)
