"""
Authentication module for StegnoX backend
"""

import datetime
from functools import wraps

import jwt
from flask import request, jsonify, current_app


def generate_token(user_id, role='user', expiration=None):
    """Create a signed JWT for the user."""
    now = datetime.datetime.now(datetime.timezone.utc)
    if expiration is None:
        expiration = now + current_app.config.get(
            'JWT_ACCESS_TOKEN_EXPIRES', datetime.timedelta(hours=1)
        )
    payload = {'exp': expiration, 'iat': now, 'sub': user_id, 'role': role}
    return jwt.encode(payload, current_app.config['JWT_SECRET_KEY'], algorithm='HS256')


def decode_token(token):
    """Return the token payload, or None if it is invalid or expired."""
    try:
        return jwt.decode(token, current_app.config['JWT_SECRET_KEY'], algorithms=['HS256'])
    except jwt.InvalidTokenError:
        return None


def _bearer_token():
    auth_header = request.headers.get('Authorization', '')
    if auth_header.startswith('Bearer '):
        return auth_header[len('Bearer '):].strip() or None
    return None


def _auth_error(message, status):
    return jsonify({'success': False, 'message': message}), status


def _require(admin):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            token = _bearer_token()
            if not token:
                return _auth_error('Token is missing', 401)
            payload = decode_token(token)
            if not payload or 'sub' not in payload:
                return _auth_error('Token is invalid or expired', 401)
            role = payload.get('role', 'user')
            if admin and role != 'admin':
                return _auth_error('Admin privileges required', 403)
            kwargs['user_id'] = payload['sub']
            kwargs['role'] = role
            return f(*args, **kwargs)
        return decorated
    return decorator


token_required = _require(admin=False)
admin_required = _require(admin=True)
