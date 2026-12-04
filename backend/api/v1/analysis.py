"""
Steganography analysis API endpoints
"""

import io
import os
import uuid
import tempfile

from flask import Blueprint, request, current_app, send_file

from engine.stegnox_engine import ANALYSIS_METHODS, ENCODING_METHODS, to_jsonable
from ...auth.auth import token_required
from ...services import get_engine, get_storage
from ...utils.response import success_response, error_response
from ...utils.file_utils import save_uploaded_file
from ...utils.rate_limit import rate_limit

analysis_bp = Blueprint('analysis', __name__)


def _remove(path):
    if path and os.path.exists(path):
        os.remove(path)


@analysis_bp.route('/methods', methods=['GET'])
def list_methods():
    """List the analysis and encoding methods the API accepts"""
    return success_response({
        'analysis': list(ANALYSIS_METHODS),
        'encoding': list(ENCODING_METHODS),
    })


@analysis_bp.route('/analyze', methods=['POST'])
@token_required
@rate_limit
def analyze_image(user_id, role):
    """Analyze an image for steganography"""
    file = request.files.get('file')
    if file is None or file.filename == '':
        return error_response('No file provided', 400)

    raw_methods = (request.form.get('methods') or 'all').strip()
    if raw_methods == 'all':
        method_list = list(ANALYSIS_METHODS)
    else:
        method_list = [m.strip() for m in raw_methods.split(',') if m.strip()]
        unknown = [m for m in method_list if m not in ANALYSIS_METHODS]
        if unknown or not method_list:
            return error_response(f"Unknown analysis method(s): {', '.join(unknown) or 'none given'}", 400)

    filepath = save_uploaded_file(file)
    if not filepath:
        return error_response('Invalid or unsupported image file', 400)

    try:
        engine = get_engine()
        if method_list == list(ANALYSIS_METHODS):
            results = engine.extract_all_methods(filepath)
        else:
            results = {}
            for name in method_list:
                try:
                    results[name] = getattr(engine, name)(filepath)
                except Exception as e:
                    results[name] = {'error': str(e)}
            results = to_jsonable(results)

        get_storage().save_results(None, results)
        return success_response(results, 'Analysis completed successfully')
    except Exception:
        current_app.logger.exception('Analysis failed')
        return error_response('Analysis failed', 500)
    finally:
        _remove(filepath)


@analysis_bp.route('/encode', methods=['POST'])
@token_required
@rate_limit
def encode_message(user_id, role):
    """Hide a message in an image"""
    file = request.files.get('file')
    if file is None or file.filename == '':
        return error_response('No file provided', 400)

    message = request.form.get('message') or ''
    method = request.form.get('method', 'lsb_encoding')
    if not message:
        return error_response('No message provided', 400)
    max_len = current_app.config.get('MAX_MESSAGE_LENGTH', 10_000)
    if len(message) > max_len:
        return error_response(f'Message is longer than {max_len} characters', 400)
    if method not in ENCODING_METHODS:
        return error_response(f'Unknown encoding method: {method}', 400)

    input_path = save_uploaded_file(file)
    if not input_path:
        return error_response('Invalid or unsupported image file', 400)

    fd, output_path = tempfile.mkstemp(suffix='.png')
    os.close(fd)
    try:
        result = getattr(get_engine(), method)(input_path, message, output_path)
        if not result.get('success'):
            return error_response(result.get('error', 'Encoding failed'), 400)

        # The owner's ID is part of the name so only they can download it.
        filename = f"{user_id}_{uuid.uuid4().hex}.png"
        if not get_storage().save_image(output_path, filename=filename):
            return error_response('Failed to store encoded image', 500)

        return success_response({
            'message': result.get('message'),
            'filename': filename,
            'bits_used': result.get('bits_used'),
            'capacity': result.get('capacity'),
        }, 'Message encoded successfully')
    except Exception:
        current_app.logger.exception('Encoding failed')
        return error_response('Encoding failed', 500)
    finally:
        _remove(input_path)
        _remove(output_path)


@analysis_bp.route('/images/<filename>', methods=['GET'])
@token_required
@rate_limit
def get_image(filename, user_id, role):
    """Download an encoded image you created"""
    if role != 'admin' and not filename.startswith(f"{user_id}_"):
        return error_response('Image not found', 404)

    try:
        image_data = get_storage().get_image(filename)
    except ValueError:
        image_data = None
    if not image_data:
        return error_response('Image not found', 404)

    return send_file(
        io.BytesIO(image_data),
        mimetype='image/png',
        as_attachment=True,
        download_name=filename,
    )
