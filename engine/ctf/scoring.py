"""Scoring helpers for ranking candidate plaintexts."""

import math
import re

# Relative frequency of characters in English text (space included).
_ENGLISH = {
    " ": 0.1918, "e": 0.1041, "t": 0.0729, "a": 0.0651, "o": 0.0597, "i": 0.0558,
    "n": 0.0564, "s": 0.0515, "r": 0.0497, "h": 0.0492, "l": 0.0331, "d": 0.0349,
    "c": 0.0217, "u": 0.0225, "m": 0.0202, "f": 0.0198, "p": 0.0137, "g": 0.0158,
    "w": 0.0171, "y": 0.0146, "b": 0.0129, "v": 0.0080, "k": 0.0051, "x": 0.0014,
    "j": 0.0010, "q": 0.0008, "z": 0.0007,
}
_LOG = {c: math.log(p) for c, p in _ENGLISH.items()}
_PUNCT_LOG = math.log(0.002)
_DIGIT_LOG = math.log(0.003)
_OTHER_LOG = math.log(0.00001)

# Letter frequencies only (for chi-squared on alphabetic ciphers)
LETTER_FREQ = [
    0.08167, 0.01492, 0.02782, 0.04253, 0.12702, 0.02228, 0.02015, 0.06094, 0.06966,
    0.00153, 0.00772, 0.04025, 0.02406, 0.06749, 0.07507, 0.01929, 0.00095, 0.05987,
    0.06327, 0.09056, 0.02758, 0.00978, 0.02360, 0.00150, 0.01974, 0.00074,
]

# prefix{body}: a short word, then printable ASCII without braces or spaces
DEFAULT_FLAG_PATTERN = r"[A-Za-z0-9_]{2,16}\{[\x21-\x7a\x7c\x7e]{1,200}\}"
_flag_cache = {}


def flag_regex(pattern=None):
    """Compile a flag pattern (cached). Falls back to a literal search when invalid."""
    pattern = pattern or DEFAULT_FLAG_PATTERN
    if pattern not in _flag_cache:
        try:
            _flag_cache[pattern] = re.compile(pattern)
        except re.error:
            _flag_cache[pattern] = re.compile(re.escape(pattern))
    return _flag_cache[pattern]


KNOWN_FLAG_PREFIXES = (
    "flag", "ctf", "picoctf", "htb", "thm", "ductf", "csaw", "uiuctf", "lactf",
    "actf", "hsctf", "dice", "corctf", "sekai", "uoftctf", "key",
)


def is_known_flag(flag):
    """True when the flag starts with a well known prefix such as flag{ or HTB{."""
    prefix = flag.split("{", 1)[0].lower()
    return any(prefix.endswith(p) for p in KNOWN_FLAG_PREFIXES)


def find_flags(text, pattern=None):
    if not text:
        return []
    return list(dict.fromkeys(flag_regex(pattern).findall(text)))[:20]


def printable_ratio(data):
    """Share of bytes (or characters) that are printable ASCII or whitespace."""
    if not data:
        return 0.0
    if isinstance(data, str):
        good = sum(1 for c in data if c.isprintable() or c in "\r\n\t")
    else:
        good = sum(1 for b in data if 32 <= b < 127 or b in (9, 10, 13))
    return good / len(data)


def english_score(text):
    """Average log-likelihood per character under English frequencies.

    Higher is more English-like. Roughly -3 for English, below -6 for noise.
    """
    if isinstance(text, bytes):
        text = text.decode("latin-1")
    if not text:
        return -20.0
    total = 0.0
    for ch in text.lower():
        if ch in _LOG:
            total += _LOG[ch]
        elif ch.isdigit():
            total += _DIGIT_LOG
        elif ch in ".,'\"!?-_{}():;\n":
            total += _PUNCT_LOG
        else:
            total += _OTHER_LOG
    return total / len(text)


def chi_squared_letters(text):
    """Chi-squared distance between the letters of text and English."""
    counts = [0] * 26
    n = 0
    for ch in text.lower():
        o = ord(ch) - 97
        if 0 <= o < 26:
            counts[o] += 1
            n += 1
    if n == 0:
        return float("inf")
    return sum((counts[i] - n * LETTER_FREQ[i]) ** 2 / (n * LETTER_FREQ[i]) for i in range(26))


def rank_text(text, pattern=None):
    """Combined score: English likeness plus a big bonus for flag matches."""
    score = english_score(text)
    if find_flags(text, pattern):
        score += 10
    return score


def rank_letters(text, pattern=None):
    """Score for alphabetic ciphers: letter frequencies matter more than spacing."""
    chi = chi_squared_letters(text)
    score = -math.log10(chi + 1) * 3 if chi != float("inf") else -20.0
    if find_flags(text, pattern):
        score += 1
    return score


_NGRAMS = (
    "th he in er an re nd on en at ou ed ha to or it is hi es ng st ar te se ve "
    "the and ing ent ion her for tha nth int ere tio ter est ers ati hat ate all eth"
).split()


def ngram_score(text, pattern=None):
    """Share of common English bigrams/trigrams; works for transposition ciphers."""
    t = "".join(c for c in text.lower() if c.isalpha())
    if len(t) < 2:
        return 0.0
    hits = sum(t.count(g) * len(g) for g in _NGRAMS)
    score = hits / len(t)
    if find_flags(text, pattern):
        score += 0.5
    return score
