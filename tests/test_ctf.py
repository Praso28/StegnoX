"""Tests for the CTF toolkit (engine/ctf and /api/v1/ctf)."""

import base64
import io
import shutil
import struct
import tempfile
import os
import unittest
import zlib

import numpy as np
from PIL import Image

from backend.app import create_app
from engine.ctf import ciphers as C
from engine.ctf import encodings as E
from engine.ctf import stego_scan as S

FLAG = "flag{th1s_is_a_t3st_of_the_toolkit}"
LONG_TEXT = (
    "It was the best of times, it was the worst of times, it was the age of wisdom, "
    "it was the age of foolishness, it was the epoch of belief, it was the epoch of "
    "incredulity, it was the season of light, it was the season of darkness. "
    "The hidden flag is " + FLAG
)


def noise(w=120, h=90, seed=0, alpha=False):
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, (h, w, 4 if alpha else 3), dtype=np.uint8)


class TestCiphers(unittest.TestCase):
    def test_caesar_bruteforce(self):
        best = C.caesar_bruteforce(C.caesar(LONG_TEXT, 11))[0]
        self.assertEqual(best["shift"], 11)
        self.assertIn(FLAG, best["flags"])

    def test_rot47_and_atbash_are_involutions(self):
        self.assertEqual(C.rot47(C.rot47(LONG_TEXT)), LONG_TEXT)
        self.assertEqual(C.atbash(C.atbash(LONG_TEXT)), LONG_TEXT)

    def test_affine_bruteforce(self):
        a, b = 5, 8
        enc = "".join(
            chr((a * (ord(c) - 97) + b) % 26 + 97) if c.islower() else c for c in LONG_TEXT.lower()
        )
        best = C.affine_bruteforce(enc)[0]
        self.assertEqual((best["a"], best["b"]), (a, b))

    def test_vigenere_round_trip_and_crack(self):
        enc = C.vigenere_encrypt(LONG_TEXT, "lemon")
        self.assertEqual(C.vigenere_decrypt(enc, "lemon"), LONG_TEXT)
        self.assertEqual(C.vigenere_crack(enc)[0]["key"], "lemon")

    def test_rail_fence(self):
        self.assertEqual(C.rail_fence_bruteforce("WECRLTEERDSOEEFEAOCAIVDEN")[0]["text"],
                         "WEAREDISCOVEREDFLEEATONCE")

    def test_morse_bacon_a1z26(self):
        self.assertEqual(C.morse_decode(C.morse_encode("SOS HELP")), "SOS HELP")
        self.assertEqual(C.bacon_decode("AABBB AABAA ABABB ABABB ABBBA"), "HELLO")
        self.assertEqual(C.a1z26_decode("3 20 6"), "ctf")

    def test_xor_single_byte(self):
        best = C.xor_single_byte_bruteforce(C.xor_bytes(LONG_TEXT.encode(), b"\x5a"))[0]
        self.assertEqual(best["key_hex"], "5a")

    def test_xor_repeating_and_known_plaintext(self):
        enc = C.xor_bytes(LONG_TEXT.encode(), b"k3y!")
        self.assertEqual(C.xor_repeating_crack(enc)[0]["key_hex"], b"k3y!".hex())
        flag_enc = C.xor_bytes(FLAG.encode(), b"key")
        self.assertIn(FLAG, C.xor_known_plaintext(flag_enc, b"flag{")[0]["text"])


class TestMagic(unittest.TestCase):
    def test_chains(self):
        cases = {
            "base64 of hex": base64.b64encode(FLAG.encode().hex().encode()).decode(),
            "base32 of zlib of rot13": base64.b32encode(zlib.compress(C.caesar(FLAG, 13).encode())).decode(),
            "binary": " ".join(f"{b:08b}" for b in FLAG.encode()),
            "decimal": " ".join(str(b) for b in FLAG.encode()),
            "base85": base64.b85encode(FLAG.encode()).decode(),
            "base64 twice": base64.b64encode(base64.b64encode(FLAG.encode())).decode(),
            "reversed base64": base64.b64encode(FLAG.encode()).decode()[::-1],
            "url": "".join(f"%{b:02x}" for b in FLAG.encode()),
        }
        for name, value in cases.items():
            results = E.magic(value)
            self.assertTrue(results, name)
            self.assertIn(FLAG, results[0].get("flags", []), f"{name}: {results[0]}")

    def test_base58(self):
        alphabet = E.B58_ALPHABET
        n = int.from_bytes(FLAG.encode(), "big")
        out = ""
        while n:
            n, r = divmod(n, 58)
            out = alphabet[r] + out
        self.assertEqual(E.decode("base58", out), FLAG.encode())

    def test_custom_flag_format(self):
        results = E.magic(base64.b64encode(b"picoCTF{custom}").decode(), pattern=r"picoCTF\{[^}]+\}")
        self.assertEqual(results[0]["flags"], ["picoCTF{custom}"])

    def test_detect_file_type(self):
        self.assertEqual(E.detect_file_type(b"PK\x03\x04rest"), "zip")


class TestStegoScan(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.dir, name)

    def test_lsb_scan_finds_flag_in_one_channel(self):
        arr = noise()
        bits = np.unpackbits(np.frombuffer(FLAG.encode(), dtype=np.uint8))
        blue = arr[:, :, 2].reshape(-1)
        blue[: bits.size] = (blue[: bits.size] & 0xFE) | bits
        arr[:, :, 2] = blue.reshape(arr.shape[:2])
        Image.fromarray(arr).save(self.path("b.png"))
        hits = S.lsb_scan(self.path("b.png"))
        self.assertIn(FLAG, hits[0]["flags"])
        self.assertEqual(hits[0]["config"], "b0,b,msb,xy")

    def test_lsb_scan_column_order_and_alpha(self):
        arr = noise(alpha=True)
        bits = np.unpackbits(np.frombuffer(FLAG.encode(), dtype=np.uint8))
        alpha_cols = arr[:, :, 3].T.reshape(-1).copy()
        alpha_cols[: bits.size] = (alpha_cols[: bits.size] & 0xFE) | bits
        arr[:, :, 3] = alpha_cols.reshape(arr.shape[1], arr.shape[0]).T
        Image.fromarray(arr, "RGBA").save(self.path("a.png"))
        configs = [h["config"] for h in S.lsb_scan(self.path("a.png")) if FLAG in h.get("flags", [])]
        self.assertIn("b0,a,msb,yx", configs)

    def test_trailing_data_png_and_jpeg(self):
        Image.fromarray(noise()).save(self.path("t.png"))
        with open(self.path("t.png"), "ab") as f:
            f.write(b"PK\x03\x04 hidden " + FLAG.encode())
        res = S.trailing_data(self.path("t.png"))
        self.assertTrue(res["found"])
        self.assertEqual(res["file_type"], "zip")
        self.assertIn(FLAG, res["flags"])

        Image.fromarray(noise()).save(self.path("t.jpg"), quality=90)
        clean = S.trailing_data(self.path("t.jpg"))
        self.assertFalse(clean["found"])
        with open(self.path("t.jpg"), "ab") as f:
            f.write(FLAG.encode())
        self.assertIn(FLAG, S.trailing_data(self.path("t.jpg"))["flags"])

    def test_png_height_trick_and_fix(self):
        Image.fromarray(noise(80, 60)).save(self.path("full.png"))
        data = bytearray(open(self.path("full.png"), "rb").read())
        data[20:24] = struct.pack(">I", 30)  # hide the bottom half, keep the old CRC
        open(self.path("cut.png"), "wb").write(data)
        info = S.png_chunks(self.path("cut.png"))
        self.assertFalse(info["chunks"][0]["crc_ok"])
        self.assertEqual(info["ihdr_fix"]["correct"], [80, 60])
        fixed = S.fix_png_dimensions(self.path("cut.png"), 80, 60)
        self.assertEqual(Image.open(io.BytesIO(fixed)).size, (80, 60))

    def test_png_text_chunks(self):
        from PIL import PngImagePlugin
        info = PngImagePlugin.PngInfo()
        info.add_text("Comment", FLAG)
        info.add_text("Author", "someone", zip=True)
        Image.fromarray(noise()).save(self.path("txt.png"), pnginfo=info)
        res = S.png_chunks(self.path("txt.png"))
        self.assertEqual(res["text_chunks"]["Comment"], FLAG)
        self.assertEqual(res["text_chunks"]["Author"], "someone")

    def test_bit_plane_render(self):
        Image.fromarray(noise()).save(self.path("p.png"))
        img = Image.open(io.BytesIO(S.render_bit_plane(self.path("p.png"), "g", 0)))
        self.assertEqual(img.mode, "L")
        self.assertEqual(set(np.unique(np.array(img))) <= {0, 255}, True)
        with self.assertRaises(ValueError):
            S.render_bit_plane(self.path("p.png"), "x", 0)

    def test_full_scan_collects_flags(self):
        Image.fromarray(noise()).save(self.path("f.png"))
        with open(self.path("f.png"), "ab") as f:
            f.write(FLAG.encode())
        res = S.full_scan(self.path("f.png"))
        self.assertIn(FLAG, res["flags"])
        self.assertIn(FLAG, res["strings"]["strings"])


class TestCtfApi(unittest.TestCase):
    def setUp(self):
        self.data_dir = tempfile.mkdtemp()
        self.app = create_app("testing", overrides={"DATA_DIR": self.data_dir, "JWT_SECRET_KEY": "k" * 40})
        self.client = self.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def token(self):
        resp = self.client.post("/api/v1/auth/register", json={
            "username": "player", "email": "p@example.com", "password": "password123"})
        return {"Authorization": f"Bearer {resp.get_json()['data']['token']}"}

    def test_operations_listing(self):
        data = self.client.get("/api/v1/ctf/operations").get_json()["data"]
        self.assertIn("vigenere_crack", data["ciphers"])
        self.assertIn("base64", data["decoders"])

    def test_magic_is_public(self):
        resp = self.client.post("/api/v1/ctf/magic", json={"input": base64.b64encode(FLAG.encode()).decode()})
        self.assertEqual(resp.status_code, 200)
        self.assertIn(FLAG, resp.get_json()["data"][0]["flags"])

    def test_decode(self):
        resp = self.client.post("/api/v1/ctf/decode", json={"input": FLAG.encode().hex(), "decoder": "hex"})
        self.assertEqual(resp.get_json()["data"]["text"], FLAG)
        bad = self.client.post("/api/v1/ctf/decode", json={"input": "zz", "decoder": "hex"})
        self.assertEqual(bad.status_code, 400)

    def test_cipher_operations(self):
        resp = self.client.post("/api/v1/ctf/cipher", json={
            "operation": "caesar_bruteforce", "input": C.caesar(LONG_TEXT, 3)})
        self.assertEqual(resp.get_json()["data"][0]["shift"], 3)

        enc = C.xor_bytes(FLAG.encode(), b"key").hex()
        resp = self.client.post("/api/v1/ctf/cipher", json={
            "operation": "xor_with_key", "input": enc, "input_format": "hex", "key": "key"})
        self.assertEqual(resp.get_json()["data"]["text"], FLAG)

        resp = self.client.post("/api/v1/ctf/cipher", json={
            "operation": "xor_known_plaintext", "input": enc, "input_format": "hex", "known": "flag{"})
        self.assertIn(FLAG, resp.get_json()["data"][0]["text"])

    def test_cipher_validation(self):
        self.assertEqual(self.client.post("/api/v1/ctf/cipher", json={
            "operation": "nope", "input": "x"}).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/ctf/cipher", json={
            "operation": "rot47"}).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/ctf/cipher", json={
            "operation": "xor_with_key", "input": "zz", "input_format": "hex", "key": "k"}).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/ctf/cipher", json={
            "operation": "vigenere_decrypt", "input": "abc", "key": "123"}).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/ctf/magic", json={
            "input": "x" * (64 * 1024 + 1)}).status_code, 400)

    def test_image_tools_need_token(self):
        self.assertEqual(self.client.post("/api/v1/ctf/stego-scan").status_code, 401)

    def test_stego_scan_accepts_broken_png_and_fix_png(self):
        auth = self.token()
        buf = io.BytesIO()
        Image.fromarray(noise(64, 48)).save(buf, "PNG")
        data = bytearray(buf.getvalue())
        data[20:24] = struct.pack(">I", 20)
        resp = self.client.post("/api/v1/ctf/stego-scan", headers=auth, data={
            "file": (io.BytesIO(bytes(data)), "cut.png")})
        self.assertEqual(resp.status_code, 200, resp.get_json())
        self.assertEqual(resp.get_json()["data"]["png_chunks"]["ihdr_fix"]["correct"], [64, 48])

        resp = self.client.post("/api/v1/ctf/fix-png", headers=auth, data={
            "file": (io.BytesIO(bytes(data)), "cut.png"), "width": "64", "height": "48"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Image.open(io.BytesIO(resp.data)).size, (64, 48))
        self.assertEqual(os.listdir(os.path.join(self.data_dir, "uploads")), [])

    def test_bit_plane_endpoint(self):
        auth = self.token()
        buf = io.BytesIO()
        Image.fromarray(noise()).save(buf, "PNG")
        buf.seek(0)
        resp = self.client.post("/api/v1/ctf/bit-plane", headers=auth, data={
            "file": (buf, "p.png"), "channel": "r", "bit": "0"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.mimetype, "image/png")

    def test_rejects_non_images(self):
        auth = self.token()
        resp = self.client.post("/api/v1/ctf/stego-scan", headers=auth, data={
            "file": (io.BytesIO(b"hello"), "x.png")})
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main()
