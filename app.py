"""
CareerCompass - AI Powered Career Guidance Platform
Registration + Login + Dashboard + Settings + Recruiter Portal
+ Saved Jobs + Resume Builder
====================================================
Registration Module routes:
    - GET  /                -> redirects to /register
    - GET  /register        -> renders the registration page
    - POST /api/register    -> handles registration (AJAX/fetch)
    - GET  /api/check-email -> duplicate email check (AJAX/fetch)

Login Module routes (session-based auth):
    - GET  /login           -> renders the login page
    - POST /api/login       -> authenticates and starts a session
    - GET  /logout          -> clears the session, redirects to /login

Dashboard Module routes (login required):
    - GET  /dashboard       -> renders the student dashboard,
                                reading stats from SQLite

Settings Module routes (login required):
    - GET  /settings                    -> renders the settings page
    - POST /api/settings/account        -> updates profile fields
    - POST /api/settings/password       -> updates password (hashed)
    - POST /api/settings/notifications  -> updates notification prefs
    - POST /api/settings/privacy        -> updates profile visibility
    - POST /api/settings/appearance     -> updates theme preference

Recruiter Portal routes (separate session key: session['recruiter_id'],
entirely independent from the student session['student_id']):
    - GET  /recruiter/login              -> renders recruiter login page
    - POST /api/recruiter/login          -> authenticates recruiter, starts session
    - GET  /recruiter/logout             -> clears recruiter session only
    - GET  /recruiter/dashboard          -> recruiter dashboard, stats from SQLite
    - GET  /recruiter/post-job           -> renders post-job form
    - POST /api/recruiter/post-job       -> creates a job in SQLite
    - GET  /recruiter/manage-jobs        -> lists recruiter's jobs
    - GET  /api/recruiter/jobs/<id>      -> fetch one job (JSON, for edit modal)
    - POST /api/recruiter/jobs/<id>/update -> edit a job
    - POST /api/recruiter/jobs/<id>/delete -> delete a job
    - GET  /recruiter/applicants         -> lists applicants across recruiter's jobs
    - POST /api/recruiter/applications/<id>/status -> shortlist/reject/etc.
    - GET  /recruiter/company-profile    -> view company profile (stats, verification)
    - POST /api/recruiter/company-profile/update -> update allowed profile fields

Profile Module routes (login required):
    - GET  /profile                     -> renders the student profile page,
                                            reading everything from SQLite

Admin Portal routes (separate session key: session['admin_id'],
entirely independent from session['student_id'] and session['recruiter_id']):
    - GET  /admin/login          -> renders admin login page
    - POST /api/admin/login      -> authenticates admin, starts session
    - GET  /admin/logout         -> clears admin session only
    - GET  /admin/dashboard      -> admin dashboard, stats from SQLite
    - GET  /admin/students       -> Manage Students table
    - GET  /admin/student/<id>   -> View Student (read-only)
    - POST /api/admin/students/<id>/delete -> delete a student
    - GET  /admin/recruiters     -> Manage Recruiters table
    - GET  /admin/recruiter/<id> -> View Recruiter (read-only)
    - POST /api/admin/recruiters/<id>/delete -> delete a recruiter
    - GET  /admin/jobs           -> Manage Jobs table (all recruiters)
    - POST /api/admin/jobs/<id>/delete -> delete a job
    - GET  /admin/system         -> System Overview

Student Notification System routes (login required, session['student_id']):
    - GET  /notifications                          -> renders the notifications page
    - GET  /api/notifications                       -> this student's notifications
    - GET  /api/notifications/unread-count           -> unread count for the bell/badge
    - POST /api/notifications/<id>/read              -> mark one as read (scoped to owner)
    - POST /api/notifications/mark-all-read          -> mark all of this student's as read
    - GET  /jobs/<id>                                -> read-only job detail (notification target)

Saved Jobs Module routes (login required, session['student_id']):
    - GET  /saved-jobs                  -> renders the Saved Jobs page
    - POST /api/jobs/<id>/save          -> saves a job for the student
    - POST /api/jobs/<id>/unsave        -> removes a saved job
    - GET  /api/jobs/saved-ids          -> returns set of saved job IDs for current student

Resume Builder Module routes (login required, session['student_id']):
    - GET  /resume-builder              -> renders the Resume Builder page
    - GET  /api/resume                  -> returns stored resume JSON
    - POST /api/resume/save             -> persists resume JSON + template choice
    - POST /api/resume/pdf              -> generates and downloads a text-based PDF
"""

import re
import json
import copy
import hashlib
import logging
import os
import secrets
import sys
import threading
import time
import uuid
from io import BytesIO
from datetime import timedelta, datetime
from functools import wraps
from flask import (
    Flask, request, jsonify, render_template, redirect, url_for, session, Response,
    send_file, abort
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from resume_ai import analyze_resume_ai
from database import (
    init_db, init_pg_pool, close_pg_pool, DATABASE_BACKEND, email_exists, insert_student,
    begin_performance_diagnostics, end_performance_diagnostics,
    get_student_by_email, get_student_by_id, get_or_create_student_stats,
    get_notification_preferences, update_student_account,
    update_student_password, update_notification_preferences,
    update_privacy_mode, update_theme, get_complete_student_profile,
    # Recruiter Portal
    get_recruiter_by_email, get_recruiter_by_id, insert_job,
    get_jobs_by_recruiter, get_job_by_id, update_job, delete_job,
    get_recruiter_stats, get_recent_jobs, get_applications_for_recruiter,
    get_recent_applicants, update_application_status,
    get_company_registration_by_login_email, create_company_registration_request,
    get_company_registration_requests, get_company_registration_counts,
    get_company_registration_request, review_company_registration, update_company_rejection_reason,
    get_company_verification_report,
    get_company_registration_request_by_recruiter_email, update_recruiter_profile,

    # Admin Portal
    validate_admin, get_all_students, admin_delete_student,
    get_all_recruiters, get_recruiter_admin_stats, deactivate_recruiter, reactivate_recruiter,
    get_all_jobs, admin_delete_job, get_admin_dashboard_stats,
    get_recent_students, get_recent_recruiters, get_recent_jobs_all,
    get_recent_activity, get_latest_active_jobs, get_active_jobs_for_matching,
    get_job_filter_options, get_jobs_for_students,
    # Student Notification System
    create_notification, create_job_post_notifications,
    get_student_notifications, get_unread_notification_count,
    mark_notification_as_read, mark_all_notifications_as_read,
    get_job_details,
    # Saved Jobs & Resume Modules
    save_job, unsave_job, is_job_saved, get_saved_job_ids, get_saved_jobs_for_student,
    get_resume_data, save_resume_data,
    # Uploaded Resumes & Application system
    save_uploaded_resume, get_uploaded_resume, delete_uploaded_resume,
    save_resume_analysis, get_resume_analysis_for_student, is_uploaded_resume_referenced,
    student_has_any_resume, create_student_application, has_student_applied,
    get_applied_job_ids, get_student_job_interaction_ids, get_application_by_id, get_all_applications,
    increment_student_application_count, get_student_applications,
    get_application_status_counts, get_student_dashboard_metrics,
)
from resume_storage import (
    ResumeNotFoundError, ResumeStorageError,
    delete_pdf as delete_private_resume, object_exists as private_resume_exists,
    read_pdf as read_private_resume, upload_pdf as upload_private_resume,
)
from resume_analysis import analyze_pdf_bytes, calculate_resume_skill_score
from job_matching import compare_resume_to_job, calculate_hybrid_job_match
from resume_feedback import generate_rejection_feedback_analysis
from skill_gap import calculate_skill_gap
from course_recommendation import recommend_courses_for_student, get_all_courses
from company_verification import verify_company


app = Flask(__name__)
# Keep secrets out of source control. A random local fallback preserves the
# current SQLite development experience, but invalidates sessions on restart;
# every shared/production deployment must set FLASK_SECRET_KEY.
app.secret_key = os.environ.get("FLASK_SECRET_KEY")
if not app.secret_key:
    app.secret_key = secrets.token_urlsafe(32)
    app.logger.warning("FLASK_SECRET_KEY is unset; generated an ephemeral local development key.")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024


def _env_flag(name, default=False):
    """Read an explicit boolean environment setting without surprising defaults."""
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().casefold() in {"1", "true", "yes", "on"}


# Production-safe defaults. Local HTTP development remains possible unless a
# deployment explicitly enables HTTPS-only cookies. FLASK_DEBUG is opt-in.
_production_mode = os.environ.get("FLASK_ENV", "").strip().casefold() == "production"
app.config.update(
    DEBUG=_env_flag("FLASK_DEBUG", False),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=_env_flag("SESSION_COOKIE_SECURE", _production_mode),
    PERMANENT_SESSION_LIFETIME=timedelta(days=14),
    CSRF_ENABLED=True,
    CSRF_TOKEN_TTL_SECONDS=12 * 60 * 60,
    # Existing unit tests intentionally exercise endpoints directly. They can
    # opt in to enforcement with this flag; deployed applications always do.
    CSRF_ENFORCE_IN_TESTS=False,
    # Ranking every historical posting is not useful to students and scales
    # poorly. Job Match evaluates the 100 newest active public jobs.
    JOB_MATCH_MAX_JOBS=100,
)

PERFORMANCE_DIAGNOSTICS = _env_flag("PERFORMANCE_DIAGNOSTICS", False)
PERFORMANCE_SLOW_SECONDS = float(os.environ.get("PERFORMANCE_DIAGNOSTICS_SLOW_SECONDS", "1.0"))


def _performance_stage(name, action):
    """Time a named route stage only when the development diagnostic is enabled."""
    if not PERFORMANCE_DIAGNOSTICS:
        return action()
    started = time.perf_counter()
    try:
        return action()
    finally:
        duration = time.perf_counter() - started
        level = logging.WARNING if duration >= PERFORMANCE_SLOW_SECONDS else logging.INFO
        app.logger.log(level, "[PERF][STAGE] %s duration=%.3fs", name, duration)


def _job_match_stage(metrics, name, action):
    """Time a canonical Job Match step only for the opt-in diagnostic."""
    if metrics is None:
        return action()
    started = time.perf_counter()
    try:
        return action()
    finally:
        metrics[name] = metrics.get(name, 0.0) + time.perf_counter() - started


@app.before_request
def begin_request_performance_diagnostics():
    """Collect development-only request and DB timing without changing responses."""
    if not PERFORMANCE_DIAGNOSTICS:
        return None
    request._performance_started_at = time.perf_counter()
    request._performance_db_token = begin_performance_diagnostics()
    return None


@app.after_request
def log_request_performance_diagnostics(response):
    """Log safe request timing aggregates when PERFORMANCE_DIAGNOSTICS=1."""
    if not PERFORMANCE_DIAGNOSTICS:
        return response
    started = getattr(request, "_performance_started_at", None)
    if started is None:
        return response
    duration = time.perf_counter() - started
    db_state = end_performance_diagnostics(getattr(request, "_performance_db_token", None)) or {}
    level = logging.WARNING if duration >= PERFORMANCE_SLOW_SECONDS else logging.INFO
    label = "[PERF][SLOW]" if duration >= PERFORMANCE_SLOW_SECONDS else "[PERF]"
    app.logger.log(
        level,
        "%s %s %s -> %s in %.3fs db_queries=%d db_time=%.3fs db_acquire=%.3fs",
        label, request.method, request.path, response.status_code, duration,
        db_state.get("query_count", 0), db_state.get("query_seconds", 0.0),
        db_state.get("acquire_seconds", 0.0),
    )
    job_match_metrics = getattr(request, "_job_match_performance", None)
    if job_match_metrics is not None:
        app.logger.warning(
            "[PERF][JOB_MATCH] total=%.3fs request_setup=%.3fs student_lookup=%.3fs "
            "resume_metadata=%.3fs resume_analysis=%.3fs active_jobs=%.3fs interactions=%.3fs model_acquisition=%.3fs "
            "resume_embedding=%.3fs job_text=%.3fs job_embedding=%.3fs "
            "semantic=%.3fs deterministic=%.3fs ranking=%.3fs serialization=%.3fs "
            "jobs=%d resume_embedding_ops=%d job_embedding_ops=%d semantic_ops=%d "
            "model_cold=%s db_queries=%d db_time=%.3fs db_acquire=%.3fs",
            job_match_metrics.get("total_seconds", duration),
            job_match_metrics.get("request_setup_seconds", 0.0),
            job_match_metrics.get("student_lookup_seconds", 0.0),
            job_match_metrics.get("resume_metadata_seconds", 0.0),
            job_match_metrics.get("resume_analysis_seconds", 0.0),
            job_match_metrics.get("active_jobs_seconds", 0.0),
            job_match_metrics.get("student_job_state_seconds", 0.0),
            job_match_metrics.get("model_acquisition_seconds", 0.0),
            job_match_metrics.get("resume_embedding_seconds", 0.0),
            job_match_metrics.get("job_text_preparation_seconds", 0.0),
            job_match_metrics.get("job_embedding_seconds", 0.0),
            job_match_metrics.get("semantic_calculation_seconds", 0.0),
            job_match_metrics.get("deterministic_matching_seconds", 0.0),
            job_match_metrics.get("ranking_seconds", 0.0),
            job_match_metrics.get("response_serialization_seconds", 0.0),
            job_match_metrics.get("jobs_evaluated", 0),
            job_match_metrics.get("resume_embedding_operations", 0),
            job_match_metrics.get("job_embedding_operations", 0),
            job_match_metrics.get("semantic_similarity_operations", 0),
            job_match_metrics.get("model_cold", False),
            db_state.get("query_count", 0), db_state.get("query_seconds", 0.0),
            db_state.get("acquire_seconds", 0.0),
        )
    return response


@app.errorhandler(500)
def log_internal_server_error(error):
    """Preserve Flask's standard 500 response while retaining the root traceback in diagnostics."""
    if PERFORMANCE_DIAGNOSTICS:
        original = getattr(error, "original_exception", None)
        if original is not None:
            app.logger.error(
                "[PERF][500] %s %s exception=%s: %s",
                request.method, request.path, type(original).__name__, original,
                exc_info=(type(original), original, original.__traceback__),
            )
        else:
            app.logger.error("[PERF][500] %s %s without an attached exception", request.method, request.path)
    return error


def get_csrf_token():
    """Return the per-session CSRF token, rotating it after its TTL expires."""
    now = int(time.time())
    token = session.get("_csrf_token")
    issued_at = session.get("_csrf_issued_at", 0)
    if not token or not isinstance(issued_at, int) or now - issued_at >= app.config["CSRF_TOKEN_TTL_SECONDS"]:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
        session["_csrf_issued_at"] = now
    return token


@app.before_request
def protect_against_csrf():
    """Validate every unsafe browser request before route handling."""
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return None
    if not app.config["CSRF_ENABLED"]:
        return None
    if app.testing and not app.config["CSRF_ENFORCE_IN_TESTS"]:
        return None

    expected = session.get("_csrf_token")
    issued_at = session.get("_csrf_issued_at", 0)
    supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
    valid_age = isinstance(issued_at, int) and int(time.time()) - issued_at < app.config["CSRF_TOKEN_TTL_SECONDS"]
    valid = bool(expected and supplied and valid_age and secrets.compare_digest(expected, supplied))
    if valid:
        return None

    message = "Your form session has expired. Refresh the page and try again."
    if request.path.startswith("/api/") or request.is_json:
        return jsonify({"success": False, "message": message, "error": "csrf_failed"}), 400
    return Response(message, status=400, mimetype="text/plain")


@app.after_request
def add_csrf_client_support(response):
    """Expose only a random CSRF token to rendered same-origin HTML pages."""
    if response.mimetype == "text/html" and response.status_code < 400:
        marker = b"</head>"
        body = response.get_data()
        if marker in body and b"csrf.js" not in body:
            token = get_csrf_token()
            snippet = (
                '<meta name="csrf-token" content="' + token + '">'
                '<script src="/static/js/csrf.js"></script>'
            ).encode("utf-8")
            response.set_data(body.replace(marker, snippet + marker, 1))
    return response


@app.errorhandler(413)
def request_too_large(_error):
    """Return a safe, useful upload-size error without exposing internals."""
    message = "Uploaded file is too large. Resume PDFs must be 5 MB or smaller."
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "message": message}), 413
    return Response(message, status=413, mimetype="text/plain")


def configure_runtime_logging():
    """Ensure development-server access logs reach the active terminal."""
    access_logger = logging.getLogger("werkzeug")
    access_logger.setLevel(logging.INFO)
    if not access_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        access_logger.addHandler(handler)
    access_logger.propagate = False

# Files are deliberately kept outside /static so they cannot be fetched through
# a public URL. Every access goes through an authenticated authorization check.
RESUME_UPLOAD_DIR = os.path.join(app.instance_path, "resumes")
MAX_RESUME_SIZE = 5 * 1024 * 1024
SHARED_RESUME_STORAGE_REQUIRED = DATABASE_BACKEND == "postgres"

# How long a "Remember Me" session should persist.
REMEMBER_ME_DURATION_DAYS = 14

# ------------------------------------------------------------------
# Constants / simple server-side validation helpers
# ------------------------------------------------------------------
EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

VALID_CAREER_TYPES = {"Student", "Fresh Graduate", "Working Professional", "Career Switcher"}
VALID_JOB_PREFERENCES = {"Internship", "Full-Time Job", "Both", "Remote"}
VALID_PRIVACY_MODES = {"public", "private"}
VALID_THEMES = {"light", "dark", "system"}

# Recruiter Portal & Jobs Constants
VALID_JOB_TYPES = {"Full-Time", "Part-Time", "Internship", "Contract", "Remote"}
VALID_JOB_STATUSES = {"Active", "Closed"}
VALID_APPLICATION_STATUSES = {"Applied", "Shortlisted", "OA", "Interview", "Offer", "Rejected"}

# ------------------------------------------------------------------
# Background / Deterministic ML Model Warmup
# ------------------------------------------------------------------
_WARMUP_STARTED = False
_WARMUP_LOCK = threading.Lock()
_WARMUP_THREAD = None


def start_ml_warmup(wait=False):
    """Warms up SentenceTransformer model.

    If wait=True, blocks until warmup worker completes (deterministic startup).
    Otherwise runs in background thread.

    Skipped entirely when ML_MODEL_DISABLED=1 (recommended on Render Free 512 MB).
    The TF-IDF fallback in resume_intelligence.py handles all semantic scoring
    without loading the ~350-430 MB sentence-transformer model.
    """
    global _WARMUP_STARTED, _WARMUP_THREAD
    if "pytest" in sys.modules or os.environ.get("PYTEST_CURRENT_TEST"):
        return
    if os.environ.get("WERKZEUG_RUN_MAIN") == "false":
        return
    if os.environ.get("ML_MODEL_DISABLED", "0").strip() == "1":
        app.logger.info(
            "[ML WARMUP] Skipped: ML_MODEL_DISABLED=1. "
            "TF-IDF cosine similarity will be used for semantic job matching."
        )
        return

    with _WARMUP_LOCK:
        if not _WARMUP_STARTED:
            _WARMUP_STARTED = True

            def _warmup_worker():
                t0 = time.perf_counter()
                try:
                    from resume_intelligence import warmup_sentence_transformer
                    model = warmup_sentence_transformer()
                    elapsed = time.perf_counter() - t0
                    if model is not None:
                        app.logger.info("[ML WARMUP] all-MiniLM-L6-v2 loaded in %.2fs", elapsed)
                    else:
                        app.logger.warning("[ML WARMUP] ML model background warmup failed to load model.")
                except Exception:
                    app.logger.exception("[ML WARMUP] ML model background warmup failed.")

            _WARMUP_THREAD = threading.Thread(target=_warmup_worker, name="ML-Model-Warmup")
            _WARMUP_THREAD.start()

    if wait and _WARMUP_THREAD is not None and _WARMUP_THREAD.is_alive():
        _WARMUP_THREAD.join()



def login_required(view_func):
    """Decorator that blocks access to a route unless a session user exists."""
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("student_id"):
            return redirect(url_for("login", next=request.path))
        return view_func(*args, **kwargs)
    return wrapped


def recruiter_login_required(view_func):
    """
    Decorator that blocks access to a Recruiter Portal route unless a
    recruiter session exists. Fully independent of login_required above —
    checks session['recruiter_id'], never session['student_id'], so a
    logged-in student and a logged-in recruiter don't interfere with
    each other even when using the same browser.
    """
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("recruiter_id"):
            return redirect(url_for("recruiter_login", next=request.path))
        recruiter = get_recruiter_by_id(session["recruiter_id"])
        if recruiter is None or recruiter["account_status"] != "Active":
            session.pop("recruiter_id", None)
            session.pop("recruiter_email", None)
            session.pop("recruiter_company", None)
            return redirect(url_for("recruiter_login"))
        return view_func(*args, **kwargs)
    return wrapped


def admin_login_required(view_func):
    """
    Decorator that blocks access to an Admin Portal route unless an
    admin session exists. Checks session['admin_id'] only — completely
    independent of the student's and recruiter's session keys, so all
    three can be logged in simultaneously in the same browser without
    interfering with one another.
    """
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("admin_id"):
            return redirect(url_for("admin_login", next=request.path))
        return view_func(*args, **kwargs)
    return wrapped


def validate_registration_payload(data):
    """Validates incoming registration data. Returns (is_valid, errors_dict)."""
    errors = {}

    first_name = (data.get("first_name") or "").strip()
    last_name = (data.get("last_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    career_type = (data.get("career_type") or "").strip()
    job_preference = (data.get("job_preference") or "").strip()
    skills = data.get("skills") or []
    target_role = (data.get("target_role") or "").strip()

    if not first_name:
        errors["first_name"] = "First name is required."
    if not last_name:
        errors["last_name"] = "Last name is required."

    if not email:
        errors["email"] = "Email is required."
    elif not EMAIL_REGEX.match(email):
        errors["email"] = "Enter a valid email address."
    elif email_exists(email):
        errors["email"] = "This email is already registered."

    if not password:
        errors["password"] = "Password is required."
    elif len(password) < 8:
        errors["password"] = "Password must be at least 8 characters."

    if career_type not in VALID_CAREER_TYPES:
        errors["career_type"] = "Please select a valid career type."

    if job_preference not in VALID_JOB_PREFERENCES:
        errors["job_preference"] = "Please select a valid job preference."

    if not skills or not isinstance(skills, list) or len(skills) == 0:
        errors["skills"] = "Select at least one skill."

    if not target_role:
        errors["target_role"] = "Target role is required."

    return (len(errors) == 0), errors, {
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "password": password,
        "career_type": career_type,
        "job_preference": job_preference,
        "skills": skills,
        "target_role": target_role,
    }


# ------------------------------------------------------------------
# Routes
# ------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/register")
def register():
    return render_template("register.html")


@app.route("/api/check-email")
def check_email():
    """Live duplicate-email check used by Step 1 of the form."""
    email = (request.args.get("email") or "").strip().lower()
    if not email or not EMAIL_REGEX.match(email):
        return jsonify({"valid": False, "available": False, "message": "Invalid email format."}), 200

    exists = email_exists(email)
    return jsonify({
        "valid": True,
        "available": not exists,
        "message": "Email already registered." if exists else "Email is available."
    }), 200


@app.route("/api/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    is_valid, errors, clean = validate_registration_payload(data)

    if not is_valid:
        return jsonify({"success": False, "errors": errors}), 400

    password_hash = generate_password_hash(clean["password"])
    skills_str = ",".join(s.strip() for s in clean["skills"] if s.strip())

    try:
        insert_student(
            first_name=clean["first_name"],
            last_name=clean["last_name"],
            email=clean["email"],
            password_hash=password_hash,
            career_type=clean["career_type"],
            job_preference=clean["job_preference"],
            skills=skills_str,
            target_role=clean["target_role"],
        )
    except Exception as exc:  # pragma: no cover
        return jsonify({"success": False, "errors": {"general": f"Registration failed: {exc}"}}), 500

    return jsonify({
        "success": True,
        "message": "Registration successful!",
        "redirect": url_for("login")
    }), 201


@app.route("/login")
def login():
    # GET /login always renders the login page — no session-based
    # auto-redirect here. Redirecting to /dashboard when a stale
    # session["student_id"] happened to still be set was the exact
    # cause of the Register -> Sign In -> sometimes-Dashboard bug:
    # this route's behavior depended on browser session state instead
    # of being deterministic. The only route that should ever send a
    # student to /dashboard is a successful POST /api/login below.
    return render_template("login.html")


@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    remember_me = bool(data.get("remember_me"))

    errors = {}
    if not email:
        errors["email"] = "Email is required."
    elif not EMAIL_REGEX.match(email):
        errors["email"] = "Enter a valid email address."

    if not password:
        errors["password"] = "Password is required."

    if errors:
        return jsonify({"success": False, "errors": errors}), 400

    student = get_student_by_email(email)

    # Wrong email (no account with that email at all).
    if student is None:
        return jsonify({
            "success": False,
            "errors": {"email": "No account found with this email."}
        }), 401

    # Wrong password.
    if not check_password_hash(student["password_hash"], password):
        return jsonify({
            "success": False,
            "errors": {"password": "Incorrect password."}
        }), 401

    # Success — establish the session.
    session.clear()
    session["student_id"] = student["id"]
    session["student_email"] = student["email"]
    session["student_name"] = f"{student['first_name']} {student['last_name']}"

    if remember_me:
        session.permanent = True
        app.permanent_session_lifetime = timedelta(days=REMEMBER_ME_DURATION_DAYS)
    else:
        session.permanent = False

    return jsonify({
        "success": True,
        "message": "Login successful!",
        "redirect": url_for("dashboard")
    }), 200


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


def compute_skill_score(student, uploaded=None, analysis=None):
    """
    Calculates a 0-100 technical Skill Score based exclusively on the student's
    currently active uploaded resume via calculate_resume_skill_score(resume_analysis).
    
    Returns:
        (score: int | None, skill_count: int, display_skills: list[str], available: bool, message: str)
    """
    student_id = student["id"] if isinstance(student, dict) and "id" in student else student
    if uploaded is None:
        uploaded = get_uploaded_resume(student_id)
    if analysis is None:
        analysis = get_resume_analysis_for_student(student_id)

    if not uploaded or not analysis or analysis.get("status") != "completed":
        msg = "Upload a resume to calculate"
        if uploaded and analysis and analysis.get("status") in ("empty", "scanned", "error"):
            msg = "Your PDF could not be parsed. Please re-upload a text-based PDF."
        return None, 0, [], False, msg

    res = calculate_resume_skill_score(analysis)
    if not res.get("available"):
        return None, 0, [], False, res.get("message", "Resume analysis unavailable")

    return res["score"], res["skill_count"], res["skills"], True, res.get("message", "")


def compute_profile_strength(student):
    """
    Derives a 0-100 profile completeness percentage from how many of the
    student's stored profile fields are actually filled in.
    """
    fields = [
        student["first_name"], student["last_name"], student["email"],
        student["career_type"], student["job_preference"],
        student["skills"], student["target_role"],
    ]
    filled = sum(1 for f in fields if f and str(f).strip())
    strength = round((filled / len(fields)) * 100)
    return strength


def get_dashboard_profile_completion(student, has_resume):
    """Profile completion based only on fields CareerCompass actually stores."""
    components = {
        "name": bool((student.get("first_name") or "").strip() and (student.get("last_name") or "").strip()),
        "email": bool((student.get("email") or "").strip()),
        "career preferences": bool((student.get("career_type") or "").strip() and (student.get("job_preference") or "").strip()),
        "skills": bool((student.get("skills") or "").strip()),
        "target role": bool((student.get("target_role") or "").strip()),
        "phone": bool((student.get("phone") or "").strip()),
        "website": bool((student.get("website") or "").strip()),
        "location": bool((student.get("location") or "").strip()),
        "resume": has_resume,
    }
    missing = [name for name, complete in components.items() if not complete]
    return round((len(components) - len(missing)) / len(components) * 100), missing


def get_canonical_job_matches_for_student(student_id, jobs=None, uploaded_resume=None, resume_analysis=None,
                                          performance=None):
    """
    Single source of truth for personalized job match calculations.
    Calculates hybrid Job Match scores across active jobs using the student's current active resume
    via calculate_hybrid_job_match(resume_analysis, job).
    
    Returns:
        (has_resume: bool, sorted_matches: list[dict])
    """
    # Preserve the established candidate-query behavior (including its bounded
    # limit) before inspecting resume state.
    if jobs is None:
        jobs = _job_match_stage(
            performance, "active_jobs_seconds", lambda: get_jobs_for_students(
                search="", job_type="All", location="All", experience="All",
                date_posted="any", sort="newest", limit=app.config["JOB_MATCH_MAX_JOBS"],
            )
        )

    if uploaded_resume is None:
        uploaded_resume = _job_match_stage(
            performance, "resume_metadata_seconds", lambda: get_uploaded_resume(student_id)
        )
    if resume_analysis is None:
        resume_analysis = _job_match_stage(
            performance, "resume_analysis_seconds", lambda: get_resume_analysis_for_student(student_id)
        )

    if not uploaded_resume or not resume_analysis or resume_analysis.get("status") != "completed":
        return False, []

    saved_ids, applied_ids = _job_match_stage(
        performance, "student_job_state_seconds", lambda: get_student_job_interaction_ids(student_id)
    )

    from resume_intelligence import get_resume_combined_text, encode_text, get_sentence_transformer_with_status
    model, model_cold = _job_match_stage(
        performance, "model_acquisition_seconds", get_sentence_transformer_with_status
    )
    if performance is not None:
        performance["model_cold"] = model_cold
    resume_text = get_resume_combined_text(resume_analysis)
    resume_embedding = _job_match_stage(
        performance, "resume_embedding_seconds", lambda: encode_text(resume_text, model=model)
    ) if resume_text else None
    if performance is not None and resume_embedding is not None:
        performance["resume_embedding_operations"] = 1

    matches = []
    for job in jobs:
        job_dict = dict(job)
        match_res = calculate_hybrid_job_match(
            resume_analysis, job_dict, resume_embedding=resume_embedding,
            semantic_model=model, performance=performance,
        )
        matches.append({
            "job": {
                **job_dict,
                "is_saved": job_dict["id"] in saved_ids,
                "is_applied": job_dict["id"] in applied_ids,
            },
            "match": match_res,
        })

    _job_match_stage(
        performance, "ranking_seconds",
        lambda: matches.sort(
            key=lambda m: (m["match"]["overall_match_percentage"], m["job"].get("created_at") or ""),
            reverse=True,
        ),
    )
    if performance is not None:
        performance["jobs_evaluated"] = len(matches)
    return True, matches


def get_dashboard_job_matches(student, jobs, limit=5, uploaded_resume=None, resume_analysis=None):
    """Score active jobs using the student's active resume via the canonical Job Match engine."""
    student_id = student["id"]
    has_resume, canonical_matches = get_canonical_job_matches_for_student(
        student_id, jobs=jobs, uploaded_resume=uploaded_resume, resume_analysis=resume_analysis
    )

    if has_resume and canonical_matches:
        dashboard_matches = []
        for item in canonical_matches[:limit]:
            match_job = dict(item["job"])
            match_job["match_score"] = item["match"]["overall_match_percentage"]
            dashboard_matches.append(match_job)
        return dashboard_matches

    # Resume-derived matching has one canonical source: the active uploaded
    # resume and its completed analysis. Profile skills remain useful profile
    # data, but must never be presented as a resume match score.
    return []


@app.route("/dashboard")
@login_required
def dashboard():
    student = _performance_stage("dashboard.student_lookup", lambda: get_student_by_id(session["student_id"]))

    # Session references a student that no longer exists in the DB —
    # treat as logged out rather than crashing.
    if student is None:
        session.clear()
        return redirect(url_for("login"))

    uploaded_resume = _performance_stage("dashboard.resume_metadata", lambda: get_uploaded_resume(student["id"]))
    resume_analysis = _performance_stage("dashboard.resume_analysis", lambda: get_resume_analysis_for_student(student["id"]))
    has_resume = bool(uploaded_resume and resume_analysis and resume_analysis.get("status") == "completed")

    skill_score, skill_count, detected_skills, skill_score_available, skill_score_msg = _performance_stage(
        "dashboard.skill_score", lambda: compute_skill_score(
            student["id"], uploaded=uploaded_resume, analysis=resume_analysis
        )
    )
    student_skills = [s.strip() for s in (student["skills"] or "").split(",") if s.strip()]
    dashboard_metrics = _performance_stage(
        "dashboard.metrics", lambda: get_student_dashboard_metrics(student["id"], has_resume=has_resume)
    )
    profile_strength, missing_profile_fields = get_dashboard_profile_completion(student, dashboard_metrics["has_resume"])
    # The dashboard only renders five latest opportunities; it no longer needs
    # the former 50-job matching candidate set.
    all_active_jobs = _performance_stage(
        "dashboard.active_jobs", lambda: get_active_jobs_for_matching(limit=5)
    )
    # Full ranking calls the canonical semantic Job Match engine once for every
    # active job.  It is deliberately kept off this normal page-render path:
    # a dashboard visit must not turn into an unbounded matching batch.  The
    # Job Match page/API remains the single, canonical place that calculates
    # and presents scores for the current active resume.
    top_matches = []
    new_match_count = 0
    pending_actions = dashboard_metrics["interview_count"]
    pending_actions += 1 if not dashboard_metrics["has_resume"] else 0
    pending_actions += 1 if missing_profile_fields else 0

    hour = datetime.now().hour
    if hour < 12:
        greeting = "morning"
    elif hour < 17:
        greeting = "afternoon"
    else:
        greeting = "evening"

    latest_jobs = all_active_jobs[:5]

    return _performance_stage("dashboard.template", lambda: render_template(
        "dashboard.html",
        student=student,
        first_name=(student["first_name"] or "there").strip() or "there",
        last_name=student["last_name"],
        full_name=f"{student['first_name']} {student['last_name']}",
        initial=student["first_name"][0].upper() if student["first_name"] else "S",
        target_role=student["target_role"],
        skills=student_skills,
        greeting=greeting,
        applications_sent=dashboard_metrics["application_count"],
        applications_week_delta=dashboard_metrics["application_week_delta"],
        interviews_scheduled=dashboard_metrics["interview_count"],
        interviews_week_delta=dashboard_metrics["interview_week_delta"],
        skill_score=skill_score,
        skill_count=skill_count,
        skill_score_available=skill_score_available,
        skill_score_msg=skill_score_msg,
        profile_strength=profile_strength,
        missing_profile_fields=missing_profile_fields,
        pending_actions=pending_actions,
        new_match_count=new_match_count,
        top_matches=top_matches,
        job_match_available=has_resume,
        chart_data=dashboard_metrics["chart"],
        has_activity=dashboard_metrics["has_activity"],
        latest_jobs=latest_jobs,
    ))


@app.route("/applications")
@login_required
def application_tracker():
    """Student view of the same application records recruiters update."""
    student = get_student_by_id(session["student_id"])
    if student is None:
        session.clear()
        return redirect(url_for("login"))

    status_filter = (request.args.get("status") or "All").strip()
    search = (request.args.get("search") or "").strip().lower()
    sort = (request.args.get("sort") or "updated").strip()
    valid_filters = {"All", "Applied", "Shortlisted", "OA", "Interview", "Offer", "Rejected"}
    if status_filter not in valid_filters:
        status_filter = "All"
    if sort not in {"updated", "applied", "company", "status"}:
        sort = "updated"

    applications = get_student_applications(student["id"])
    stages = ("Applied", "Shortlisted", "OA", "Interview", "Offer")
    for application in applications:
        changed_by_status = {event["status"]: event["changed_at"] for event in application["history"]}
        application["timeline"] = [
            {"status": stage, "completed": stage in changed_by_status, "changed_at": changed_by_status.get(stage)}
            for stage in stages
        ]
        application["rejected_at"] = changed_by_status.get("Rejected")
        application["company_initial"] = (application["company_name"] or "?")[0].upper()
        for source, target in (("applied_at", "applied_display"), ("last_updated", "updated_display")):
            try:
                application[target] = datetime.fromisoformat(application[source]).strftime("%d %b %Y")
            except (TypeError, ValueError):
                application[target] = application[source] or "Unavailable"

    if status_filter != "All":
        applications = [item for item in applications if item["status"] == status_filter]
    if search:
        applications = [
            item for item in applications
            if search in item["job_title"].lower()
            or search in item["company_name"].lower()
            or search in (item["job_location"] or "").lower()
        ]
    sort_key = {
        "updated": lambda item: item["last_updated"] or item["applied_at"],
        "applied": lambda item: item["applied_at"],
        "company": lambda item: item["company_name"].lower(),
        "status": lambda item: item["status"],
    }[sort]
    applications.sort(key=sort_key, reverse=sort in {"updated", "applied"})

    status_counts = get_application_status_counts(student["id"])
    chart_colors = {
        "Applied": "#94A3B8", "Shortlisted": "#10B981", "OA": "#0EA5E9",
        "Interview": "#14B8A6", "Offer": "#22C55E", "Rejected": "#EF4444",
    }
    if status_counts["Total"]:
        cumulative = 0
        stops = []
        for status, color in chart_colors.items():
            start = cumulative * 100 / status_counts["Total"]
            cumulative += status_counts[status]
            end = cumulative * 100 / status_counts["Total"]
            stops.append(f"{color} {start:.2f}% {end:.2f}%")
        donut_background = "conic-gradient(" + ", ".join(stops) + ")"
    else:
        donut_background = "conic-gradient(#E2E8F0 0 100%)"

    return render_template(
        "application_tracker.html",
        student=student,
        full_name=f"{student['first_name']} {student['last_name']}",
        initial=student["first_name"][0].upper() if student["first_name"] else "S",
        applications=applications,
        status_counts=status_counts,
        donut_background=donut_background,
        active_status=status_filter,
        search=search,
        sort=sort,
    )


@app.route("/applications/<int:application_id>/feedback")
@login_required
def application_rejection_feedback_page(application_id):
    student_id = session["student_id"]
    feedback_data = generate_rejection_feedback_analysis(application_id, student_id)
    if not feedback_data.get("success"):
        error_msg = feedback_data.get("message", "Unable to view feedback.")
        if feedback_data.get("error_code") == "unauthorized":
            abort(403)
        if feedback_data.get("error_code") == "not_found":
            abort(404)
        return render_template("rejection_feedback.html", feedback=None, error_message=error_msg)

    return render_template("rejection_feedback.html", feedback=feedback_data, error_message=None)


@app.route("/api/applications/<int:application_id>/feedback")
@login_required
def api_application_rejection_feedback(application_id):
    student_id = session["student_id"]
    feedback_data = generate_rejection_feedback_analysis(application_id, student_id)
    if not feedback_data.get("success"):
        status_code = 403 if feedback_data.get("error_code") == "unauthorized" else 404
        return jsonify(feedback_data), status_code
    return jsonify(feedback_data), 200


@app.route("/profile")
@login_required
def profile():
    profile_data = get_complete_student_profile(session["student_id"])

    # Session references a student that no longer exists in the DB —
    # treat as logged out rather than crashing (same pattern as /dashboard).
    if profile_data is None:
        session.clear()
        return redirect(url_for("login"))

    # Reuses the exact same scoring logic already used on the Dashboard,
    # so the numbers shown here always agree with the Dashboard's.
    skill_score, skill_count, detected_skills, skill_score_available, skill_score_msg = compute_skill_score(profile_data["id"])
    profile_strength = compute_profile_strength(profile_data)

    student_skills = [s.strip() for s in (profile_data["skills"] or "").split(",") if s.strip()]

    member_since = profile_data["created_at"]
    try:
        member_since = datetime.fromisoformat(profile_data["created_at"]).strftime("%B %Y")
    except (ValueError, TypeError):
        pass

    return render_template(
        "student_profile.html",
        student=profile_data,
        first_name=profile_data["first_name"],
        last_name=profile_data["last_name"],
        full_name=f"{profile_data['first_name']} {profile_data['last_name']}",
        initial=profile_data["first_name"][0].upper() if profile_data["first_name"] else "S",
        target_role=profile_data["target_role"],
        skills=student_skills,
        member_since=member_since,
        applications_sent=profile_data["applications_sent"],
        interviews_scheduled=profile_data["interviews_scheduled"],
        skill_score=skill_score,
        skill_count=skill_count,
        skill_score_available=skill_score_available,
        skill_score_msg=skill_score_msg,
        profile_strength=profile_strength,
    )


@app.route("/settings")
@login_required
def settings():
    student = get_student_by_id(session["student_id"])

    if student is None:
        session.clear()
        return redirect(url_for("login"))

    notification_prefs = get_notification_preferences(student)

    return render_template(
        "settings.html",
        student=student,
        full_name=f"{student['first_name']} {student['last_name']}",
        initial=student["first_name"][0].upper() if student["first_name"] else "S",
        notification_prefs=notification_prefs,
    )


@app.route("/api/settings/account", methods=["POST"])
@login_required
def api_settings_account():
    data = request.get_json(silent=True) or {}
    student_id = session["student_id"]

    first_name = (data.get("first_name") or "").strip()
    last_name = (data.get("last_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    phone = (data.get("phone") or "").strip()
    website = (data.get("website") or "").strip()
    location = (data.get("location") or "").strip()

    errors = {}
    if not first_name:
        errors["first_name"] = "First name is required."
    if not last_name:
        errors["last_name"] = "Last name is required."
    if not email:
        errors["email"] = "Email is required."
    elif not EMAIL_REGEX.match(email):
        errors["email"] = "Enter a valid email address."
    else:
        existing = get_student_by_email(email)
        if existing is not None and existing["id"] != student_id:
            errors["email"] = "This email is already in use by another account."

    if errors:
        return jsonify({"success": False, "errors": errors}), 400

    update_student_account(student_id, first_name, last_name, email, phone, website, location)

    # Keep the session's cached display name in sync.
    session["student_name"] = f"{first_name} {last_name}"
    session["student_email"] = email

    return jsonify({"success": True, "message": "Personal information updated."}), 200


@app.route("/api/settings/password", methods=["POST"])
@login_required
def api_settings_password():
    data = request.get_json(silent=True) or {}
    student_id = session["student_id"]

    current_password = data.get("current_password") or ""
    new_password = data.get("new_password") or ""
    confirm_password = data.get("confirm_password") or ""

    student = get_student_by_id(student_id)
    if student is None:
        session.clear()
        return jsonify({"success": False, "errors": {"general": "Session expired."}}), 401

    errors = {}
    if not current_password:
        errors["current_password"] = "Current password is required."
    elif not check_password_hash(student["password_hash"], current_password):
        errors["current_password"] = "Current password is incorrect."

    if not new_password:
        errors["new_password"] = "New password is required."
    elif len(new_password) < 8:
        errors["new_password"] = "New password must be at least 8 characters."

    if not confirm_password:
        errors["confirm_password"] = "Please confirm your new password."
    elif new_password and confirm_password != new_password:
        errors["confirm_password"] = "Passwords do not match."

    if errors:
        return jsonify({"success": False, "errors": errors}), 400

    new_hash = generate_password_hash(new_password)
    update_student_password(student_id, new_hash)

    return jsonify({"success": True, "message": "Password updated successfully."}), 200


@app.route("/api/settings/notifications", methods=["POST"])
@login_required
def api_settings_notifications():
    data = request.get_json(silent=True) or {}
    student_id = session["student_id"]

    preferences = {
        "email_notifications": bool(data.get("email_notifications")),
        "push_notifications": bool(data.get("push_notifications")),
        "interview_alerts": bool(data.get("interview_alerts")),
        "application_updates": bool(data.get("application_updates")),
        "course_recommendations": bool(data.get("course_recommendations")),
    }

    update_notification_preferences(student_id, preferences)

    return jsonify({"success": True, "message": "Notification preferences saved.", "preferences": preferences}), 200


@app.route("/api/settings/privacy", methods=["POST"])
@login_required
def api_settings_privacy():
    data = request.get_json(silent=True) or {}
    student_id = session["student_id"]
    privacy_mode = (data.get("privacy_mode") or "").strip().lower()

    if privacy_mode not in VALID_PRIVACY_MODES:
        return jsonify({"success": False, "errors": {"privacy_mode": "Select a valid visibility option."}}), 400

    update_privacy_mode(student_id, privacy_mode)

    return jsonify({"success": True, "message": "Privacy settings saved.", "privacy_mode": privacy_mode}), 200


@app.route("/api/settings/appearance", methods=["POST"])
@login_required
def api_settings_appearance():
    data = request.get_json(silent=True) or {}
    student_id = session["student_id"]
    theme = (data.get("theme") or "").strip().lower()

    if theme not in VALID_THEMES:
        return jsonify({"success": False, "errors": {"theme": "Select a valid theme."}}), 400

    update_theme(student_id, theme)

    return jsonify({"success": True, "message": "Appearance preference saved.", "theme": theme}), 200


# ==================================================================
# Recruiter Portal routes
# ==================================================================

def validate_company_registration_payload(data):
    required_fields = {
        "company_name": "Company name", "company_email": "Company email",
        "company_phone": "Company phone", "industry": "Industry",
        "company_size": "Company size", "company_location": "Company location",
        "company_description": "Company description", "recruiter_name": "Recruiter name",
        "recruiter_designation": "Recruiter designation", "recruiter_contact": "Recruiter contact",
        "recruiter_email": "Recruiter email", "login_email": "Login email",
        "password": "Password", "confirm_password": "Password confirmation",
    }
    clean = {key: (data.get(key) or "").strip() for key in required_fields}
    clean["company_website"] = (data.get("company_website") or "").strip()
    errors = {key: f"{label} is required." for key, label in required_fields.items() if not clean[key]}
    for key in ("company_email", "recruiter_email", "login_email"):
        if clean[key] and not EMAIL_REGEX.match(clean[key]):
            errors[key] = "Enter a valid email address."
        clean[key] = clean[key].lower()
    for key in ("company_phone", "recruiter_contact"):
        digits = re.sub(r"\D", "", clean[key])
        if clean[key] and len(digits) < 7:
            errors[key] = "Enter a valid contact number."
    if clean["company_website"] and not re.match(r"^https?://[^\s]+$", clean["company_website"], re.I):
        errors["company_website"] = "Website must start with http:// or https://."
    if clean["password"] and len(clean["password"]) < 8:
        errors["password"] = "Password must be at least 8 characters."
    if clean["password"] != clean["confirm_password"]:
        errors["confirm_password"] = "Passwords do not match."
    return not errors, errors, clean


@app.route("/recruiter/register")
def recruiter_register():
    return render_template("recruiter_register.html")


@app.route("/api/recruiter/register", methods=["POST"])
def api_recruiter_register():
    data = request.get_json(silent=True) or {}
    is_valid, errors, clean = validate_company_registration_payload(data)
    if not is_valid:
        return jsonify({"success": False, "errors": errors}), 400
    clean["password_hash"] = generate_password_hash(clean.pop("password"))
    clean.pop("confirm_password", None)
    try:
        result = create_company_registration_request(clean)
    except Exception as exc:
        app.logger.exception("Company registration failed: %s", exc)
        return jsonify({"success": False, "errors": {"general": "Registration could not be submitted. Please try again."}}), 500
    if result["result"] == "duplicate":
        return jsonify({"success": False, "errors": {"general": "A company registration request or account already exists for this email."}}), 409
    return jsonify({"success": True, "message": "Your company registration has been submitted successfully and is awaiting admin approval.", "redirect": url_for("recruiter_login")}), 201

@app.route("/recruiter/login")
def recruiter_login():
    if session.get("recruiter_id"):
        return redirect(url_for("recruiter_dashboard"))
    return render_template("recruiter_login.html")


@app.route("/api/recruiter/login", methods=["POST"])
def api_recruiter_login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    remember_me = bool(data.get("remember_me"))

    errors = {}
    if not email:
        errors["email"] = "Company email is required."
    elif not EMAIL_REGEX.match(email):
        errors["email"] = "Enter a valid email address."

    if not password:
        errors["password"] = "Password is required."

    if errors:
        return jsonify({"success": False, "errors": errors}), 400

    recruiter = get_recruiter_by_email(email)

    if recruiter is None:
        request_record = get_company_registration_by_login_email(email)
        if request_record is not None:
            message = "Your company registration is currently under review." if request_record["status"] == "Pending" else "Your company registration request was rejected. Please contact support or submit a new request if permitted."
            return jsonify({"success": False, "errors": {"email": message}}), 403
        return jsonify({
            "success": False,
            "errors": {"email": "No recruiter account found with this email."}
        }), 401

    if recruiter["account_status"] != "Active":
        message = (
            "Recruiter account is inactive. Please contact an administrator."
            if recruiter["account_status"] == "Inactive"
            else "This recruiter account is not active."
        )
        return jsonify({"success": False, "errors": {"email": message}}), 403

    if not check_password_hash(recruiter["password_hash"], password):
        return jsonify({
            "success": False,
            "errors": {"password": "Incorrect password."}
        }), 401

    # Only touch recruiter-namespaced session keys — never session.clear(),
    # so an existing student session in the same browser is left intact.
    session["recruiter_id"] = recruiter["id"]
    session["recruiter_email"] = recruiter["email"]
    session["recruiter_company"] = recruiter["company_name"]

    if remember_me:
        session.permanent = True
        app.permanent_session_lifetime = timedelta(days=REMEMBER_ME_DURATION_DAYS)

    return jsonify({
        "success": True,
        "message": "Login successful!",
        "redirect": url_for("recruiter_dashboard")
    }), 200


@app.route("/recruiter/logout")
def recruiter_logout():
    # Pop only recruiter keys — a concurrently logged-in student session
    # (session['student_id']) in the same browser is left untouched.
    session.pop("recruiter_id", None)
    session.pop("recruiter_email", None)
    session.pop("recruiter_company", None)
    return redirect(url_for("recruiter_login"))


@app.route("/recruiter/dashboard")
@recruiter_login_required
def recruiter_dashboard():
    recruiter = get_recruiter_by_id(session["recruiter_id"])
    if recruiter is None:
        session.pop("recruiter_id", None)
        return redirect(url_for("recruiter_login"))

    stats = get_recruiter_stats(recruiter["id"])
    recent_jobs = get_recent_jobs(recruiter["id"], limit=5)
    recent_applicants = get_recent_applicants(recruiter["id"], limit=5)

    return render_template(
        "recruiter_dashboard.html",
        recruiter=recruiter,
        stats=stats,
        recent_jobs=recent_jobs,
        recent_applicants=recent_applicants,
        initial=recruiter["company_name"][0].upper() if recruiter["company_name"] else "R",
    )


@app.route("/recruiter/post-job")
@recruiter_login_required
def post_job_page():
    return render_template("post_job.html", recruiter=get_recruiter_by_id(session["recruiter_id"]))


@app.route("/api/recruiter/post-job", methods=["POST"])
@recruiter_login_required
def api_post_job():
    data = request.get_json(silent=True) or {}
    recruiter_id = session["recruiter_id"]

    title = (data.get("title") or "").strip()
    job_type = (data.get("job_type") or "").strip()
    location = (data.get("location") or "").strip()
    salary = (data.get("salary") or "").strip()
    experience = (data.get("experience") or "").strip()
    skills = (data.get("skills") or "").strip()
    description = (data.get("description") or "").strip()
    status = (data.get("status") or "Active").strip()

    errors = {}
    if not title:
        errors["title"] = "Job title is required."
    if job_type not in VALID_JOB_TYPES:
        errors["job_type"] = "Select a valid job type."
    if not location:
        errors["location"] = "Location is required."
    if not description:
        errors["description"] = "Job description is required."
    if status not in VALID_JOB_STATUSES:
        errors["status"] = "Select a valid status."

    if errors:
        return jsonify({"success": False, "errors": errors}), 400

    job_id = insert_job(
        recruiter_id=recruiter_id,
        title=title,
        job_type=job_type,
        location=location,
        salary=salary,
        experience=experience,
        skills=skills,
        description=description,
        status=status,
    )

    # Notify all registered students when a NEW ACTIVE job goes live.
    # Wrapped defensively: a notification failure must never surface as
    # a job-posting failure, since the job itself was already created
    # successfully above. Errors are logged server-side, not exposed.
    if status == "Active":
        try:
            recruiter = get_recruiter_by_id(recruiter_id)
            company_name = recruiter["company_name"] if recruiter else "A company"
            create_job_post_notifications(
                job_id=job_id,
                recruiter_id=recruiter_id,
                title="New Job Posted",
                message=f"{company_name} posted a new {title} position.",
            )
        except Exception as exc:
            app.logger.error(f"Failed to create job-post notifications for job {job_id}: {exc}")

    return jsonify({
        "success": True,
        "message": "Job posted successfully!",
        "job_id": job_id,
        "redirect": url_for("manage_jobs_page")
    }), 201


@app.route("/recruiter/manage-jobs")
@recruiter_login_required
def manage_jobs_page():
    jobs = get_jobs_by_recruiter(session["recruiter_id"])
    return render_template(
        "manage_jobs.html",
        recruiter=get_recruiter_by_id(session["recruiter_id"]),
        jobs=jobs,
    )


@app.route("/api/recruiter/jobs/<int:job_id>")
@recruiter_login_required
def api_get_job(job_id):
    job = get_job_by_id(job_id, session["recruiter_id"])
    if job is None:
        return jsonify({"success": False, "message": "Job not found."}), 404
    return jsonify({"success": True, "job": dict(job)}), 200


@app.route("/api/recruiter/jobs/<int:job_id>/update", methods=["POST"])
@recruiter_login_required
def api_update_job(job_id):
    data = request.get_json(silent=True) or {}
    recruiter_id = session["recruiter_id"]

    title = (data.get("title") or "").strip()
    job_type = (data.get("job_type") or "").strip()
    location = (data.get("location") or "").strip()
    salary = (data.get("salary") or "").strip()
    experience = (data.get("experience") or "").strip()
    skills = (data.get("skills") or "").strip()
    description = (data.get("description") or "").strip()
    status = (data.get("status") or "").strip()

    errors = {}
    if not title:
        errors["title"] = "Job title is required."
    if job_type not in VALID_JOB_TYPES:
        errors["job_type"] = "Select a valid job type."
    if not location:
        errors["location"] = "Location is required."
    if not description:
        errors["description"] = "Job description is required."
    if status not in VALID_JOB_STATUSES:
        errors["status"] = "Select a valid status."

    if errors:
        return jsonify({"success": False, "errors": errors}), 400

    updated = update_job(
        job_id, recruiter_id, title, job_type, location, salary,
        experience, skills, description, status
    )

    if not updated:
        return jsonify({"success": False, "message": "Job not found."}), 404

    return jsonify({"success": True, "message": "Job updated successfully."}), 200


@app.route("/api/recruiter/jobs/<int:job_id>/delete", methods=["POST"])
@recruiter_login_required
def api_delete_job(job_id):
    deleted = delete_job(job_id, session["recruiter_id"])
    if not deleted:
        return jsonify({"success": False, "message": "Job not found."}), 404
    return jsonify({"success": True, "message": "Job deleted successfully."}), 200


@app.route("/recruiter/applicants")
@recruiter_login_required
def applicants_page():
    applications = get_applications_for_recruiter(session["recruiter_id"])
    # The application snapshot is legacy data only.  Listing metadata tells us
    # whether a current upload has been registered, without a remote Storage
    # HEAD for every row.  The authorized view/download route still verifies
    # that exact private object before sending any bytes.
    for application in applications:
        application["current_resume_available"] = _uploaded_resume_is_listable({
            "filename": application["current_resume_filename"],
            "file_size": application["current_resume_file_size"],
        })
    return render_template(
        "applicants.html",
        recruiter=get_recruiter_by_id(session["recruiter_id"]),
        applications=applications,
    )


@app.route("/api/recruiter/applications/<int:application_id>/status", methods=["POST"])
@recruiter_login_required
def api_update_application_status(application_id):
    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip()
    rejection_remark = (data.get("rejection_remark") or "").strip()

    if new_status not in VALID_APPLICATION_STATUSES:
        return jsonify({"success": False, "message": "Invalid status."}), 400

    if new_status == "Rejected" and not rejection_remark:
        return jsonify({"success": False, "message": "A reason for rejecting this application is required."}), 400

    try:
        update_result = update_application_status(application_id, session["recruiter_id"], new_status, rejection_remark=rejection_remark)
    except Exception as exc:
        app.logger.exception("Unable to update application %s status: %s", application_id, exc)
        return jsonify({"success": False, "message": "The application status could not be updated. Please try again."}), 500

    if update_result["result"] == "missing_rejection_remark":
        return jsonify({"success": False, "message": "A reason for rejecting this application is required."}), 400

    if update_result["result"] == "not_found":
        return jsonify({"success": False, "message": "Application not found."}), 404
    if update_result["result"] == "invalid_transition":
        return jsonify({
            "success": False,
            "message": f"An application marked as {update_result['current_status']} cannot be moved to {new_status}."
        }), 409
    if update_result["result"] == "unchanged":
        return jsonify({"success": True, "message": f"Application is already {new_status}.", "status": new_status}), 200

    # The status write has already committed. A notification issue must not
    # hide a successful recruiter decision from either portal.
    try:
        create_notification(
            update_result["student_id"], f"application_{new_status.lower()}",
            "Application status updated",
            f"Your application for {update_result['job_title']} is now {new_status}.",
            job_id=update_result["job_id"], recruiter_id=session["recruiter_id"],
        )
    except Exception as exc:
        app.logger.exception("Application %s updated but notification failed: %s", application_id, exc)

    return jsonify({"success": True, "message": f"Application marked as {new_status}.", "status": new_status}), 200


# ==================================================================
# Recruiter Company Profile routes
# ==================================================================

# Valid website schemes accepted by the profile form.
_VALID_WEBSITE_SCHEMES = {"http", "https"}

# Maximum lengths for each editable profile text field.
_PROFILE_FIELD_MAX_LEN = {
    "industry": 120,
    "company_size": 50,
    "company_location": 200,
    "company_website": 500,
    "company_description": 2000,
    "recruiter_name": 120,
    "recruiter_designation": 120,
    "recruiter_contact": 30,
    "company_phone": 30,
}


@app.route("/recruiter/company-profile")
@recruiter_login_required
def recruiter_company_profile():
    """Display the Company Profile page for the authenticated recruiter.

    Security: profile data is sourced exclusively from session['recruiter_id'].
    No user-supplied ID is trusted.
    """
    recruiter_id = session["recruiter_id"]
    recruiter = get_recruiter_by_id(recruiter_id)
    if recruiter is None:
        session.pop("recruiter_id", None)
        return redirect(url_for("recruiter_login"))

    # Look up the original registration request to find the request_id needed
    # for the verification report.  The link is recruiter.email == crr.login_email.
    reg_request = get_company_registration_request_by_recruiter_email(recruiter["email"])
    verification = None
    if reg_request is not None:
        verification = get_company_verification_report(reg_request["id"])

    stats = get_recruiter_stats(recruiter_id)
    initial = recruiter["company_name"][0].upper() if recruiter["company_name"] else "R"

    # Consume a one-time flash from the query string (set by the update route redirect).
    flash_message = None
    flash_type = "success"
    if request.args.get("updated") == "1":
        flash_message = "Company profile updated successfully."
        flash_type = "success"
    elif request.args.get("error") == "1":
        flash_message = "Could not save changes. Please try again."
        flash_type = "error"

    return render_template(
        "recruiter_company_profile.html",
        recruiter=recruiter,
        verification=verification,
        stats=stats,
        initial=initial,
        flash_message=flash_message,
        flash_type=flash_type,
    )


@app.route("/api/recruiter/company-profile/update", methods=["POST"])
@recruiter_login_required
def api_update_recruiter_company_profile():
    """Update allowed profile fields for the authenticated recruiter.

    Security:
    - Only session['recruiter_id'] is used to scope the UPDATE — no
      recruiter ID is read from the request body or URL.
    - Only fields in _PROFILE_FIELD_MAX_LEN are accepted; all others are
      discarded before reaching the DB layer which has its own allowlist.
    - Student and Admin sessions have no recruiter_id, so
      @recruiter_login_required blocks them before this code runs.
    """
    import urllib.parse
    recruiter_id = session["recruiter_id"]
    data = request.get_json(silent=True) or {}

    errors = {}
    cleaned = {}

    for field, max_len in _PROFILE_FIELD_MAX_LEN.items():
        raw = (data.get(field) or "").strip()
        if len(raw) > max_len:
            errors[field] = f"Must be {max_len} characters or fewer."
            continue
        cleaned[field] = raw

    # Website scheme validation
    website = cleaned.get("company_website", "")
    if website:
        try:
            parsed = urllib.parse.urlparse(website)
            if parsed.scheme not in _VALID_WEBSITE_SCHEMES or not parsed.netloc:
                errors["company_website"] = "Enter a valid URL starting with http:// or https://"
        except Exception:
            errors["company_website"] = "Enter a valid website URL."

    # Phone / contact format validation (if supplied)
    for contact_field in ("company_phone", "recruiter_contact"):
        val = cleaned.get(contact_field, "")
        if val and not re.fullmatch(r"[+\d\s\-().]{6,30}", val):
            errors[contact_field] = "Enter a valid phone / contact number."

    if errors:
        return jsonify({"success": False, "errors": errors}), 400

    result = update_recruiter_profile(recruiter_id, cleaned)

    if result["result"] == "no_changes":
        return jsonify({"success": True, "message": "No changes to save."}), 200

    return jsonify({"success": True, "message": "Profile updated successfully."}), 200


# ==================================================================
# Admin Portal routes
# ==================================================================

@app.route("/admin/login")
def admin_login():
    if session.get("admin_id"):
        return redirect(url_for("admin_dashboard"))
    return render_template("admin_login.html")


@app.route("/api/admin/login", methods=["POST"])
def api_admin_login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    remember_me = bool(data.get("remember_me"))

    errors = {}
    if not username:
        errors["username"] = "Username is required."
    if not password:
        errors["password"] = "Password is required."

    if errors:
        return jsonify({"success": False, "errors": errors}), 400

    admin = validate_admin(username, password)

    if admin is None:
        return jsonify({
            "success": False,
            "errors": {"general": "Invalid username or password."}
        }), 401

    # Only touch admin-namespaced session keys — never session.clear(),
    # so any concurrently logged-in student/recruiter session in the
    # same browser is left completely intact.
    session["admin_id"] = admin["id"]
    session["admin_username"] = admin["username"]

    if remember_me:
        session.permanent = True
        app.permanent_session_lifetime = timedelta(days=REMEMBER_ME_DURATION_DAYS)

    return jsonify({
        "success": True,
        "message": "Login successful!",
        "redirect": url_for("admin_dashboard")
    }), 200


@app.route("/admin/logout")
def admin_logout():
    # Pop only admin keys — student/recruiter sessions in the same
    # browser are untouched.
    session.pop("admin_id", None)
    session.pop("admin_username", None)
    return redirect(url_for("admin_login"))


@app.route("/admin/dashboard")
@admin_login_required
def admin_dashboard():
    stats = get_admin_dashboard_stats()
    recent_activity = get_recent_activity(limit=8)
    recent_students = get_recent_students(limit=5)
    recent_applications = [dict(application) for application in get_all_applications()[:5]]
    # Application snapshots are legacy metadata. Resume actions must reflect
    # the student's current uploaded PDF and accessible private object.
    for application in recent_applications:
        application["current_resume_available"] = _uploaded_resume_is_listable({
            "filename": application["current_resume_filename"],
            "file_size": application["current_resume_file_size"],
        })

    return render_template(
        "admin_dashboard.html",
        admin_username=session.get("admin_username", "Admin"),
        stats=stats,
        recent_activity=recent_activity,
        recent_students=recent_students,
        recent_applications=recent_applications,
    )


@app.route("/admin/students")
@admin_login_required
def admin_students():
    students = get_all_students()
    return render_template("manage_students.html", students=students)


@app.route("/admin/student/<int:student_id>")
@admin_login_required
def admin_view_student(student_id):
    student = get_student_by_id(student_id)
    if student is None:
        return render_template("view_student.html", student=None), 404

    stats = get_or_create_student_stats(student_id)
    uploaded_resume = get_uploaded_resume(student_id)
    profile_strength, missing_profile_fields = get_dashboard_profile_completion(
        student, _uploaded_resume_is_usable(uploaded_resume)
    )
    student_skills = [s.strip() for s in (student["skills"] or "").split(",") if s.strip()]
    skill_score, skill_count, detected_skills, skill_score_available, skill_score_msg = compute_skill_score(student_id)

    return render_template(
        "view_student.html",
        student=student,
        skills=student_skills,
        applications_sent=stats["applications_sent"],
        interviews_scheduled=stats["interviews_scheduled"],
        profile_strength=profile_strength,
        missing_profile_fields=missing_profile_fields,
        skill_score=skill_score,
        skill_count=skill_count,
        skill_score_available=skill_score_available,
        skill_score_msg=skill_score_msg,
    )


@app.route("/api/admin/students/<int:student_id>/delete", methods=["POST"])
@admin_login_required
def api_admin_delete_student(student_id):
    deleted = admin_delete_student(student_id)
    if not deleted:
        return jsonify({"success": False, "message": "Student not found."}), 404
    return jsonify({"success": True, "message": "Student deleted successfully."}), 200


@app.route("/admin/recruiters")
@admin_login_required
def admin_recruiters():
    recruiters = get_all_recruiters()
    return render_template("manage_recruiters.html", recruiters=recruiters)


@app.route("/admin/company-registrations")
@admin_login_required
def admin_company_registrations():
    search = (request.args.get("search") or "").strip()
    status = (request.args.get("status") or "All").strip()
    if status not in {"All", "Pending", "Approved", "Rejected"}:
        status = "All"
    return render_template(
        "company_registrations.html",
        registrations=get_company_registration_requests(search, status),
        counts=get_company_registration_counts(), search=search, active_status=status,
    )


@app.route("/admin/company-registrations/<int:request_id>")
@admin_login_required
def admin_company_registration_review(request_id):
    registration = get_company_registration_request(request_id)
    if registration is None:
        return render_template("company_registration_review.html", registration=None, verification=None), 404
    verification = get_company_verification_report(request_id)
    return render_template("company_registration_review.html", registration=registration, verification=verification)


@app.route("/api/admin/company-registrations/<int:request_id>/verification")
@app.route("/api/admin/company/<int:request_id>/verification")
@admin_login_required
def api_admin_get_company_verification(request_id):
    registration = get_company_registration_request(request_id)
    if registration is None:
        return jsonify({"success": False, "message": "Company registration request not found."}), 404
    verification = get_company_verification_report(request_id)
    return jsonify({"success": True, "verification": verification}), 200


@app.route("/api/admin/company-registrations/<int:request_id>/research", methods=["POST"])
@app.route("/api/admin/company/<int:request_id>/research", methods=["POST"])
@admin_login_required
def api_admin_research_company(request_id):
    registration = get_company_registration_request(request_id)
    if registration is None:
        return jsonify({"success": False, "message": "Company registration request not found."}), 404
    try:
        data = request.get_json(silent=True) or {}
        force_refresh = bool(data.get("refresh", True))
        verification = verify_company(dict(registration), force_refresh=force_refresh)
        return jsonify({
            "success": True,
            "message": "Company web research and trust analysis completed.",
            "verification": verification
        }), 200
    except Exception as exc:
        app.logger.exception("Company verification failed for request %s: %s", request_id, exc)
        return jsonify({"success": False, "message": "Company research failed. Please try again."}), 500



@app.route("/api/admin/company-registrations/<int:request_id>/approve", methods=["POST"])
@admin_login_required
def api_admin_approve_company_registration(request_id):
    remarks = ((request.get_json(silent=True) or {}).get("remarks") or "").strip()
    try:
        result = review_company_registration(request_id, session["admin_id"], "Approved", remarks)
    except Exception as exc:
        app.logger.exception("Approval failed for company registration %s: %s", request_id, exc)
        return jsonify({"success": False, "message": "Approval could not be completed."}), 500
    if result["result"] == "not_found":
        return jsonify({"success": False, "message": "Registration request not found."}), 404
    if result["result"] == "already_reviewed":
        return jsonify({"success": False, "message": f"This request is already {result['status']}."}), 409
    if result["result"] == "duplicate":
        return jsonify({"success": False, "message": "A recruiter account already exists for this email."}), 409
    return jsonify({"success": True, "message": "Company approved and recruiter account activated."}), 200


@app.route("/api/admin/company-registrations/<int:request_id>/reject", methods=["POST"])
@admin_login_required
def api_admin_reject_company_registration(request_id):
    remarks = ((request.get_json(silent=True) or {}).get("remarks") or "").strip()
    if not remarks:
        return jsonify({"success": False, "message": "A rejection reason is required."}), 400
    try:
        result = review_company_registration(request_id, session["admin_id"], "Rejected", remarks)
    except Exception as exc:
        app.logger.exception("Rejection failed for company registration %s: %s", request_id, exc)
        return jsonify({"success": False, "message": "Rejection could not be completed."}), 500
    if result["result"] == "not_found":
        return jsonify({"success": False, "message": "Registration request not found."}), 404
    if result["result"] == "already_reviewed":
        return jsonify({"success": False, "message": f"This request is already {result['status']}."}), 409
    return jsonify({"success": True, "message": "Company registration rejected."}), 200


@app.route("/api/admin/company-registrations/<int:request_id>/rejection-reason", methods=["POST"])
@admin_login_required
def api_admin_update_company_rejection_reason(request_id):
    reason = ((request.get_json(silent=True) or {}).get("remarks") or "").strip()
    if not reason:
        return jsonify({"success": False, "message": "A rejection reason is required."}), 400
    try:
        result = update_company_rejection_reason(request_id, reason)
    except Exception as exc:
        app.logger.exception("Could not update rejection reason for company registration %s: %s", request_id, exc)
        return jsonify({"success": False, "message": "The rejection reason could not be updated."}), 500
    if result["result"] == "not_found":
        return jsonify({"success": False, "message": "Registration request not found."}), 404
    if result["result"] == "not_rejected":
        return jsonify({"success": False, "message": "Only rejected registrations have a rejection reason."}), 409
    return jsonify({"success": True, "message": "Rejection reason saved."}), 200


@app.route("/admin/recruiter/<int:recruiter_id>")
@admin_login_required
def admin_view_recruiter(recruiter_id):
    recruiter = get_recruiter_by_id(recruiter_id)
    if recruiter is None:
        return render_template("view_recruiter.html", recruiter=None), 404

    stats = get_recruiter_admin_stats(recruiter_id)

    return render_template(
        "view_recruiter.html",
        recruiter=recruiter,
        jobs_posted=stats["jobs_posted"],
        active_jobs=stats["active_jobs"],
    )


@app.route("/api/admin/recruiters/<int:recruiter_id>/delete", methods=["POST"])
@admin_login_required
def api_admin_delete_recruiter(recruiter_id):
    result = deactivate_recruiter(recruiter_id)
    if result == "not_found":
        return jsonify({"success": False, "message": "Recruiter not found."}), 404
    if result == "already_inactive":
        return jsonify({"success": True, "message": "Recruiter is already inactive."}), 200
    return jsonify({"success": True, "message": "Recruiter deactivated. Jobs and application history were preserved."}), 200


@app.route("/api/admin/recruiters/<int:recruiter_id>/reactivate", methods=["POST"])
@admin_login_required
def api_admin_reactivate_recruiter(recruiter_id):
    result = reactivate_recruiter(recruiter_id)
    if result == "not_found":
        return jsonify({"success": False, "message": "Recruiter not found."}), 404
    if result == "already_active":
        return jsonify({"success": True, "message": "Recruiter is already active."}), 200
    return jsonify({"success": True, "message": "Recruiter reactivated."}), 200


@app.route("/admin/jobs")
@admin_login_required
def admin_jobs():
    jobs = get_all_jobs()
    # Named admin_manage_jobs.html (not manage_jobs.html) because the
    # Recruiter Portal already owns templates/manage_jobs.html for its
    # own Manage Jobs page — reusing that filename would silently
    # overwrite it, which the brief explicitly forbids.
    return render_template("admin_manage_jobs.html", jobs=jobs)


@app.route("/admin/jobs/<int:job_id>")
@admin_login_required
def admin_view_job(job_id):
    job = next((dict(item) for item in get_all_jobs() if item["id"] == job_id), None)
    if job is None:
        return render_template("view_admin_job.html", job=None), 404
    return render_template("view_admin_job.html", job=job)


@app.route("/api/admin/jobs/<int:job_id>/delete", methods=["POST"])
@admin_login_required
def api_admin_delete_job(job_id):
    deleted = admin_delete_job(job_id)
    if not deleted:
        return jsonify({"success": False, "message": "Job not found."}), 404
    return jsonify({"success": True, "message": "Job deleted successfully."}), 200


@app.route("/admin/system")
@admin_login_required
def admin_system():
    stats = get_admin_dashboard_stats()
    recent_students = get_recent_students(limit=5)
    recent_recruiters = get_recent_recruiters(limit=5)
    recent_jobs = get_recent_jobs_all(limit=5)

    return render_template(
        "system_overview.html",
        stats=stats,
        recent_students=recent_students,
        recent_recruiters=recent_recruiters,
        recent_jobs=recent_jobs,
    )


# ==================================================================
# Student Notification System routes
# ==================================================================

def _serialize_notification(n):
    """Converts a notifications row (already LEFT JOINed with job/recruiter) into a JSON-safe dict."""
    return {
        "id": n["id"],
        "type": n["type"],
        "title": n["title"],
        "message": n["message"],
        "job_id": n["job_id"],
        "job_title": n["job_title"],
        "job_type": n["job_type"],
        "job_location": n["job_location"],
        "company_name": n["company_name"],
        "is_read": bool(n["is_read"]),
        "created_at": n["created_at"],
    }


@app.route("/notifications")
@login_required
def notifications_page():
    return render_template("notifications.html")


@app.route("/api/notifications")
@login_required
def api_get_notifications():
    # Always scoped to the logged-in student via session — a student_id
    # is never accepted from the request itself.
    unread_only = request.args.get("filter") == "unread"
    notifications = get_student_notifications(session["student_id"], unread_only=unread_only)
    return jsonify({
        "success": True,
        "notifications": [_serialize_notification(n) for n in notifications],
    }), 200


@app.route("/api/notifications/unread-count")
@login_required
def api_notifications_unread_count():
    count = get_unread_notification_count(session["student_id"])
    return jsonify({"success": True, "count": count}), 200


@app.route("/api/notifications/<int:notification_id>/read", methods=["POST"])
@login_required
def api_mark_notification_read(notification_id):
    # mark_notification_as_read() requires BOTH the notification id AND
    # session['student_id'] to match in the same WHERE clause, so this
    # can never mark (or even detect the existence of) another
    # student's notification.
    updated = mark_notification_as_read(notification_id, session["student_id"])
    if not updated:
        return jsonify({"success": False, "message": "Notification not found."}), 404
    return jsonify({"success": True}), 200


@app.route("/api/notifications/mark-all-read", methods=["POST"])
@login_required
def api_mark_all_notifications_read():
    updated = mark_all_notifications_as_read(session["student_id"])
    return jsonify({"success": True, "marked": updated}), 200


# ==================================================================
# Student Jobs Module
# ==================================================================

@app.route("/jobs")
@login_required
def jobs_page():
    filter_options = get_job_filter_options()
    return render_template(
        "jobs.html",
        job_types=sorted(VALID_JOB_TYPES),
        locations=filter_options["locations"],
        experiences=filter_options["experiences"],
    )


@app.route("/api/jobs")
@login_required
def api_jobs():
    search = (request.args.get("search") or "").strip()
    job_type = request.args.get("job_type") or "All"
    location = request.args.get("location") or "All"
    experience = request.args.get("experience") or "All"
    date_posted = request.args.get("date_posted") or "any"
    sort = request.args.get("sort") or "newest"
    page_requested = request.args.get("page") is not None
    try:
        page = max(1, int(request.args.get("page", "1")))
        page_size = min(50, max(1, int(request.args.get("page_size", "20"))))
    except ValueError:
        return jsonify({"success": False, "message": "Invalid pagination parameters."}), 400
    # Preserve the legacy unpaginated response for API callers that do not ask
    # for pages; the browser Jobs UI opts into SQL LIMIT/OFFSET pagination.
    limit = page_size + 1 if page_requested else None
    offset = (page - 1) * page_size if page_requested else 0
    jobs = get_jobs_for_students(search, job_type, location, experience, date_posted, sort, limit, offset)
    has_more = bool(page_requested and len(jobs) > page_size)
    if has_more:
        jobs = jobs[:page_size]
    saved_ids = get_saved_job_ids(session["student_id"])
    applied_ids = get_applied_job_ids(session["student_id"])
    response = {
        "success": True,
        "jobs": [
            {
                **dict(job),
                "is_saved": job["id"] in saved_ids,
                "is_applied": job["id"] in applied_ids,
            }
            for job in jobs
        ],
    }
    if page_requested:
        response["pagination"] = {"page": page, "page_size": page_size, "has_more": has_more}
    return jsonify(response), 200


@app.route("/jobs/<int:job_id>")
@login_required
def job_detail(job_id):
    job = get_job_details(job_id)
    if job is not None and job["status"] != "Active":
        job = None

    return render_template(
        "job_detail.html",
        job=job,
        is_saved=is_job_saved(session["student_id"], job_id) if job else False,
        is_applied=has_student_applied(session["student_id"], job_id) if job else False,
        has_resume=student_has_any_resume(session["student_id"])["has_resume"],
    )


@app.route("/job-match")
@login_required
def job_match_page():
    """Renders the Job Match ranking module page."""
    student = get_student_by_id(session["student_id"])
    if student is None:
        session.clear()
        return redirect(url_for("login"))
    uploaded_resume = get_uploaded_resume(session["student_id"])
    return render_template(
        "job_match.html",
        student=student,
        full_name=f"{student['first_name']} {student['last_name']}",
        initial=student["first_name"][0].upper() if student.get("first_name") else "S",
        uploaded_resume=uploaded_resume,
    )


@app.route("/skill-gap")
@login_required
def skill_gap_page():
    """Renders the Skill Gap Analysis page."""
    student = get_student_by_id(session["student_id"])
    if student is None:
        session.clear()
        return redirect(url_for("login"))
    uploaded_resume = get_uploaded_resume(session["student_id"])
    return render_template(
        "skill_gap.html",
        student=student,
        full_name=f"{student['first_name']} {student['last_name']}",
        initial=student["first_name"][0].upper() if student.get("first_name") else "S",
        uploaded_resume=uploaded_resume,
    )


@app.route("/api/skill-gap")
@login_required
def api_skill_gap():
    """Calculates Skill Gap analysis for the logged-in student against active jobs."""
    student_id = session["student_id"]
    student = get_student_by_id(student_id)
    if not student:
        return jsonify({"error": "Student not found"}), 404

    resume_analysis = get_resume_analysis_for_student(student_id)
    active_jobs = get_jobs_for_students(search="", job_type="All", location="All", experience="All", date_posted="any", sort="newest")

    target_role = (student.get("target_role") or "").strip() or None
    analysis_res = calculate_skill_gap(resume_analysis, active_jobs, target_role=target_role)

    return jsonify(analysis_res), 200


@app.route("/courses")
@login_required
def courses_page():
    """Renders the Courses recommendation page."""
    student = get_student_by_id(session["student_id"])
    if student is None:
        session.clear()
        return redirect(url_for("login"))
    uploaded_resume = get_uploaded_resume(session["student_id"])
    return render_template(
        "courses.html",
        student=student,
        full_name=f"{student['first_name']} {student['last_name']}",
        initial=student["first_name"][0].upper() if student.get("first_name") else "S",
        uploaded_resume=uploaded_resume,
        active_page="courses",
    )


@app.route("/api/courses")
@login_required
def api_courses():
    """Returns course recommendations based on student's Skill Gap analysis."""
    student_id = session["student_id"]
    student = get_student_by_id(student_id)
    if not student:
        return jsonify({"error": "Student not found"}), 404

    resume_analysis = get_resume_analysis_for_student(student_id)
    active_jobs = get_jobs_for_students(search="", job_type="All", location="All", experience="All", date_posted="any", sort="newest")
    target_role = (student.get("target_role") or "").strip() or None

    skill_gap_analysis = calculate_skill_gap(resume_analysis, active_jobs, target_role=target_role)
    recommendations = recommend_courses_for_student(skill_gap_analysis, catalog=get_all_courses())

    return jsonify(recommendations), 200


@app.route("/api/job-match")
@login_required
def api_get_job_matches():
    """Calculates hybrid Job Match scores across all active jobs using current active resume."""
    metrics = {} if PERFORMANCE_DIAGNOSTICS else None
    request_started = getattr(request, "_performance_started_at", None)
    route_started = time.perf_counter()
    if metrics is not None:
        metrics["request_setup_seconds"] = route_started - request_started if request_started else 0.0
        # This endpoint needs only the authenticated session ID, so it does
        # not issue a redundant student row lookup.
        metrics["student_lookup_seconds"] = 0.0
    student_id = session["student_id"]
    uploaded_resume = _job_match_stage(
        metrics, "resume_metadata_seconds", lambda: get_uploaded_resume(student_id)
    )
    # Reuse the metadata already loaded for the response.  The canonical
    # engine still fetches the current analysis and performs all scoring.
    has_resume, matches = get_canonical_job_matches_for_student(
        student_id, uploaded_resume=uploaded_resume, performance=metrics
    )

    if not has_resume:
        response = _job_match_stage(metrics, "response_serialization_seconds", lambda: jsonify({
            "success": True,
            "has_resume": False,
            "message": "Upload your resume to see your personalized job matches.",
            "matches": [],
        }))
        if metrics is not None:
            metrics["total_seconds"] = time.perf_counter() - request_started if request_started else time.perf_counter() - route_started
            request._job_match_performance = metrics
        return response, 200

    response = _job_match_stage(metrics, "response_serialization_seconds", lambda: jsonify({
        "success": True,
        "has_resume": True,
        "resume_info": {
            "original_filename": (uploaded_resume or {}).get("original_filename", "Uploaded Resume.pdf"),
            "uploaded_at": (uploaded_resume or {}).get("uploaded_at"),
        },
        "matches": matches,
    }))
    if metrics is not None:
        metrics["total_seconds"] = time.perf_counter() - request_started if request_started else time.perf_counter() - route_started
        request._job_match_performance = metrics
    return response, 200


@app.route("/api/jobs/<int:job_id>/match")
@login_required
def api_job_match(job_id):
    student_id = session.get("student_id")
    if not student_id:
        return jsonify({"success": False, "message": "Unauthorized"}), 401
    job = get_job_details(job_id)
    if job is None or job.get("status") != "Active":
        return jsonify({"success": False, "message": "Job not found."}), 404

    resume_analysis = get_resume_analysis_for_student(student_id)
    if not resume_analysis or resume_analysis.get("status") != "completed":
        return jsonify({
            "success": True,
            "has_analysis": False,
            "message": "Upload a resume to analyze your match for this job.",
        }), 200

    match_data = calculate_hybrid_job_match(resume_analysis, job)
    return jsonify({
        "success": True,
        "has_analysis": True,
        "match": match_data,
    }), 200


@app.route("/saved-jobs")
@login_required
def saved_jobs_page():
    saved_jobs = get_saved_jobs_for_student(session["student_id"])
    return render_template("saved_jobs.html", saved_jobs=saved_jobs)


@app.route("/api/jobs/saved-ids")
@login_required
def api_saved_job_ids():
    """Returns the set of job IDs saved by the current student (for UI state restoration)."""
    ids = get_saved_job_ids(session["student_id"])
    return jsonify({"success": True, "saved_ids": list(ids)}), 200


@app.route("/api/jobs/<int:job_id>/save", methods=["POST"])
@login_required
def api_save_job(job_id):
    """
    Saves a job for the logged-in student. student_id is ALWAYS taken
    from session — never from the request body — to prevent spoofing.
    Returns {saved: true} on success (whether newly saved or already saved).
    """
    # Verify the job actually exists before saving
    job = get_job_details(job_id)
    if job is None:
        return jsonify({"success": False, "message": "Job not found."}), 404

    save_job(session["student_id"], job_id)  # INSERT OR IGNORE — safe duplicate
    return jsonify({"success": True, "saved": True}), 200


@app.route("/api/jobs/<int:job_id>/unsave", methods=["POST"])
@login_required
def api_unsave_job(job_id):
    """
    Removes a saved job for the logged-in student. Scoped to session
    student_id — a student can never remove another student's saved job.
    """
    unsave_job(session["student_id"], job_id)
    return jsonify({"success": True, "saved": False}), 200


# ==================================================================
# Resume Builder Module
# ==================================================================

EMPTY_RESUME = {
    "personal": {
        "name": "",
        "email": "",
        "phone": "",
        "location": "",
        "linkedin": "",
        "github": "",
        "portfolio": "",
    },
    "summary": "",
    "education": [],
    "experience": [],
    "projects": [],
    "skills": [],
    "certifications": [],
    "achievements": [],
}

def _build_resume_data_for_student(student_id):
    """
    Loads the student's saved resume, falling back to an empty structure on
    first visit. It pre-fills only actual student profile details and never
    overwrites existing saved data.
    Returns (resume_dict, template_name).
    """
    row = get_resume_data(student_id)
    if row:
        try:
            data = json.loads(row["resume_json"])
        except (ValueError, TypeError):
            data = copy.deepcopy(EMPTY_RESUME)
        template = row["template"] or "classic"
        return data, template

    # First visit — pre-fill only actual profile fields when available.
    student = get_student_by_id(student_id)
    if student:
        student = dict(student)
    data = copy.deepcopy(EMPTY_RESUME)

    if student:
        data["personal"]["name"] = f"{student['first_name']} {student['last_name']}"
        data["personal"]["email"] = student["email"] or ""
        if student.get("phone"):
            data["personal"]["phone"] = student["phone"]
        if student.get("location"):
            data["personal"]["location"] = student["location"]
        if student.get("skills"):
            student_skills = [s.strip() for s in student["skills"].split(",") if s.strip()]
            if student_skills:
                data["skills"] = student_skills

    return data, "classic"


@app.route("/resume-builder")
@login_required
def resume_builder_page():
    """Renders the Resume Builder page with saved or empty resume data."""
    student = get_student_by_id(session["student_id"])
    if student is None:
        session.clear()
        return redirect(url_for("login"))
    resume_data, template = _build_resume_data_for_student(session["student_id"])
    return render_template(
        "resume_builder.html",
        student=student,
        full_name=f"{student['first_name']} {student['last_name']}",
        initial=student["first_name"][0].upper() if student["first_name"] else "S",
        resume_data_json=json.dumps(resume_data),
        selected_template=template,
    )


def _normalize_analysis_for_ai(db_analysis: dict) -> dict:
    """Map the DB analysis row to the shape expected by analyze_resume_ai.

    get_resume_analysis_for_student() stores the structured JSON under
    'extracted_data' (the DB column name).  analyze_resume_ai() reads
    analysis_data.get('structured', {}).  Without this mapping the
    'structured' key is always missing, so all sub-scores default to
    empty-dict values, producing inflated/wrong metrics.

    This function is the single bridge between the DB representation and
    the AI scoring engine.  Both resume_page() and api_get_resume_ai_analysis()
    call this before passing to analyze_resume_ai() so that ATS Compatibility
    and all other metrics are identical for the same active resume.
    """
    if not db_analysis:
        return {}
    normalized = dict(db_analysis)
    if "structured" not in normalized and "extracted_data" in normalized:
        normalized["structured"] = normalized["extracted_data"]
    return normalized


@app.route("/resume")
@login_required
def resume_page():
    """Student-facing home for an already-existing uploaded PDF resume."""
    student = get_student_by_id(session["student_id"])
    if student is None:
        session.clear()
        return redirect(url_for("login"))
    uploaded_resume = get_uploaded_resume(session["student_id"])
    resume_analysis = get_resume_analysis_for_student(session["student_id"])
    ai_analysis = None
    if resume_analysis and resume_analysis.get("status") == "completed":
        ai_analysis = analyze_resume_ai(_normalize_analysis_for_ai(resume_analysis))

    return render_template(
        "resume.html",
        student=student,
        uploaded_resume=uploaded_resume,
        resume_analysis=resume_analysis,
        ai_analysis=ai_analysis,
        has_builder_resume=get_resume_data(session["student_id"]) is not None,
    )


@app.route("/api/resume")
@login_required
def api_get_resume():
    """Returns the student's saved resume JSON and template."""
    data, template = _build_resume_data_for_student(session["student_id"])
    return jsonify({"success": True, "resume": data, "template": template}), 200


@app.route("/api/resume/save", methods=["POST"])
@login_required
def api_save_resume():
    """Persists resume data (JSON blob + template choice) for the logged-in student."""
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return jsonify({"success": False, "message": "Resume data must be a JSON object."}), 400
    resume = payload.get("resume", {})
    if resume is None:
        resume = {}
    if not isinstance(resume, dict):
        return jsonify({"success": False, "message": "Resume data must be a JSON object."}), 400
    template_value = payload.get("template") or "classic"
    template = template_value.strip().lower() if isinstance(template_value, str) else "classic"

    VALID_TEMPLATES = {"classic", "modern", "minimal", "creative"}
    if template not in VALID_TEMPLATES:
        template = "classic"

    try:
        resume_json_str = json.dumps(resume)
    except (TypeError, ValueError) as exc:
        return jsonify({"success": False, "message": f"Invalid resume data: {exc}"}), 400

    save_resume_data(session["student_id"], resume_json_str, template)
    return jsonify({"success": True, "message": "Resume saved."}), 200


def _resume_object_key(student_id):
    """Generate an opaque private storage key for one student's current PDF."""
    return f"students/{student_id}/{uuid.uuid4().hex}.pdf"


def _uploaded_resume_is_usable(resume):
    """A metadata row is insufficient: its private PDF must be readable too."""
    if resume is None or not resume["filename"] or not resume["file_size"]:
        return False
    return private_resume_exists(
        resume["filename"],
        local_dir=RESUME_UPLOAD_DIR,
        shared_required=SHARED_RESUME_STORAGE_REQUIRED,
    )


def _uploaded_resume_is_listable(resume):
    """Return whether current-upload metadata can safely offer a resume action.

    This intentionally performs no Storage request.  List pages only need to
    know that a current private object was registered; authorization and the
    definitive private-object existence check happen in the view/download
    endpoint immediately before the object is read.
    """
    return bool(resume and resume.get("filename") and resume.get("file_size"))


def _send_private_resume(object_key, download=False, display_name="resume.pdf"):
    try:
        pdf = read_private_resume(
            object_key,
            local_dir=RESUME_UPLOAD_DIR,
            shared_required=SHARED_RESUME_STORAGE_REQUIRED,
        )
    except ResumeNotFoundError:
        abort(404)
    except ResumeStorageError:
        abort(503)
    return send_file(
        BytesIO(pdf),
        mimetype="application/pdf",
        as_attachment=download,
        download_name=secure_filename(display_name) or "resume.pdf",
        conditional=True,
    )


def _analyze_uploaded_resume(student_id, uploaded_resume=None, pdf_bytes=None):
    """Run the local parser and persist only its structured output for its owner."""
    uploaded_resume = uploaded_resume or get_uploaded_resume(student_id)
    if uploaded_resume is None:
        return None
    if pdf_bytes is None:
        pdf_bytes = read_private_resume(
            uploaded_resume["filename"],
            local_dir=RESUME_UPLOAD_DIR,
            shared_required=SHARED_RESUME_STORAGE_REQUIRED,
        )
    analysis = analyze_pdf_bytes(pdf_bytes)
    save_resume_analysis(
        uploaded_resume["id"],
        analysis,
        hashlib.sha256(pdf_bytes).hexdigest(),
        uploaded_resume["filename"],
    )
    return get_resume_analysis_for_student(student_id)


@app.route("/api/resume/upload", methods=["POST"])
@login_required
def api_upload_resume():
    """Store one student's current uploaded PDF in private application storage."""
    uploaded = request.files.get("resume")
    if uploaded is None or not uploaded.filename:
        return jsonify({"success": False, "message": "Choose a PDF resume to upload."}), 400

    original_name = secure_filename(uploaded.filename)
    if not original_name.lower().endswith(".pdf"):
        return jsonify({"success": False, "message": "Only PDF resumes are accepted."}), 400

    content = uploaded.read()
    if not content.startswith(b"%PDF-"):
        return jsonify({"success": False, "message": "The uploaded file is not a valid PDF."}), 400
    if len(content) == 0 or len(content) > MAX_RESUME_SIZE:
        return jsonify({"success": False, "message": "Resume must be a PDF smaller than 5 MB."}), 400

    student_id = session["student_id"]
    old_resume = get_uploaded_resume(student_id)
    stored_name = _resume_object_key(student_id)

    try:
        upload_private_resume(
            stored_name,
            content,
            local_dir=RESUME_UPLOAD_DIR,
            shared_required=SHARED_RESUME_STORAGE_REQUIRED,
        )
        save_uploaded_resume(student_id, stored_name, original_name, len(content))
    except ResumeStorageError:
        app.logger.exception("Resume upload failed for student %s", student_id)
        return jsonify({"success": False, "message": "Resume storage is unavailable. Please try again later."}), 503

    try:
        _analyze_uploaded_resume(student_id, pdf_bytes=content)
    except Exception:
        app.logger.exception("Resume analysis failed for student %s", student_id)
        return jsonify({
            "success": True,
            "analysis_available": False,
            "message": "Resume uploaded, but analysis is temporarily unavailable.",
        }), 201

    if old_resume and old_resume.get("filename") and old_resume["filename"] != stored_name:
        old_filename = old_resume["filename"]
        if not is_uploaded_resume_referenced(old_filename):
            try:
                delete_private_resume(
                    old_filename,
                    local_dir=RESUME_UPLOAD_DIR,
                    shared_required=SHARED_RESUME_STORAGE_REQUIRED,
                )
            except Exception:
                pass

    return jsonify({"success": True, "message": "Resume uploaded successfully."}), 201


@app.route("/api/resume/analysis")
@login_required
def api_get_resume_analysis():
    """Return only the logged-in student's current uploaded-resume analysis."""
    analysis = get_resume_analysis_for_student(session["student_id"])
    if analysis is None:
        return jsonify({"success": False, "message": "No resume analysis is available."}), 404
    return jsonify({"success": True, "analysis": analysis}), 200


@app.route("/api/resume/analysis", methods=["POST"])
@login_required
def api_reanalyze_resume():
    """Re-run local parsing for the logged-in student's own private PDF."""
    uploaded = get_uploaded_resume(session["student_id"])
    if uploaded is None:
        return jsonify({"success": False, "message": "Upload a resume before requesting analysis."}), 404
    try:
        analysis = _analyze_uploaded_resume(session["student_id"], uploaded_resume=uploaded)
    except ResumeNotFoundError:
        return jsonify({"success": False, "message": "The uploaded resume file is unavailable."}), 404
    except ResumeStorageError:
        return jsonify({"success": False, "message": "Resume storage is unavailable. Please try again later."}), 503
    except Exception:
        app.logger.exception("Resume re-analysis failed for student %s", session["student_id"])
        return jsonify({"success": False, "message": "Resume analysis is temporarily unavailable."}), 503
    return jsonify({"success": True, "analysis": analysis}), 200


@app.route("/resume-ai")
@login_required
def resume_ai_page():
    """Renders the Resume AI diagnostic page."""
    student = get_student_by_id(session["student_id"])
    if student is None:
        session.clear()
        return redirect(url_for("login"))
    return render_template(
        "resume_ai.html",
        student=student,
        full_name=f"{student['first_name']} {student['last_name']}",
        initial=student["first_name"][0].upper() if student["first_name"] else "S",
    )


@app.route("/api/resume-ai/analysis")
@login_required
def api_get_resume_ai_analysis():
    """Returns diagnostic Resume AI scores and non-fabricated suggestions."""
    student_id = session["student_id"]
    analysis = get_resume_analysis_for_student(student_id)
    if analysis is None or analysis.get("status") != "completed":
        uploaded = get_uploaded_resume(student_id)
        msg = "Upload a PDF resume on the Resume page to enable Resume AI analysis."
        if uploaded and analysis and analysis.get("status") in ("empty", "scanned", "error"):
            msg = "Your uploaded PDF could not be parsed (no extractable text). Please re-upload a text-based PDF."
        return jsonify({
            "success": False,
            "has_resume": False,
            "message": msg,
        }), 404

    job_id_param = request.args.get("job_id")
    job_match = None
    job_data = None
    if job_id_param and job_id_param.isdigit():
        job_data = get_job_details(int(job_id_param))
        if job_data:
            job_match = compare_resume_to_job(analysis, job_data)

    ai_analysis = analyze_resume_ai(_normalize_analysis_for_ai(analysis), job_data=job_data, job_match=job_match)
    return jsonify({
        "success": True,
        "has_resume": True,
        "analysis": ai_analysis,
    }), 200


@app.route("/resume/uploaded")
@login_required
def view_uploaded_resume():
    resume = get_uploaded_resume(session["student_id"])
    if not _uploaded_resume_is_usable(resume):
        abort(404)
    return _send_private_resume(resume["filename"], display_name=resume["original_filename"])


@app.route("/resume/uploaded/download")
@login_required
def download_uploaded_resume():
    resume = get_uploaded_resume(session["student_id"])
    if not _uploaded_resume_is_usable(resume):
        abort(404)
    return _send_private_resume(resume["filename"], download=True, display_name=resume["original_filename"])


@app.route("/api/resume/uploaded/delete", methods=["POST"])
@login_required
def api_delete_uploaded_resume():
    """Remove the student's current uploaded PDF and its metadata."""
    uploaded = get_uploaded_resume(session["student_id"])
    if uploaded is None:
        return jsonify({"success": False, "message": "No uploaded resume found."}), 404

    try:
        delete_private_resume(
            uploaded["filename"],
            local_dir=RESUME_UPLOAD_DIR,
            shared_required=SHARED_RESUME_STORAGE_REQUIRED,
        )
    except ResumeNotFoundError:
        # Missing storage is equivalent to a successful delete: no object is
        # stranded, so it is safe to clean up its metadata.
        pass
    except ResumeStorageError as exc:
        app.logger.warning("Private resume deletion failed for student %s: %s", session["student_id"], exc)
        return jsonify({"success": False, "message": "Resume storage is unavailable; your resume was not deleted."}), 503

    deleted = delete_uploaded_resume(session["student_id"])
    if not deleted:
        return jsonify({"success": False, "message": "Resume metadata could not be deleted. Please contact support."}), 503

    return jsonify({"success": True, "message": "Uploaded resume deleted."}), 200


def _generate_pdf_bytes(resume, template):
    """
    Generates a real, text-based PDF using PyMuPDF (fitz).
    The PDF contains selectable, searchable text — NOT a screenshot.
    Template determines layout/typography choices.
    """
    import fitz  # PyMuPDF

    p = resume.get("personal", {})
    name = p.get("name", "Resume")
    email = p.get("email", "")
    phone = p.get("phone", "")
    location = p.get("location", "")
    linkedin = p.get("linkedin", "")
    github = p.get("github", "")
    portfolio = p.get("portfolio", "")
    summary = resume.get("summary", "")
    education = resume.get("education", [])
    experience = resume.get("experience", [])
    projects = resume.get("projects", [])
    skills = resume.get("skills", [])
    certifications = resume.get("certifications", [])
    achievements = resume.get("achievements", [])

    # ---- Template-specific design choices ----
    if template == "modern":
        header_bg = (0.06, 0.09, 0.17)   # dark navy
        accent = (0.07, 0.72, 0.51)       # teal/green
        section_font_size = 11
        body_font_size = 9.5
        name_font_size = 22
        margins = (50, 50, 50, 50)  # L, T, R, B
    elif template == "minimal":
        header_bg = None
        accent = (0.3, 0.3, 0.3)          # dark gray
        section_font_size = 10
        body_font_size = 9
        name_font_size = 18
        margins = (60, 55, 60, 55)
    elif template == "creative":
        header_bg = (0.22, 0.10, 0.35)   # deep violet
        accent = (0.94, 0.38, 0.55)      # coral pink
        section_font_size = 11
        body_font_size = 9.5
        name_font_size = 23
        margins = (50, 50, 50, 50)
    else:  # classic
        header_bg = None
        accent = (0.04, 0.46, 0.44)       # teal
        section_font_size = 11
        body_font_size = 9.5
        name_font_size = 20
        margins = (55, 50, 55, 50)

    doc = fitz.open()
    page_width = 595   # A4 width in points
    page_height = 842  # A4 height in points
    ml, mt, mr, mb = margins
    content_width = page_width - ml - mr

    def new_page():
        pg = doc.new_page(width=page_width, height=page_height)
        return pg, mt

    def add_text(pg, x, y, text, font_size=10, bold=False, color=(0, 0, 0), max_w=None):
        """Insert text at (x,y), returns new y position. Word-wraps if max_w given."""
        if not text:
            return y
        fontname = "helv" if not bold else "hebo"
        if max_w:
            # Manual word wrap
            words = str(text).split()
            line = ""
            lines = []
            for w in words:
                test = (line + " " + w).strip() if line else w
                tw = fitz.get_text_length(test, fontname=fontname, fontsize=font_size)
                if tw <= max_w:
                    line = test
                else:
                    if line:
                        lines.append(line)
                    line = w
            if line:
                lines.append(line)
            for ln in lines:
                pg.insert_text((x, y), ln, fontname=fontname, fontsize=font_size, color=color)
                y += font_size * 1.45
            return y
        pg.insert_text((x, y), str(text), fontname=fontname, fontsize=font_size, color=color)
        return y + font_size * 1.45

    def draw_h_line(pg, y, x0=None, x1=None, color=None, width=0.5):
        x0 = x0 if x0 is not None else ml
        x1 = x1 if x1 is not None else (page_width - mr)
        c = color if color is not None else accent
        pg.draw_line((x0, y), (x1, y), color=c, width=width)
        return y + 6

    def section_header(pg, y, title):
        """Draws a section heading. Returns updated y."""
        y += 6
        if template in {"modern", "creative"}:
            pg.draw_rect(fitz.Rect(ml, y - 1, ml + content_width, y + section_font_size + 4),
                         color=None, fill=(*accent, 0.12))
        y = add_text(pg, ml, y + 2, title.upper(), font_size=section_font_size, bold=True, color=accent)
        y = draw_h_line(pg, y - 2)
        return y + 2

    def check_page_space(pg, y, needed=60):
        """Returns a new page + reset y if not enough space remains."""
        if y + needed > page_height - mb:
            pg, y = new_page()
        return pg, y

    # ===== PAGE 1 =====
    pg, y = new_page()

    if template in {"modern", "creative"} and header_bg:
        # Colored header block
        header_h = mt + name_font_size * 1.6 + 60
        pg.draw_rect(fitz.Rect(0, 0, page_width, header_h), color=None, fill=header_bg)
        y = add_text(pg, ml, mt + 8, name, font_size=name_font_size, bold=True, color=(1, 1, 1))
        contact_parts = [x for x in [email, phone, location] if x]
        y = add_text(pg, ml, y, "  |  ".join(contact_parts), font_size=8.5, color=(0.8, 0.9, 0.85))
        if linkedin or github or portfolio:
            links = [x for x in [linkedin, github, portfolio] if x]
            y = add_text(pg, ml, y, "  |  ".join(links), font_size=8, color=(0.7, 0.85, 0.8))
        y = header_h + 10
    elif template == "minimal":
        y = add_text(pg, ml, y, name, font_size=name_font_size, bold=True, color=(0.1, 0.1, 0.1))
        y = draw_h_line(pg, y, color=(0.5, 0.5, 0.5), width=0.8)
        contact_parts = [x for x in [email, phone, location, linkedin, github] if x]
        y = add_text(pg, ml, y, "  ·  ".join(contact_parts), font_size=8.5, color=(0.4, 0.4, 0.4))
        y += 8
    else:  # classic
        y = add_text(pg, ml, y, name, font_size=name_font_size, bold=True, color=(0.04, 0.18, 0.38))
        y = draw_h_line(pg, y - 2, color=accent, width=1.0)
        contact_parts = [x for x in [email, phone, location] if x]
        y = add_text(pg, ml, y, "  |  ".join(contact_parts), font_size=8.5, color=(0.35, 0.35, 0.35))
        if linkedin or github or portfolio:
            links = [x for x in [linkedin, github, portfolio] if x]
            y = add_text(pg, ml, y, "  |  ".join(links), font_size=8.5, color=(0.35, 0.35, 0.35))
        y += 6

    # Summary
    if summary:
        y = section_header(pg, y, "Professional Summary")
        y = add_text(pg, ml, y, summary, font_size=body_font_size, color=(0.15, 0.15, 0.15), max_w=content_width)
        y += 4

    # Experience
    if experience:
        pg, y = check_page_space(pg, y, 80)
        y = section_header(pg, y, "Work Experience")
        for exp in experience:
            pg, y = check_page_space(pg, y, 60)
            title_co = f"{exp.get('title', '')}  —  {exp.get('company', '')}"
            y = add_text(pg, ml, y, title_co, font_size=body_font_size + 0.5, bold=True)
            period = f"{exp.get('start', '')} – {exp.get('end', '')}"
            loc = exp.get('location', '')
            meta = f"{period}" + (f"   |   {loc}" if loc else "")
            y = add_text(pg, ml, y, meta, font_size=8, color=(0.45, 0.45, 0.45))
            desc = exp.get('description', '')
            if desc:
                for line in desc.split('\n'):
                    pg, y = check_page_space(pg, y, 20)
                    y = add_text(pg, ml + 8, y, line.strip(), font_size=body_font_size - 0.5,
                                 color=(0.2, 0.2, 0.2), max_w=content_width - 8)
            y += 6

    # Education
    if education:
        pg, y = check_page_space(pg, y, 60)
        y = section_header(pg, y, "Education")
        for edu in education:
            pg, y = check_page_space(pg, y, 40)
            inst = edu.get('institution', '')
            degree = edu.get('degree', '') or edu.get('field', '')
            y = add_text(pg, ml, y, inst, font_size=body_font_size + 0.5, bold=True)
            if degree:
                y = add_text(pg, ml, y, degree, font_size=body_font_size, color=(0.25, 0.25, 0.25))
            period = f"{edu.get('start', '')} – {edu.get('end', '')}"
            gpa = f"   GPA: {edu.get('gpa', '')}" if edu.get('gpa') else ""
            y = add_text(pg, ml, y, period + gpa, font_size=8, color=(0.45, 0.45, 0.45))
            if edu.get('notes'):
                y = add_text(pg, ml, y, edu['notes'], font_size=body_font_size - 0.5, color=(0.4, 0.4, 0.4))
            y += 4

    # Projects
    if projects:
        pg, y = check_page_space(pg, y, 60)
        y = section_header(pg, y, "Projects")
        for proj in projects:
            pg, y = check_page_space(pg, y, 40)
            pname = proj.get('name', '')
            tech = proj.get('tech', '')
            header = pname + (f"  |  {tech}" if tech else "")
            y = add_text(pg, ml, y, header, font_size=body_font_size + 0.5, bold=True)
            if proj.get('url'):
                y = add_text(pg, ml, y, proj['url'], font_size=8, color=(0.2, 0.45, 0.75))
            if proj.get('description'):
                y = add_text(pg, ml, y, proj['description'], font_size=body_font_size - 0.5,
                             color=(0.2, 0.2, 0.2), max_w=content_width)
            y += 4

    # Skills
    if skills:
        pg, y = check_page_space(pg, y, 40)
        y = section_header(pg, y, "Technical Skills")
        skills_str = ",  ".join(str(s) for s in skills if s)
        y = add_text(pg, ml, y, skills_str, font_size=body_font_size, color=(0.15, 0.15, 0.15), max_w=content_width)
        y += 4

    # Certifications
    if certifications:
        pg, y = check_page_space(pg, y, 40)
        y = section_header(pg, y, "Certifications")
        for cert in certifications:
            pg, y = check_page_space(pg, y, 18)
            text = cert.get('name', '')
            if cert.get('issuer'):
                text += f"  —  {cert['issuer']}"
            if cert.get('date'):
                text += f"  ({cert['date']})"
            y = add_text(pg, ml, y, text, font_size=body_font_size - 0.5, color=(0.2, 0.2, 0.2))
        y += 4

    # Achievements
    if achievements:
        pg, y = check_page_space(pg, y, 40)
        y = section_header(pg, y, "Achievements")
        for ach in achievements:
            pg, y = check_page_space(pg, y, 18)
            y = add_text(pg, ml, y, f"• {ach}", font_size=body_font_size - 0.5,
                         color=(0.2, 0.2, 0.2), max_w=content_width)
        y += 4

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@app.route("/api/resume/pdf", methods=["POST"])
@login_required
def api_resume_pdf():
    """
    Generates a text-based PDF for the submitted resume data.
    The PDF is built entirely from text primitives (not screenshots)
    so all text is selectable, searchable, and ATS-parseable.
    """
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return jsonify({"success": False, "message": "Resume data must be a JSON object."}), 400
    resume = payload.get("resume", {})
    if resume is None:
        resume = {}
    if not isinstance(resume, dict):
        return jsonify({"success": False, "message": "Resume data must be a JSON object."}), 400
    template_value = payload.get("template") or "classic"
    template = template_value.strip().lower() if isinstance(template_value, str) else "classic"

    VALID_TEMPLATES = {"classic", "modern", "minimal", "creative"}
    if template not in VALID_TEMPLATES:
        template = "classic"

    try:
        pdf_bytes = _generate_pdf_bytes(resume, template)
    except Exception as exc:
        app.logger.error(f"PDF generation failed: {exc}")
        return jsonify({"success": False, "message": f"PDF generation failed: {exc}"}), 500

    student_name = (resume.get("personal") or {}).get("name", "Resume")
    filename = f"{student_name.replace(' ', '_')}_Resume_{template.capitalize()}.pdf"

    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@app.route("/api/jobs/<int:job_id>/apply", methods=["POST"])
@login_required
def api_apply_to_job(job_id):
    """Create one application only when the student's current PDF is usable."""
    student_id = session["student_id"]
    job = get_job_details(job_id)
    if job is None:
        return jsonify({"success": False, "message": "Job not found."}), 404
    if job["status"] != "Active":
        return jsonify({"success": False, "message": "This job is no longer accepting applications."}), 400
    if has_student_applied(student_id, job_id):
        return jsonify({"success": False, "message": "You have already applied for this job.", "applied": True}), 409

    student = get_student_by_id(student_id)
    if student is None:
        session.clear()
        return jsonify({"success": False, "message": "Session expired."}), 401

    uploaded = get_uploaded_resume(student_id)
    if not _uploaded_resume_is_usable(uploaded):
        return jsonify({
            "success": False,
            "title": "Resume Required",
            "message": "Please upload your resume before applying.",
            "resume_required": True,
            "resume_url": url_for("resume_page"),
        }), 400

    # This value is retained solely for backwards-compatible application rows.
    # Recruiters always resolve the current uploaded_resumes row at view time.
    resume_type = "uploaded_current"
    resume_filename = uploaded["filename"]

    application_id = create_student_application(
        job_id, student_id,
        f"{student['first_name']} {student['last_name']}",
        student["email"], student["phone"] or "",
        resume_type, resume_filename,
    )
    if application_id is None:
        return jsonify({"success": False, "message": "You have already applied for this job.", "applied": True}), 409

    increment_student_application_count(student_id)
    return jsonify({"success": True, "message": "Application submitted successfully.", "application_id": application_id}), 201


def _authorize_application_resume(application):
    """Checks access without trusting any user id from a URL or request body."""
    if not application or not isinstance(application, dict):
        return False
    if session.get("admin_id"):
        return True
    if session.get("student_id") and application.get("student_id") is not None:
        if session.get("student_id") == application.get("student_id"):
            return True
    if session.get("recruiter_id") and application.get("recruiter_id") is not None:
        if session.get("recruiter_id") == application.get("recruiter_id"):
            return True
    return False


@app.route("/applications/<int:application_id>/resume")
def view_application_resume(application_id):
    application = get_application_by_id(application_id)
    if application is None:
        abort(404)
    if not _authorize_application_resume(application):
        abort(403)
    resume = get_uploaded_resume(application["student_id"])
    if not _uploaded_resume_is_usable(resume):
        abort(404)
    return _send_private_resume(resume["filename"], display_name=f"{application['student_name']}_Resume.pdf")


@app.route("/applications/<int:application_id>/resume/download")
def download_application_resume(application_id):
    application = get_application_by_id(application_id)
    if application is None:
        abort(404)
    if not _authorize_application_resume(application):
        abort(403)
    resume = get_uploaded_resume(application["student_id"])
    if not _uploaded_resume_is_usable(resume):
        abort(404)
    return _send_private_resume(
        resume["filename"],
        download=True,
        display_name=f"{application['student_name']}_Resume.pdf",
    )


if __name__ == "__main__":
    init_db()
    init_pg_pool()
    configure_runtime_logging()
    start_ml_warmup(wait=False)
    app.run(debug=app.config["DEBUG"], use_reloader=False)
