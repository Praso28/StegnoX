"""
Authentication API endpoints
"""

import re

from flask import Blueprint, request, current_app

from ...models.user import User
from ...auth.auth import generate_token, token_required, admin_required
from ...services import get_user_db
from ...utils.response import success_response, error_response
from ...utils.rate_limit import rate_limit

auth_bp = Blueprint('auth', __name__)

USERNAME_RE = re.compile(r'^[A-Za-z0-9_.-]{3,32}$')
MIN_PASSWORD_LENGTH = 8


def _valid_email(email):
    """Simple structural check: one @, no spaces, a dot in the domain."""
    if len(email) > 254 or any(c.isspace() for c in email) or email.count('@') != 1:
        return False
    local, domain = email.split('@')
    return bool(local) and '.' in domain.strip('.') and '..' not in domain


def _admin_usernames():
    raw = current_app.config.get('ADMIN_USERNAMES') or ''
    return {name.strip().lower() for name in raw.split(',') if name.strip()}


@auth_bp.route('/register', methods=['POST'])
@rate_limit
def register():
    """Register a new user"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response('No input data provided', 400)

    username = str(data.get('username') or '').strip()
    email = str(data.get('email') or '').strip()
    password = str(data.get('password') or '')

    if not username or not email or not password:
        return error_response('Missing required fields', 400)
    if not USERNAME_RE.match(username):
        return error_response('Username must be 3-32 letters, numbers, dots, dashes or underscores', 400)
    if not _valid_email(email):
        return error_response('Invalid email address', 400)
    if len(password) < MIN_PASSWORD_LENGTH:
        return error_response(f'Password must be at least {MIN_PASSWORD_LENGTH} characters', 400)

    role = 'admin' if username.lower() in _admin_usernames() else 'user'
    user = User(username=username, email=email, role=role)
    user.set_password(password)

    success, message = get_user_db().add_user(user)
    if not success:
        return error_response(message, 409)

    token = generate_token(user.user_id, user.role)
    return success_response({'user': user.to_dict(), 'token': token},
                            'User registered successfully', 201)


@auth_bp.route('/login', methods=['POST'])
@rate_limit
def login():
    """Log a user in"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response('No input data provided', 400)

    username = str(data.get('username') or '').strip()
    password = str(data.get('password') or '')
    if not username or not password:
        return error_response('Missing required fields', 400)

    user_db = get_user_db()
    user = user_db.get_user_by_username(username)
    if not user or not user.check_password(password):
        return error_response('Invalid username or password', 401)

    user.update_last_login()
    user_db.update_user(user)

    token = generate_token(user.user_id, user.role)
    return success_response({'user': user.to_dict(), 'token': token}, 'Login successful')


@auth_bp.route('/me', methods=['GET'])
@token_required
def me(user_id, role):
    """Return the signed-in user"""
    user = get_user_db().get_user_by_id(user_id)
    if not user:
        return error_response('User not found', 401)
    return success_response({'user': user.to_dict()}, 'User retrieved successfully')


@auth_bp.route('/users', methods=['GET'])
@admin_required
@rate_limit
def list_users(user_id, role):
    """List all users (admin only)"""
    return success_response(get_user_db().list_users(), 'Users retrieved successfully')
