"""
File utility functions for StegnoX backend
"""

import os
import uuid
import logging
from flask import current_app
from .file_scanner import file_scanner

def allowed_file(filename):
    """
    Check if a file has an allowed extension

    Args:
        filename (str): Filename to check

    Returns:
        bool: True if file extension is allowed, False otherwise
    """
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in current_app.config['ALLOWED_EXTENSIONS']

# Saved files always get one of these fixed extensions, never user text.
SAFE_EXTENSIONS = {
    'png': 'png',
    'jpg': 'jpg',
    'jpeg': 'jpg',
    'gif': 'gif',
    'bmp': 'bmp',
}


def save_uploaded_file(file, strict=True):
    """
    Save an uploaded image under a random name in UPLOAD_FOLDER.

    The stored name is a UUID plus an extension from SAFE_EXTENSIONS, so no
    part of the client's filename reaches the filesystem path.

    Args:
        file: File object from request.files
        strict (bool): Fully decode the image. False only checks the file signature
            (CTF images are often deliberately broken).

    Returns:
        str: Path to the saved file or None if the file is invalid
    """
    logger = logging.getLogger('stegnox.file_utils')

    if not file or not allowed_file(file.filename or ''):
        return None
    ext = SAFE_EXTENSIONS.get(get_file_extension(file.filename))
    if ext is None:
        return None

    upload_dir = os.path.abspath(current_app.config['UPLOAD_FOLDER'])
    filepath = os.path.join(upload_dir, f"{uuid.uuid4().hex}.{ext}")
    try:
        file.save(filepath)
        is_safe, message = file_scanner.scan_file(filepath, strict=strict)
        if not is_safe:
            logger.warning(f"File security scan failed: {message}")
            os.remove(filepath)
            return None
        return filepath
    except Exception as e:
        logger.error(f"Error saving uploaded file: {str(e)}")
        if os.path.exists(filepath):
            os.remove(filepath)
        return None


def get_file_extension(filename):
    """
    Get the extension of a file

    Args:
        filename (str): Filename

    Returns:
        str: File extension or empty string if no extension
    """
    if '.' in filename:
        return filename.rsplit('.', 1)[1].lower()
    return ""
