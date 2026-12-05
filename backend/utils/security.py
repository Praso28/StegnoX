"""
Security utilities for StegnoX backend
"""

from flask import request, current_app

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "img-src 'self' data: blob:; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)


def add_security_headers(response):
    """Add security headers to every response."""
    response.headers.setdefault('Content-Security-Policy', CONTENT_SECURITY_POLICY)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'

    if not current_app.debug and not current_app.testing and request.is_secure:
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'

    if request.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'

    return response


def configure_cors(app):
    """Enable CORS on /api/* for the origins in CORS_ORIGINS."""
    try:
        from flask_cors import CORS
    except ImportError:
        app.logger.warning("flask-cors not installed. CORS not configured.")
        return

    CORS(app, resources={
        r"/api/*": {
            "origins": app.config.get('CORS_ORIGINS', '*'),
            "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            "allow_headers": ["Content-Type", "Authorization"],
            "expose_headers": ["Content-Type", "Content-Disposition"],
            "max_age": 600,
        }
    })


def init_security(app):
    """Initialize security features for the application."""
    app.after_request(add_security_headers)
    configure_cors(app)
    app.logger.info("Security features initialized")
