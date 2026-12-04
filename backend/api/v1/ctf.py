"""
CTF toolkit API: encodings, classical ciphers, XOR and extra image scans.

Text tools work without an account (they are rate limited); image tools
need a token like the rest of the analysis API.
"""

import base64
import binascii
import io
import os

from flask import Blueprint, request, current_app, send_file

from engine.ctf import ciphers, encodings, stego_scan
from engine.stegnox_engine import to_jsonable
from ...auth.auth import token_required
from ...utils.file_utils import save_uploaded_file
from ...utils.rate_limit import rate_limit
from ...utils.response import success_response, error_response

ctf_bp = Blueprint('ctf', __name__)

MAX_TEXT = 64 * 1024
MAX_XOR = 16 * 1024


def _json():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _input_text(data):
    text = data.get('input')
    if not isinstance(text, str) or not text:
        raise ValueError('input is required')
    if len(text) > MAX_TEXT:
        raise ValueError(f'input is longer than {MAX_TEXT} characters')
    return text


def _input_bytes(data, text):
    fmt = (data.get('input_format') or 'text').lower()
    try:
        if fmt == 'hex':
            raw = bytes.fromhex(''.join(text.split()).replace('0x', ''))
        elif fmt == 'base64':
            raw = base64.b64decode(''.join(text.split()), validate=True)
        elif fmt == 'text':
            raw = text.encode('utf-8')
        else:
            raise ValueError('input_format must be text, hex or base64')
    except (ValueError, binascii.Error):
        raise ValueError(f'input is not valid {fmt}')
    if len(raw) > MAX_XOR:
        raise ValueError(f'XOR input is limited to {MAX_XOR} bytes')
    return raw


def _key_bytes(data, field='key'):
    key = data.get(field)
    if not isinstance(key, str) or not key:
        raise ValueError(f'{field} is required')
    if (data.get(f'{field}_format') or 'text') == 'hex':
        try:
            return bytes.fromhex(key.replace(' ', ''))
        except ValueError:
            raise ValueError(f'{field} is not valid hex')
    return key.encode('utf-8')


def _int(data, field, lo, hi):
    try:
        value = int(data.get(field))
    except (TypeError, ValueError):
        raise ValueError(f'{field} must be a number')
    if not lo <= value <= hi:
        raise ValueError(f'{field} must be between {lo} and {hi}')
    return value


def _text_result(text):
    return {'text': text}


def _bytes_result(raw, pattern=None):
    from engine.ctf.scoring import find_flags
    text = raw.decode('utf-8', errors='replace')
    result = {'text': text, 'hex': raw.hex()}
    ftype = encodings.detect_file_type(raw)
    if ftype:
        result['file_type'] = ftype
    flags = find_flags(text, pattern)
    if flags:
        result['flags'] = flags
    return result


CIPHER_OPERATIONS = {
    # name: (description, handler(data, text, pattern))
    'caesar_bruteforce': ('Try all 26 Caesar shifts (includes ROT13)',
                          lambda d, t, p: ciphers.caesar_bruteforce(t, p)),
    'rot47': ('ROT47', lambda d, t, p: _text_result(ciphers.rot47(t))),
    'atbash': ('Atbash', lambda d, t, p: _text_result(ciphers.atbash(t))),
    'affine_bruteforce': ('Try all 312 affine keys',
                          lambda d, t, p: ciphers.affine_bruteforce(t, p)),
    'vigenere_decrypt': ('Vigenère decrypt with a key',
                         lambda d, t, p: _text_result(ciphers.vigenere_decrypt(t, d.get('key') or ''))),
    'vigenere_encrypt': ('Vigenère encrypt with a key',
                         lambda d, t, p: _text_result(ciphers.vigenere_encrypt(t, d.get('key') or ''))),
    'vigenere_crack': ('Recover a Vigenère key (best with 100+ letters)',
                       lambda d, t, p: ciphers.vigenere_crack(t, p)),
    'rail_fence_bruteforce': ('Try rail fence with 2 to 20 rails',
                              lambda d, t, p: ciphers.rail_fence_bruteforce(t, p)),
    'morse_decode': ('Morse code to text', lambda d, t, p: _text_result(ciphers.morse_decode(t))),
    'morse_encode': ('Text to Morse code', lambda d, t, p: _text_result(ciphers.morse_encode(t))),
    'bacon_decode': ('Bacon cipher (A/B or 0/1)', lambda d, t, p: _text_result(ciphers.bacon_decode(t))),
    'a1z26_decode': ('Numbers 1-26 to letters', lambda d, t, p: _text_result(ciphers.a1z26_decode(t))),
    'xor_with_key': ('XOR with a known key',
                     lambda d, t, p: _bytes_result(ciphers.xor_bytes(_input_bytes(d, t), _key_bytes(d)), p)),
    'xor_bruteforce': ('Try all 256 single byte XOR keys',
                       lambda d, t, p: ciphers.xor_single_byte_bruteforce(_input_bytes(d, t), p)),
    'xor_repeating_crack': ('Recover a repeating XOR key',
                            lambda d, t, p: ciphers.xor_repeating_crack(_input_bytes(d, t), p)),
    'xor_known_plaintext': ('Recover a XOR key from a known prefix such as flag{',
                            lambda d, t, p: ciphers.xor_known_plaintext(
                                _input_bytes(d, t), _key_bytes(d, 'known'), p)),
}


@ctf_bp.route('/operations', methods=['GET'])
def operations():
    """List the cipher operations and decoders"""
    return success_response({
        'ciphers': {name: desc for name, (desc, _) in CIPHER_OPERATIONS.items()},
        'decoders': list(encodings.DECODERS),
    })


@ctf_bp.route('/magic', methods=['POST'])
@rate_limit
def magic():
    """Try chains of common encodings and rank the results"""
    data = _json()
    try:
        text = _input_text(data)
        depth = _int(data, 'depth', 1, 6) if data.get('depth') is not None else 4
    except ValueError as e:
        return error_response(str(e), 400)
    results = encodings.magic(text, pattern=data.get('flag_format') or None, max_depth=depth)
    return success_response(to_jsonable(results))


@ctf_bp.route('/decode', methods=['POST'])
@rate_limit
def decode():
    """Apply one decoder"""
    data = _json()
    try:
        text = _input_text(data)
        raw = encodings.decode(data.get('decoder') or '', text)
    except ValueError as e:
        return error_response(str(e), 400)
    return success_response(_bytes_result(raw, data.get('flag_format') or None))


@ctf_bp.route('/cipher', methods=['POST'])
@rate_limit
def cipher():
    """Run a cipher operation"""
    data = _json()
    op = data.get('operation')
    if op not in CIPHER_OPERATIONS:
        return error_response(f'Unknown operation: {op}', 400)
    try:
        text = _input_text(data)
        result = CIPHER_OPERATIONS[op][1](data, text, data.get('flag_format') or None)
    except ValueError as e:
        return error_response(str(e), 400)
    return success_response(to_jsonable(result))


def _with_upload(handler):
    file = request.files.get('file')
    if file is None or file.filename == '':
        return error_response('No file provided', 400)
    path = save_uploaded_file(file, strict=False)
    if not path:
        return error_response('Invalid or unsupported image file', 400)
    try:
        return handler(path)
    except ValueError as e:
        return error_response(str(e), 400)
    except Exception:
        current_app.logger.exception('CTF image tool failed')
        return error_response('Image scan failed', 500)
    finally:
        if os.path.exists(path):
            os.remove(path)


@ctf_bp.route('/stego-scan', methods=['POST'])
@token_required
@rate_limit
def stego_scan_route(user_id, role):
    """zsteg-style LSB sweep, appended data, embedded files, PNG chunks, strings"""
    pattern = request.form.get('flag_format') or None
    return _with_upload(lambda path: success_response(to_jsonable(stego_scan.full_scan(path, pattern))))


@ctf_bp.route('/bit-plane', methods=['POST'])
@token_required
@rate_limit
def bit_plane(user_id, role):
    """Render one bit plane of one channel as a PNG"""
    channel = request.form.get('channel', 'r')
    try:
        bit = int(request.form.get('bit', 0))
    except ValueError:
        return error_response('bit must be a number', 400)

    def handler(path):
        png = stego_scan.render_bit_plane(path, channel, bit)
        return send_file(io.BytesIO(png), mimetype='image/png')
    return _with_upload(handler)


@ctf_bp.route('/fix-png', methods=['POST'])
@token_required
@rate_limit
def fix_png(user_id, role):
    """Rewrite PNG width/height (and CRC) to reveal cropped content"""
    try:
        width = _int(request.form, 'width', 1, 20000)
        height = _int(request.form, 'height', 1, 20000)
    except ValueError as e:
        return error_response(str(e), 400)

    def handler(path):
        png = stego_scan.fix_png_dimensions(path, width, height)
        return send_file(io.BytesIO(png), mimetype='image/png', as_attachment=True,
                         download_name='fixed.png')
    return _with_upload(handler)
