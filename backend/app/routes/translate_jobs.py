"""Translation as a background job, for the website.

A translation takes minutes, longer than the proxy of a hosted app may keep one request open, so the
website starts a job, asks for its status, and then downloads the PDF. Jobs live in memory: run the
backend with a single worker process.
"""
import logging
import time
from queue import Queue
from threading import Lock, Thread
from uuid import uuid4

from flask import Blueprint, jsonify

from app.ml.pipeline import PipelineError, translate_manga
from app.routes.manga import read_translation_upload, translated_pdf_response

logger = logging.getLogger(__name__)
translate_jobs_bp = Blueprint('translate_jobs', __name__)

MAX_ACTIVE_JOBS = 5
KEEP_FINISHED_SECONDS = 3600

_jobs = {}
_queue = Queue()
_lock = Lock()
_worker = None


def _run_jobs():
    while True:
        job = _queue.get()
        with _lock:
            job["status"] = "running"
            pdf_bytes = job.pop("upload")
        try:
            outcome = {"status": "done", "result": translate_manga(pdf_bytes)}
        except PipelineError as error:
            outcome = {"status": "error", "error": str(error), "code": error.status}
        except Exception:
            logger.exception("Translation job failed.")
            outcome = {"status": "error", "error": "Translation failed.", "code": 500}
        with _lock:
            job.update(outcome, finished=time.time())


def _add_job(pdf_bytes):
    """Queue a translation and return its id, or None when too many are waiting."""
    global _worker
    with _lock:
        now = time.time()
        for job_id in [key for key, job in _jobs.items() if now - job.get("finished", now) > KEEP_FINISHED_SECONDS]:
            del _jobs[job_id]
        if sum(job["status"] in ("queued", "running") for job in _jobs.values()) >= MAX_ACTIVE_JOBS:
            return None
        if _worker is None:
            _worker = Thread(target=_run_jobs, name="translate-jobs", daemon=True)
            _worker.start()
        job_id = uuid4().hex
        _jobs[job_id] = {"status": "queued", "upload": pdf_bytes}
        _queue.put(_jobs[job_id])
        return job_id


def _find_job(job_id):
    with _lock:
        return dict(_jobs.get(job_id, {}))


@translate_jobs_bp.route('/translate/jobs', methods=['POST'])
def create_translate_job():
    try:
        pdf_bytes = read_translation_upload()
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    job_id = _add_job(pdf_bytes)
    if job_id is None:
        return jsonify({"error": "The translator is busy; please try again in a few minutes."}), 429
    return jsonify({"job_id": job_id, "status": "queued"}), 202


@translate_jobs_bp.route('/translate/jobs/<job_id>', methods=['GET'])
def translate_job_status(job_id):
    job = _find_job(job_id)
    if not job:
        return jsonify({"error": "Translation job not found or expired."}), 404
    return jsonify({key: job[key] for key in ("status", "error", "code") if key in job})


@translate_jobs_bp.route('/translate/jobs/<job_id>/result', methods=['GET'])
def translate_job_result(job_id):
    job = _find_job(job_id)
    if not job:
        return jsonify({"error": "Translation job not found or expired."}), 404
    if job["status"] != "done":
        return jsonify({"error": job.get("error", "The translation is not finished yet.")}), job.get("code", 409)
    return translated_pdf_response(job["result"])
