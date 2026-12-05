"""
Per-app service instances (user DB, job queue, storage, engine).

Services are stored on ``app.extensions`` so several app instances (for
example in tests) never share state through module globals.
"""

import os

from flask import current_app

from engine.stegnox_engine import StegnoxEngine
from jobqueue.job_queue import JobQueue
from storage.storage_service import StorageService

from .models.user_db import UserDatabase


def _get(name, factory):
    ext = current_app.extensions
    if name not in ext:
        ext[name] = factory()
    return ext[name]


def get_user_db():
    return _get('stegnox_user_db', lambda: UserDatabase(
        os.path.join(current_app.config['STORAGE_DIR'], 'users.json')))


def get_job_queue():
    return _get('stegnox_job_queue', lambda: JobQueue(storage_dir=current_app.config['QUEUE_DIR']))


def get_storage():
    return _get('stegnox_storage', lambda: StorageService(storage_dir=current_app.config['STORAGE_DIR']))


def get_engine():
    return _get('stegnox_engine', StegnoxEngine)
