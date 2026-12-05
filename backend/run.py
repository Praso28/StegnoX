"""
Development server for the StegnoX backend.

    python -m backend.run

Production uses gunicorn instead: gunicorn "backend.wsgi:app"
"""

import os

from backend.app import create_app

if __name__ == '__main__':
    app = create_app()
    port = int(os.environ.get('PORT', 5000))
    app.run(host='127.0.0.1', port=port, debug=app.debug, use_reloader=False)
