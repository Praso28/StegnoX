"""
StegnoX Backend Application

Creates the Flask app, registers the API and, when a built frontend is
present, serves the React single page app from the same origin.
"""

import os
import logging

from flask import Flask, jsonify, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import safe_join

from .config.config import config
from .api.v1.auth import auth_bp
from .api.v1.jobs import jobs_bp
from .api.v1.analysis import analysis_bp
from .api.v1.admin import admin_bp
from .api.v1.ctf import ctf_bp
from .utils.security import init_security
from .utils.cache import cache
from .utils.file_scanner import file_scanner
from .utils.performance import performance_monitor
from .utils.error_handler import setup_error_handlers

API_VERSION = 'v1'


def create_app(config_name=None, overrides=None):
    """
    Create and configure the Flask application

    Args:
        config_name (str): 'development', 'testing' or 'production'.
            Defaults to the FLASK_CONFIG environment variable.
        overrides (dict, optional): Extra config values (e.g. DATA_DIR).
    """
    config_name = config_name or os.environ.get('FLASK_CONFIG', 'development')
    app = Flask(__name__, static_folder=None)
    config[config_name].init_app(app, overrides)

    if not app.debug and not app.testing:
        logging.basicConfig(level=logging.INFO,
                            format='%(asctime)s %(levelname)s %(name)s: %(message)s')
        app.logger.setLevel(logging.INFO)

    if app.config.get('PROXY_COUNT'):
        n = app.config['PROXY_COUNT']
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=n, x_proto=n, x_host=n)

    setup_error_handlers(app)

    app.register_blueprint(auth_bp, url_prefix='/api/v1/auth')
    app.register_blueprint(jobs_bp, url_prefix='/api/v1/jobs')
    app.register_blueprint(analysis_bp, url_prefix='/api/v1/analysis')
    app.register_blueprint(admin_bp, url_prefix='/api/v1/admin')
    app.register_blueprint(ctf_bp, url_prefix='/api/v1/ctf')

    init_security(app)
    cache.init_app(app)
    file_scanner.init_app(app)
    performance_monitor.init_app(app)

    @app.route('/api/v1/health')
    def health():
        return jsonify({'status': 'ok', 'version': API_VERSION})

    @app.route('/api')
    @app.route('/api/v1')
    def api_info():
        return jsonify({'name': 'StegnoX API', 'version': API_VERSION, 'status': 'running'})

    _register_frontend(app)

    if app.config.get('RUN_WORKER'):
        from jobqueue.worker import start_background_worker
        app.extensions['stegnox_worker'] = start_background_worker(
            app.config['QUEUE_DIR'], app.config['STORAGE_DIR'])

    return app


def _register_frontend(app):
    """Serve the built React app (frontend/dist) with SPA fallback."""
    dist = app.config.get('FRONTEND_DIST')
    has_frontend = bool(dist) and os.path.isfile(os.path.join(dist, 'index.html'))

    @app.route('/', defaults={'path': ''})
    @app.route('/<path:path>')
    def frontend(path):
        if path.startswith('api/'):
            return jsonify({'success': False, 'message': 'Resource not found'}), 404
        if not has_frontend:
            return jsonify({'name': 'StegnoX API', 'version': API_VERSION, 'status': 'running'})
        full = safe_join(dist, path) if path else None
        if full and os.path.isfile(full):
            response = send_from_directory(dist, path)
            if path.startswith('assets/'):
                response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
            return response
        return send_from_directory(dist, 'index.html')
