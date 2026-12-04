"""
StegnoX steganography engine.

Every public method returns plain Python data (dicts, lists, str, int,
float, bool) so results can be written to JSON or returned from the API
without any conversion step.
"""

import numpy as np
from PIL import Image, PngImagePlugin
from scipy.fft import dctn

# Every hidden message ends with this marker, so decoders know where to stop.
TERMINATOR = b"####"

# Refuse images larger than this (about 40 megapixels) to protect the server
# from decompression bombs and very slow analysis.
MAX_IMAGE_PIXELS = 40_000_000
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

ANALYSIS_METHODS = (
    "lsb_extraction",
    "parity_bit_extraction",
    "metadata_extraction",
    "dct_analysis",
    "bit_plane_analysis",
    "histogram_analysis",
)

ENCODING_METHODS = (
    "lsb_encoding",
    "parity_bit_encoding",
    "metadata_encoding",
)


def to_jsonable(value):
    """Recursively convert numpy and other non-JSON types to plain Python."""
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, np.ndarray):
        return to_jsonable(value.tolist())
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _load_rgb(image_path):
    """Open an image and return it as an (H, W, 3) uint8 array."""
    with Image.open(image_path) as img:
        return np.array(img.convert("RGB"), dtype=np.uint8)


def _bits_from_message(message):
    data = message.encode("utf-8") + TERMINATOR
    return np.unpackbits(np.frombuffer(data, dtype=np.uint8))


def _message_from_bits(bits):
    """Pack a bit stream into bytes and cut at the terminator.

    Returns (found, text).
    """
    usable = len(bits) - (len(bits) % 8)
    data = np.packbits(bits[:usable]).tobytes()
    end = data.find(TERMINATOR)
    if end < 0:
        return False, ""
    return True, data[:end].decode("utf-8", errors="replace")


class StegnoxEngine:
    def __init__(self):
        self.methods = [getattr(self, name) for name in ANALYSIS_METHODS]

    # ------------------------------------------------------------------ #
    # Analysis
    # ------------------------------------------------------------------ #

    def extract_all_methods(self, image_path):
        """Run every analysis method on the image."""
        results = {}
        for method in self.methods:
            try:
                results[method.__name__] = method(image_path)
            except Exception as e:  # one failing method must not hide the rest
                results[method.__name__] = {"error": str(e)}
        return to_jsonable(results)

    def lsb_extraction(self, image_path):
        """Read a message hidden in the least significant bit of each channel."""
        pixels = _load_rgb(image_path).reshape(-1)
        found, text = _message_from_bits(pixels & 1)
        if not found:
            return {"found": False, "message": "No hidden LSB message found"}
        return {"found": True, "message": text}

    def parity_bit_extraction(self, image_path):
        """Read a message hidden in the parity of each pixel's R+G+B sum."""
        pixels = _load_rgb(image_path).astype(np.uint16)
        parity = (pixels.sum(axis=2).reshape(-1) % 2).astype(np.uint8)
        found, text = _message_from_bits(parity)
        if not found:
            return {"found": False, "message": "No hidden parity message found"}
        return {"found": True, "message": text}

    def metadata_extraction(self, image_path):
        """Return format details, text chunks, comments and EXIF data."""
        with Image.open(image_path) as img:
            metadata = {
                "format": img.format,
                "mode": img.mode,
                "size": list(img.size),
            }

            text = {}
            for key, value in img.info.items():
                if isinstance(value, bytes):
                    value = value.decode("utf-8", errors="replace")
                if isinstance(value, str):
                    text[str(key)] = value
            if text:
                metadata["text"] = text
            if "comment" in text:
                metadata["comment"] = text["comment"]

            exif = img.getexif()
            if exif:
                metadata["exif"] = {
                    str(k): to_jsonable(v)
                    for k, v in exif.items()
                    if isinstance(v, (str, int, float, bytes))
                }

        return to_jsonable(metadata)

    def dct_analysis(self, image_path):
        """Look for unusual DCT coefficient patterns in 8x8 blocks."""
        with Image.open(image_path) as img:
            gray = np.array(img.convert("L"), dtype=np.float64)

        block = 8
        h, w = gray.shape
        h8, w8 = h - h % block, w - w % block
        if h8 == 0 or w8 == 0:
            return {"error": "Image is smaller than one 8x8 block"}

        blocks = (
            gray[:h8, :w8]
            .reshape(h8 // block, block, w8 // block, block)
            .swapaxes(1, 2)
            .reshape(-1, block, block)
        )
        coeffs = dctn(blocks, axes=(1, 2), norm="ortho")

        zero_count = int(np.count_nonzero(coeffs == 0))
        total_coeffs = coeffs.size
        odd_per_block = np.count_nonzero(np.abs(coeffs) % 2 > 0.5, axis=(1, 2))
        suspicious_blocks = int(np.count_nonzero(odd_per_block > block * block * 0.7))
        total_blocks = int(blocks.shape[0])

        confidence = suspicious_blocks / total_blocks * 100
        return {
            "statistics": {
                "zero_count": zero_count,
                "nonzero_count": total_coeffs - zero_count,
                "suspicious_blocks": suspicious_blocks,
                "total_blocks": total_blocks,
            },
            "confidence": float(confidence),
            "assessment": "Suspicious" if confidence > 30 else "Likely clean",
            "message": f"DCT analysis complete. Confidence that steganography is present: {confidence:.2f}%",
        }

    def bit_plane_analysis(self, image_path):
        """Measure the entropy of each of the 24 bit planes."""
        pixels = _load_rgb(image_path)
        total = pixels.shape[0] * pixels.shape[1]
        channels = {"red": 0, "green": 1, "blue": 2}

        planes = {}
        suspicious_planes = 0
        for bit in range(8):
            plane_result = {}
            any_suspicious = False
            for name, idx in channels.items():
                ones = int(np.count_nonzero((pixels[:, :, idx] >> bit) & 1))
                zeros = total - ones
                entropy = 0.0
                for count in (ones, zeros):
                    p = count / total
                    if p > 0:
                        entropy -= p * np.log2(p)
                suspicious = bit == 0 and entropy > 0.95
                any_suspicious = any_suspicious or suspicious
                plane_result[name] = {
                    "ones": ones,
                    "zeros": zeros,
                    "entropy": float(entropy),
                    "suspicious": bool(suspicious),
                }
            planes[f"bit_{bit}"] = plane_result
            if any_suspicious:
                suspicious_planes += 1

        confidence = suspicious_planes / 24 * 100
        return {
            "bit_planes": planes,
            "suspicious_planes": suspicious_planes,
            "confidence": float(confidence),
            "assessment": "Suspicious" if confidence > 20 else "Likely clean",
            "message": f"Bit plane analysis complete. Confidence that steganography is present: {confidence:.2f}%",
        }

    def histogram_analysis(self, image_path):
        """Pairs-of-values test: LSB embedding tends to equalise 2n and 2n+1."""
        pixels = _load_rgb(image_path)

        def analyze(channel):
            hist = np.bincount(channel.reshape(-1), minlength=256).astype(np.int64)
            even, odd = hist[0::2], hist[1::2]
            close = np.abs(even - odd) < (even + odd) * 0.05
            suspicious = int(np.count_nonzero(close))
            return {
                "total_pairs": 128,
                "suspicious_pairs": suspicious,
                "suspicion_ratio": suspicious / 128,
            }

        r = analyze(pixels[:, :, 0])
        g = analyze(pixels[:, :, 1])
        b = analyze(pixels[:, :, 2])
        confidence = (r["suspicion_ratio"] + g["suspicion_ratio"] + b["suspicion_ratio"]) / 3 * 100

        return {
            "red_channel": r,
            "green_channel": g,
            "blue_channel": b,
            "confidence": float(confidence),
            "assessment": "Suspicious" if confidence > 40 else "Likely clean",
            "message": f"Histogram analysis complete. Confidence that steganography is present: {confidence:.2f}%",
        }

    def detect_format(self, image_path):
        """Return the lowercase image format name, e.g. 'png'."""
        try:
            with Image.open(image_path) as img:
                return img.format.lower()
        except Exception as e:
            return f"Unknown format: {str(e)}"

    # ------------------------------------------------------------------ #
    # Encoding. All encoders write a lossless PNG to output_path.
    # ------------------------------------------------------------------ #

    def lsb_encoding(self, image_path, message, output_path):
        """Hide a message in the least significant bit of each channel."""
        try:
            pixels = _load_rgb(image_path)
            flat = pixels.reshape(-1)
            bits = _bits_from_message(message)
            capacity = flat.size
            if bits.size > capacity:
                return {"success": False, "error": "Message is too long to hide in this image."}

            flat[: bits.size] = (flat[: bits.size] & 0xFE) | bits
            Image.fromarray(pixels, "RGB").save(output_path, "PNG")
            return {
                "success": True,
                "message": "Message hidden with LSB encoding",
                "bits_used": int(bits.size),
                "capacity": int(capacity),
            }
        except Exception as e:
            return {"success": False, "error": f"LSB encoding failed: {str(e)}"}

    def parity_bit_encoding(self, image_path, message, output_path):
        """Hide one bit per pixel in the parity of R+G+B."""
        try:
            pixels = _load_rgb(image_path)
            h, w, _ = pixels.shape
            flat = pixels.reshape(-1, 3)
            bits = _bits_from_message(message)
            capacity = h * w
            if bits.size > capacity:
                return {"success": False, "error": "Message is too long to hide in this image."}

            target = flat[: bits.size]
            parity = target.astype(np.uint16).sum(axis=1) % 2
            mismatch = parity != bits
            blue = target[:, 2]
            down = mismatch & (blue > 0)
            up = mismatch & (blue == 0)
            blue[down] -= 1
            blue[up] += 1

            Image.fromarray(pixels, "RGB").save(output_path, "PNG")
            return {
                "success": True,
                "message": "Message hidden with parity bit encoding",
                "bits_used": int(bits.size),
                "capacity": int(capacity),
            }
        except Exception as e:
            return {"success": False, "error": f"Parity bit encoding failed: {str(e)}"}

    def metadata_encoding(self, image_path, message, output_path):
        """Hide a message in a PNG text chunk named 'comment'."""
        try:
            with Image.open(image_path) as img:
                info = PngImagePlugin.PngInfo()
                info.add_text("comment", message)
                if img.mode not in ("1", "L", "LA", "I", "P", "RGB", "RGBA"):
                    img = img.convert("RGB")
                img.save(output_path, "PNG", pnginfo=info)
            return {
                "success": True,
                "message": "Message hidden in image metadata",
                "metadata_key": "comment",
            }
        except Exception as e:
            return {"success": False, "error": f"Metadata encoding failed: {str(e)}"}
