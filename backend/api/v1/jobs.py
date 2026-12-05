"""
Job management API endpoints
"""

from flask import Blueprint, request

from jobqueue.job_queue import JobPriority, JobStatus
from ...auth.auth import token_required
from ...services import get_job_queue, get_storage
from ...utils.response import success_response, error_response
from ...utils.file_utils import save_uploaded_file
from ...utils.rate_limit import rate_limit

jobs_bp = Blueprint('jobs', __name__)

PRIORITIES = {'low': JobPriority.LOW, 'normal': JobPriority.NORMAL, 'high': JobPriority.HIGH}
STATUSES = {s.value: s for s in JobStatus}
OPTIONAL_FIELDS = ('started_at', 'completed_at', 'failed_at', 'metadata', 'worker_id', 'error')


def _format_job(job, include_results=False):
    data = {
        'job_id': job['job_id'],
        'status': job['status'].value,
        'priority': job['priority'].name.lower(),
        'created_at': job['created_at'],
        'updated_at': job['updated_at'],
    }
    for field in OPTIONAL_FIELDS:
        if field in job:
            data[field] = job[field]

    if include_results and job['status'] == JobStatus.COMPLETED:
        results = job.get('results')
        if results is None:
            stored = get_storage().get_results(job['job_id'])
            results = stored.get('results') if stored else None
        if results is not None:
            data['results'] = results
    return data


def _int_arg(name, default, minimum, maximum):
    try:
        value = int(request.args.get(name, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


def _owned(job, user_id, role):
    return role == 'admin' or job.get('metadata', {}).get('user_id') == user_id


@jobs_bp.route('', methods=['POST'])
@token_required
@rate_limit
def create_job(user_id, role):
    """Queue an image for full analysis"""
    file = request.files.get('file')
    if file is None or file.filename == '':
        return error_response('No file provided', 400)

    priority = PRIORITIES.get((request.form.get('priority') or 'normal').lower(), JobPriority.NORMAL)

    filepath = save_uploaded_file(file)
    if not filepath:
        return error_response('Invalid or unsupported image file', 400)

    queue = get_job_queue()
    job_id = queue.add_job(filepath, priority=priority, metadata={
        'user_id': user_id,
        'original_filename': file.filename,
        'delete_image_after': True,
    })
    job = queue.get_job(job_id)
    return success_response({
        'job_id': job_id,
        'status': job['status'].value,
        'created_at': job['created_at'],
    }, 'Job created successfully', 201)


@jobs_bp.route('', methods=['GET'])
@token_required
def list_jobs(user_id, role):
    """List your jobs (admins see every job)"""
    status_str = request.args.get('status')
    status = None
    if status_str:
        status = STATUSES.get(status_str.lower())
        if status is None:
            return error_response(f'Unknown status: {status_str}', 400)

    limit = _int_arg('limit', 10, 1, 100)
    offset = _int_arg('offset', 0, 0, 1_000_000)
    owner = None if role == 'admin' else user_id

    jobs = get_job_queue().list_jobs(status=status, limit=limit, offset=offset, user_id=owner)
    return success_response([_format_job(j) for j in jobs], 'Jobs retrieved successfully')


@jobs_bp.route('/<job_id>', methods=['GET'])
@token_required
def get_job(job_id, user_id, role):
    """Get one job, with results once it has completed"""
    job = get_job_queue().get_job(job_id)
    if not job or not _owned(job, user_id, role):
        return error_response('Job not found', 404)
    return success_response(_format_job(job, include_results=True), 'Job retrieved successfully')


@jobs_bp.route('/<job_id>', methods=['DELETE'])
@token_required
def cancel_job(job_id, user_id, role):
    """Cancel a pending job"""
    queue = get_job_queue()
    job = queue.get_job(job_id)
    if not job or not _owned(job, user_id, role):
        return error_response('Job not found', 404)
    if job['status'] != JobStatus.PENDING:
        return error_response('Only pending jobs can be cancelled', 400)
    if not queue.cancel_job(job_id):
        return error_response('Failed to cancel job', 409)
    return success_response(None, 'Job cancelled successfully')
