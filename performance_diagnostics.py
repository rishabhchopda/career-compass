"""Read-only CareerCompass performance diagnostic runner.

Run with ``PERFORMANCE_DIAGNOSTICS=1 python performance_diagnostics.py``.
It never creates, modifies, or deletes application records. Authenticated page
checks use an existing row's opaque numeric ID in a Flask test-client session;
no account name, password, resume content, or credential is printed.
"""

from __future__ import annotations

import os
import time
import traceback
from dataclasses import dataclass


os.environ.setdefault("PERFORMANCE_DIAGNOSTICS", "1")

import database as db
from app import app


@dataclass
class Result:
    endpoint: str
    status: int | str
    seconds: float
    error: str = ""


def timed(action):
    started = time.perf_counter()
    try:
        return action(), time.perf_counter() - started, ""
    except Exception as exc:  # Diagnostics must continue after one failed probe.
        return None, time.perf_counter() - started, f"{type(exc).__name__}: {exc}"


def first_id(table):
    conn = db.get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(f"SELECT id FROM {table} ORDER BY id LIMIT 1")
        row = cursor.fetchone()
        return row["id"] if row else None
    finally:
        conn.close()


def _select_one():
    conn = db.get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
    finally:
        conn.close()


def direct_database_results(student_id):
    probes = [
        ("connection acquisition", lambda: db.get_db_connection().close()),
        ("SELECT 1", _select_one),
        ("student lookup", lambda: db.get_student_by_id(student_id) if student_id else None),
        ("resume lookup", lambda: db.get_uploaded_resume(student_id) if student_id else None),
        ("dashboard aggregates", lambda: db.get_student_dashboard_metrics(student_id) if student_id else None),
        ("jobs query", lambda: db.get_jobs_for_students(limit=20)),
        ("applications query", lambda: db.get_student_applications(student_id) if student_id else None),
        ("notifications query", lambda: db.get_student_notifications(student_id) if student_id else None),
    ]
    results = []
    for label, action in probes:
        _, seconds, error = timed(action)
        results.append(Result(label, "ok" if not error else "error", seconds, error))
    return results


def route_results(session_key, identity, routes):
    if identity is None:
        return [Result(route, "skipped", 0.0, f"No {session_key} row exists") for route in routes]
    client = app.test_client()
    with client.session_transaction() as session:
        session[session_key] = identity
    results = []
    for route in routes:
        response, seconds, error = timed(lambda route=route: client.get(route))
        status = response.status_code if response is not None else "error"
        results.append(Result(route, status, seconds, error))
    return results


def login_probe():
    client = app.test_client()
    results = []
    for label, action in [
        ("GET /login", lambda: client.get("/login")),
        # No password is guessed or read. Successful navigation is measured by
        # the authenticated-session probes below.
        ("POST /api/login (invalid credentials)", lambda: client.post(
            "/api/login", json={"email": "diagnostic-invalid@example.invalid", "password": "not-a-password"}
        )),
    ]:
        response, seconds, error = timed(action)
        results.append(Result(label, response.status_code if response else "error", seconds, error))
    return results


def model_probe():
    from resume_intelligence import warmup_sentence_transformer
    model, cold, error = timed(warmup_sentence_transformer)
    _, warm, warm_error = timed(warmup_sentence_transformer)
    return [
        Result("SentenceTransformer initialization", "loaded" if model is not None else "fallback", cold, error),
        Result("SentenceTransformer warm access", "ok" if not warm_error else "error", warm, warm_error),
    ]


def print_results(title, results):
    print(f"\n{title}\n{'-' * len(title)}")
    for result in results:
        suffix = f" | {result.error}" if result.error else ""
        print(f"{result.endpoint:48} {str(result.status):>7} {result.seconds:8.3f}s{suffix}")


def main():
    print(f"CareerCompass performance diagnostics (backend={db.DATABASE_BACKEND})")
    student_id = first_id("students")
    recruiter_id = first_id("recruiters")
    admin_id = first_id("admins")

    database_results = direct_database_results(student_id)
    login_results = login_probe()
    public_results = route_results("_diagnostic_public", 0, ["/", "/login", "/register"])
    student_results = route_results("student_id", student_id, [
        "/dashboard", "/jobs", "/job-match", "/resume", "/resume-ai", "/resume-builder",
        "/skill-gap", "/courses", "/saved-jobs", "/applications", "/notifications", "/profile", "/settings",
        "/api/jobs?page=1&page_size=20", "/api/notifications/unread-count", "/api/job-match", "/api/skill-gap", "/api/courses",
    ])
    recruiter_results = route_results("recruiter_id", recruiter_id, [
        "/recruiter/dashboard", "/recruiter/manage-jobs", "/recruiter/applicants", "/recruiter/company-profile", "/recruiter/post-job",
    ])
    admin_results = route_results("admin_id", admin_id, [
        "/admin/dashboard", "/admin/students", "/admin/recruiters", "/admin/jobs", "/admin/company-registrations", "/admin/system",
    ])
    ml_results = model_probe()

    print_results("PostgreSQL diagnostics", database_results)
    print_results("Login diagnostics", login_results)
    print_results("Public routes", public_results)
    print_results("Student routes", student_results)
    print_results("Recruiter routes", recruiter_results)
    print_results("Admin routes", admin_results)
    print_results("ML diagnostics", ml_results)

    all_results = login_results + public_results + student_results + recruiter_results + admin_results
    errors = [result for result in all_results if result.status == 500 or result.error]
    print(f"\n500/errors: {len(errors)}")
    for result in errors:
        print(f"  {result.endpoint}: status={result.status} {result.error}")
    print("\nSlowest routes")
    for result in sorted(all_results, key=lambda item: item.seconds, reverse=True)[:10]:
        print(f"  {result.endpoint}: {result.status} in {result.seconds:.3f}s")
    if db.DATABASE_BACKEND == "postgres":
        try:
            print(f"\nPool stats: {db.get_pg_pool().get_stats()}")
        except Exception as exc:
            print(f"\nPool stats unavailable: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        raise
