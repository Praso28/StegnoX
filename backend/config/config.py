"""
Configuration settings for the StegnoX backend.

All paths live under one data directory (``STEGNOX_DATA_DIR``, default
``<repo>/data``) so a single mounted volume holds everything in production.
"""

import os
import secrets
from datetime import timedelta

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _env_bool(name, default):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _env_list(name, default):
    value = os.environ.get(name)
    if not value:
        return default
    items = [item.strip() for item in value.split(",") if item.strip()]
    return items[0] if items == ["*"] else items


class Config:
    """Base configuration"""
    SECRET_KEY = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY') or SECRET_KEY
    DEBUG = False
    TESTING = False

    # Data locations
    DATA_DIR = os.environ.get('STEGNOX_DATA_DIR') or os.path.join(PROJECT_ROOT, 'data')
    UPLOAD_FOLDER = os.path.join(DATA_DIR, 'uploads')
    STORAGE_DIR = os.path.join(DATA_DIR, 'storage')
    QUEUE_DIR = os.path.join(DATA_DIR, 'queue')

    # Built React app served by Flask when present (single-container deploy)
    FRONTEND_DIST = os.environ.get('FRONTEND_DIST') or os.path.join(PROJECT_ROOT, 'frontend', 'dist')

    # File upload settings
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB limit
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'bmp'}
    MAX_MESSAGE_LENGTH = 10_000

    # JWT settings
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=int(os.environ.get('JWT_EXPIRES_HOURS', 12)))

    # Comma separated usernames that get the admin role when they register
    ADMIN_USERNAMES = os.environ.get('ADMIN_USERNAMES', '')

    # Background worker that processes queued jobs inside the API process
    RUN_WORKER = _env_bool('RUN_WORKER', True)

    # Trust X-Forwarded-* headers from this many proxies (Render, nginx, ...)
    PROXY_COUNT = int(os.environ.get('PROXY_COUNT', 0))

    # Rate limiting
    RATE_LIMIT = int(os.environ.get('RATE_LIMIT', 100))
    RATE_LIMIT_WINDOW = 3600
    RATE_LIMIT_BY_IP = True
    RATE_LIMIT_BY_USER = True

    # CORS: '*' or a comma separated list of origins
    CORS_ORIGINS = _env_list('CORS_ORIGINS', '*')

    # Optional Redis cache (disabled unless REDIS_URL is set)
    REDIS_URL = os.environ.get('REDIS_URL')
    CACHE_DEFAULT_TIMEOUT = 300
    CACHE_DISABLED_IN_DEBUG = True
    CACHE_MIN_DURATION = 0.1

    # Performance monitoring
    PERFORMANCE_MONITORING_ENABLED = True
    LOG_SLOW_REQUESTS = True
    SLOW_REQUEST_THRESHOLD = 1.0  # seconds

    @classmethod
    def init_app(cls, app, overrides=None):
        """Load this configuration into the app and create data folders.

        ``overrides`` may set DATA_DIR alone; the sub folders follow it.
        """
        app.config.from_object(cls)
        overrides = dict(overrides or {})
        if 'DATA_DIR' in overrides:
            data_dir = overrides['DATA_DIR']
            overrides.setdefault('UPLOAD_FOLDER', os.path.join(data_dir, 'uploads'))
            overrides.setdefault('STORAGE_DIR', os.path.join(data_dir, 'storage'))
            overrides.setdefault('QUEUE_DIR', os.path.join(data_dir, 'queue'))
        app.config.update(overrides)
        for key in ('UPLOAD_FOLDER', 'STORAGE_DIR', 'QUEUE_DIR'):
            os.makedirs(app.config[key], exist_ok=True)


class DevelopmentConfig(Config):
    DEBUG = True


class TestingConfig(Config):
    TESTING = True
    RUN_WORKER = False
    RATE_LIMIT = 10_000


class ProductionConfig(Config):
    RATE_LIMIT = int(os.environ.get('RATE_LIMIT', 200))

    @classmethod
    def init_app(cls, app, overrides=None):
        missing = [k for k in ('SECRET_KEY',) if not os.environ.get(k)]
        if missing:
            raise RuntimeError(
                f"Missing required environment variables for production: {', '.join(missing)}"
            )
        super().init_app(app, overrides)


config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig,
}
