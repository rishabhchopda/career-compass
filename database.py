"""CareerCompass database layer with PostgreSQL runtime and SQLite fallback."""

import os
import json
import re
import sqlite3
import logging
import time
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import Path

import sys


_PERF_DIAGNOSTICS = os.environ.get("PERFORMANCE_DIAGNOSTICS", "").strip().casefold() in {"1", "true", "yes", "on"}
_PERF_SLOW_SECONDS = float(os.environ.get("PERFORMANCE_DIAGNOSTICS_SLOW_SECONDS", "1.0"))
_PERF_DB_STATE = ContextVar("careercompass_db_performance_state", default=None)
_PERF_LOGGER = logging.getLogger("careercompass.performance")


def begin_performance_diagnostics():
    """Start request-scoped, opt-in database timing collection.

    The state contains aggregate timings only; query parameters and result data
    are deliberately never retained or logged.
    """
    if not _PERF_DIAGNOSTICS:
        return None
    return _PERF_DB_STATE.set({
        "query_count": 0,
        "query_seconds": 0.0,
        "acquire_count": 0,
        "acquire_seconds": 0.0,
        "commit_seconds": 0.0,
        "rollback_seconds": 0.0,
    })


def end_performance_diagnostics(token):
    """Return request DB timing aggregates and clear its ContextVar state."""
    if token is None:
        return None
    state = _PERF_DB_STATE.get()
    _PERF_DB_STATE.reset(token)
    return state


def _performance_state():
    return _PERF_DB_STATE.get() if _PERF_DIAGNOSTICS else None


def _query_name(sql):
    """Identify SQL safely enough for diagnostics without emitting SQL/values."""
    normalized = " ".join(str(sql).strip().split()).upper()
    operation = normalized.split(" ", 1)[0] if normalized else "SQL"
    table_match = re.search(r"\b(?:FROM|INTO|UPDATE|TABLE)\s+([A-Z_]+)", normalized)
    return f"{operation.lower()}:{table_match.group(1).lower() if table_match else 'unknown'}"


def _record_db_timing(kind, duration, **details):
    state = _performance_state()
    if state is not None:
        state[f"{kind}_seconds"] = state.get(f"{kind}_seconds", 0.0) + duration
        state[f"{kind}_count"] = state.get(f"{kind}_count", 0) + 1
    if _PERF_DIAGNOSTICS and duration >= _PERF_SLOW_SECONDS:
        detail_text = " ".join(f"{key}={value}" for key, value in details.items())
        _PERF_LOGGER.warning("[DB][SLOW] operation=%s duration=%.3fs %s", kind, duration, detail_text)

DB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "instance")


def is_pytest_running():
    return bool(
        os.environ.get("PYTEST_RUNNING")
        or os.environ.get("PYTEST_CURRENT_TEST")
        or "pytest" in sys.modules
    )


if is_pytest_running() and os.environ.get("TEST_DB_PATH"):
    DB_PATH = os.environ["TEST_DB_PATH"]
elif is_pytest_running():
    DB_PATH = os.path.join(DB_DIR, "test_careercompass.db")
else:
    DB_PATH = os.path.join(DB_DIR, "careercompass.db")


def load_local_env():
    """Load local development settings without logging or overwriting shell values.

    The project intentionally avoids a dotenv runtime dependency.  Values already
    supplied by the deployment environment take precedence over the local .env.
    """
    env_path = Path(__file__).resolve().with_name(".env")
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, separator, value = line.partition("=")
        key = key.strip()
        if not separator or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        # Never populate the real production/development DATABASE_URL when running under pytest
        if key == "DATABASE_URL" and is_pytest_running() and not os.environ.get("CAREERCOMPASS_TEST_DATABASE_URL"):
            continue
        os.environ.setdefault(key, value)


load_local_env()

if is_pytest_running() and not os.environ.get("CAREERCOMPASS_TEST_DATABASE_URL"):
    DATABASE_BACKEND = "sqlite"
    os.environ.pop("DATABASE_URL", None)
else:
    _configured_backend = os.environ.get("DATABASE_BACKEND", "").strip().lower()
    DATABASE_BACKEND = _configured_backend or ("postgres" if os.environ.get("DATABASE_URL") else "sqlite")

if DATABASE_BACKEND not in {"sqlite", "postgres"}:
    raise RuntimeError("DATABASE_BACKEND must be either 'sqlite' or 'postgres'.")


class DatabaseRow(dict):
    """PostgreSQL row with the sqlite3.Row access patterns used by this app."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


def _postgres_parameter_style(sql):
    """Convert only executable SQLite qmark placeholders to PostgreSQL %s.

    This lexical conversion is deliberately limited to placeholders outside SQL
    string literals and identifiers; SQLite-specific SQL constructs are handled
    explicitly at their call sites instead of by global replacement.
    """
    result = []
    quote = None
    index = 0
    while index < len(sql):
        char = sql[index]
        if quote:
            result.append(char)
            if char == quote:
                if index + 1 < len(sql) and sql[index + 1] == quote:
                    result.append(sql[index + 1])
                    index += 1
                else:
                    quote = None
        elif char in {"'", '"'}:
            quote = char
            result.append(char)
        elif char == "?":
            result.append("%s")
        else:
            result.append(char)
        index += 1
    return "".join(result)


class PostgresCursor:
    """Small DB-API compatibility wrapper for the existing helper functions."""

    def __init__(self, cursor):
        self._cursor = cursor

    def execute(self, sql, params=None):
        started = time.perf_counter()
        self._cursor.execute(_postgres_parameter_style(sql), params)
        duration = time.perf_counter() - started
        state = _performance_state()
        if state is not None:
            state["query_count"] += 1
            state["query_seconds"] += duration
        if _PERF_DIAGNOSTICS and duration >= _PERF_SLOW_SECONDS:
            _PERF_LOGGER.warning("[DB][SLOW] query_name=%s duration=%.3fs", _query_name(sql), duration)
        return self

    def executemany(self, sql, params_seq):
        started = time.perf_counter()
        self._cursor.executemany(_postgres_parameter_style(sql), params_seq)
        duration = time.perf_counter() - started
        state = _performance_state()
        if state is not None:
            state["query_count"] += 1
            state["query_seconds"] += duration
        if _PERF_DIAGNOSTICS and duration >= _PERF_SLOW_SECONDS:
            _PERF_LOGGER.warning("[DB][SLOW] query_name=%s duration=%.3fs", _query_name(sql), duration)
        return self

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    def __iter__(self):
        return iter(self._cursor)

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def close(self):
        self._cursor.close()


import atexit
import threading

_PG_POOL = None
_PG_POOL_LOCK = threading.Lock()


class PostgresConnection:
    def __init__(self, connection):
        self._connection = connection

    def cursor(self):
        return PostgresCursor(self._connection.cursor())

    def commit(self):
        started = time.perf_counter()
        self._connection.commit()
        _record_db_timing("commit", time.perf_counter() - started)

    def rollback(self):
        started = time.perf_counter()
        self._connection.rollback()
        _record_db_timing("rollback", time.perf_counter() - started)

    def close(self):
        self._connection.close()


class PooledPostgresConnection:
    """DB-API compatible wrapper for pooled PostgreSQL connections.

    Delegates cursor, commit, rollback to underlying psycopg Connection.
    Calling close() returns connection to pool instead of destroying TCP session.
    """

    def __init__(self, connection, pool):
        self._connection = connection
        self._pool = pool
        self._closed = False

    def cursor(self):
        return PostgresCursor(self._connection.cursor())

    def commit(self):
        started = time.perf_counter()
        self._connection.commit()
        _record_db_timing("commit", time.perf_counter() - started)

    def rollback(self):
        started = time.perf_counter()
        self._connection.rollback()
        _record_db_timing("rollback", time.perf_counter() - started)

    def close(self):
        if not self._closed and self._pool is not None:
            started = time.perf_counter()
            try:
                self._pool.putconn(self._connection)
            except Exception:
                pass
            _record_db_timing("return", time.perf_counter() - started)
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            try:
                self.rollback()
            except Exception:
                pass
        self.close()


def get_pg_pool():
    """Get or lazily initialize the PostgreSQL ConnectionPool singleton."""
    global _PG_POOL
    if _PG_POOL is not None:
        return _PG_POOL
    with _PG_POOL_LOCK:
        if _PG_POOL is not None:
            return _PG_POOL
        if DATABASE_BACKEND != "postgres":
            return None
        database_url = os.environ.get("DATABASE_URL")
        if not database_url:
            raise RuntimeError("DATABASE_URL is required when DATABASE_BACKEND=postgres.")
        try:
            from psycopg_pool import ConnectionPool
            from psycopg.rows import class_row
        except ImportError as exc:
            raise RuntimeError("PostgreSQL pool support requires the psycopg_pool package.") from exc

        _PG_POOL = ConnectionPool(
            conninfo=database_url,
            min_size=2,
            max_size=10,
            max_idle=300,
            open=True,
            kwargs={"row_factory": class_row(DatabaseRow)},
        )
        return _PG_POOL


def init_pg_pool():
    """Eagerly initialize and pre-warm the PostgreSQL connection pool."""
    if DATABASE_BACKEND == "postgres":
        pool = get_pg_pool()
        if pool is not None:
            try:
                pool.wait(timeout=10.0)
            except Exception:
                pass
        return pool
    return None


def close_pg_pool():
    """Safely close the PostgreSQL connection pool at application shutdown."""
    global _PG_POOL
    with _PG_POOL_LOCK:
        if _PG_POOL is not None:
            try:
                _PG_POOL.close()
            except Exception:
                pass
            _PG_POOL = None


atexit.register(close_pg_pool)


def _insert_ignore_sql(sql):
    """Translate the four audited INSERT OR IGNORE call sites for PostgreSQL."""
    if DATABASE_BACKEND != "postgres":
        return sql
    if "INSERT OR IGNORE" not in sql:
        return sql
    return re.sub(r"INSERT\s+OR\s+IGNORE", "INSERT", sql, count=1, flags=re.IGNORECASE).rstrip() + " ON CONFLICT DO NOTHING"


def get_db_connection():
    if DATABASE_BACKEND == "postgres":
        pool = get_pg_pool()
        if pool is not None:
            started = time.perf_counter()
            conn = pool.getconn()
            _record_db_timing("acquire", time.perf_counter() - started)
            return PooledPostgresConnection(conn, pool)
        database_url = os.environ.get("DATABASE_URL")
        if not database_url:
            raise RuntimeError("DATABASE_URL is required when DATABASE_BACKEND=postgres.")
        try:
            import psycopg
            from psycopg.rows import class_row
        except ImportError as exc:
            raise RuntimeError("PostgreSQL support requires the psycopg package.") from exc
        return PostgresConnection(psycopg.connect(database_url, row_factory=class_row(DatabaseRow)))
    
    target_path = DB_PATH
    if is_pytest_running() and os.environ.get("TEST_DB_PATH"):
        target_path = os.environ["TEST_DB_PATH"]
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    conn = sqlite3.connect(target_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Initialize SQLite only; PostgreSQL startup verifies its existing schema and applies additive migrations."""
    if DATABASE_BACKEND == "postgres":
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT to_regclass('public.students') AS students")
            if cursor.fetchone()["students"] is None:
                raise RuntimeError(
                    "PostgreSQL schema is missing. Run migrate_sqlite_to_postgres.py "
                    "and verify it before enabling DATABASE_BACKEND=postgres."
                )
            cursor.execute("ALTER TABLE applications ADD COLUMN IF NOT EXISTS rejection_remark TEXT;")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS company_verification_reports (
                    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                    request_id BIGINT NOT NULL REFERENCES company_registration_requests(id) ON DELETE CASCADE,
                    company_name TEXT NOT NULL,
                    overall_score INTEGER NOT NULL DEFAULT 0,
                    trust_level TEXT NOT NULL DEFAULT 'Moderate — Review Carefully',
                    status TEXT NOT NULL DEFAULT 'Not Started',
                    researched_at TEXT NOT NULL,
                    model_name TEXT NOT NULL DEFAULT '',
                    summary TEXT DEFAULT '',
                    parameter_scores JSONB NOT NULL DEFAULT '{}'::jsonb,
                    five_year_performance JSONB NOT NULL DEFAULT '[]'::jsonb,
                    hiring_patterns JSONB NOT NULL DEFAULT '{}'::jsonb,
                    warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
                    disclaimer TEXT DEFAULT ''
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS company_verification_evidence (
                    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                    report_id BIGINT NOT NULL REFERENCES company_verification_reports(id) ON DELETE CASCADE,
                    category TEXT NOT NULL,
                    claim TEXT NOT NULL,
                    value TEXT DEFAULT '',
                    source_title TEXT DEFAULT '',
                    source_url TEXT DEFAULT '',
                    source_type TEXT DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 0.0,
                    verification_status TEXT NOT NULL DEFAULT 'unverified',
                    collected_at TEXT NOT NULL
                );
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_verification_reports_request
                ON company_verification_reports (request_id);
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_verification_evidence_report
                ON company_verification_evidence (report_id);
            """)
            conn.commit()
        finally:
            conn.close()
        print("[database] PostgreSQL schema connection verified and updated.")
        return

    os.makedirs(DB_DIR, exist_ok=True)
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            career_type TEXT NOT NULL,
            job_preference TEXT NOT NULL,
            skills TEXT NOT NULL,
            target_role TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    # Dashboard Module: tracks per-student application/interview counters.
    # Separate table so the existing `students` schema is never altered.
    # Counts start at zero and are updated when a real application is made.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_stats (
            student_id INTEGER PRIMARY KEY,
            applications_sent INTEGER NOT NULL DEFAULT 0,
            interviews_scheduled INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (student_id) REFERENCES students (id)
        )
    """)

    conn.commit()

    # ------------------------------------------------------------------
    # Settings Module: extend the existing `students` table with
    # additional profile/preference columns, added only if missing.
    # This is a safe, additive migration — it never drops or rewrites
    # the table, so existing rows and their data are fully preserved.
    # ------------------------------------------------------------------
    existing_columns = {row[1] for row in cursor.execute("PRAGMA table_info(students)")}

    settings_columns = {
        "phone": "TEXT DEFAULT ''",
        "website": "TEXT DEFAULT ''",
        "location": "TEXT DEFAULT ''",
        "theme": "TEXT DEFAULT 'light'",
        "notification_preferences": "TEXT DEFAULT ''",
        "privacy_mode": "TEXT DEFAULT 'public'",
    }

    for column_name, column_def in settings_columns.items():
        if column_name not in existing_columns:
            cursor.execute(f"ALTER TABLE students ADD COLUMN {column_name} {column_def}")

    conn.commit()
    # ------------------------------------------------------------------
    # Recruiter Portal: three new tables, fully independent of the
    # student-facing tables above. Nothing here alters `students`,
    # `student_stats`, or their data.
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS recruiters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recruiter_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            job_type TEXT NOT NULL,
            location TEXT NOT NULL,
            salary TEXT,
            experience TEXT,
            skills TEXT,
            description TEXT,
            status TEXT NOT NULL DEFAULT 'Active',
            created_at TEXT NOT NULL,
            FOREIGN KEY (recruiter_id) REFERENCES recruiters (id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL DEFAULT 0,
            student_name TEXT NOT NULL,
            student_email TEXT NOT NULL,
            student_phone TEXT DEFAULT '',
            resume_type TEXT DEFAULT '',
            resume_file_path TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Applied',
            applied_at TEXT NOT NULL,
            FOREIGN KEY (job_id) REFERENCES jobs (id),
            FOREIGN KEY (student_id) REFERENCES students (id)
        )
    """)

    # Safe additive column migrations for applications table
    app_columns = {row[1] for row in cursor.execute("PRAGMA table_info(applications)")}
    if "student_id" not in app_columns:
        cursor.execute("ALTER TABLE applications ADD COLUMN student_id INTEGER NOT NULL DEFAULT 0")
    if "student_phone" not in app_columns:
        cursor.execute("ALTER TABLE applications ADD COLUMN student_phone TEXT DEFAULT ''")
    if "resume_type" not in app_columns:
        cursor.execute("ALTER TABLE applications ADD COLUMN resume_type TEXT DEFAULT ''")
    if "resume_file_path" not in app_columns:
        cursor.execute("ALTER TABLE applications ADD COLUMN resume_file_path TEXT DEFAULT ''")
    if "last_updated_at" not in app_columns:
        cursor.execute("ALTER TABLE applications ADD COLUMN last_updated_at TEXT")
    if "rejection_remark" not in app_columns:
        cursor.execute("ALTER TABLE applications ADD COLUMN rejection_remark TEXT")

    # Application status changes belong to the same application record that
    # students, recruiters, and admins read.  This companion history table is
    # additive: it records transitions without introducing a second status
    # system or modifying any existing application identity/data.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS application_status_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            application_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            changed_at TEXT NOT NULL,
            FOREIGN KEY (application_id) REFERENCES applications (id)
        )
    """)

    # Existing recruiters are already approved companies.  These additive
    # fields let new approved registrations retain their company/recruiter
    # profile without altering the established job ownership model.
    recruiter_columns = {row[1] for row in cursor.execute("PRAGMA table_info(recruiters)")}
    recruiter_migrations = {
        "account_status": "TEXT NOT NULL DEFAULT 'Active'",
        "company_phone": "TEXT DEFAULT ''",
        "company_website": "TEXT DEFAULT ''",
        "industry": "TEXT DEFAULT ''",
        "company_size": "TEXT DEFAULT ''",
        "company_location": "TEXT DEFAULT ''",
        "company_description": "TEXT DEFAULT ''",
        "recruiter_name": "TEXT DEFAULT ''",
        "recruiter_designation": "TEXT DEFAULT ''",
        "recruiter_contact": "TEXT DEFAULT ''",
        "approved_at": "TEXT DEFAULT ''",
        "approved_by": "INTEGER",
    }
    for column_name, column_def in recruiter_migrations.items():
        if column_name not in recruiter_columns:
            cursor.execute(f"ALTER TABLE recruiters ADD COLUMN {column_name} {column_def}")
    cursor.execute("UPDATE recruiters SET account_status = 'Active' WHERE account_status IS NULL OR TRIM(account_status) = ''")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_registration_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_name TEXT NOT NULL,
            company_email TEXT NOT NULL,
            company_phone TEXT NOT NULL,
            company_website TEXT DEFAULT '',
            industry TEXT NOT NULL,
            company_size TEXT NOT NULL,
            company_location TEXT NOT NULL,
            company_description TEXT NOT NULL,
            recruiter_name TEXT NOT NULL,
            recruiter_designation TEXT NOT NULL,
            recruiter_contact TEXT NOT NULL,
            recruiter_email TEXT NOT NULL,
            login_email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            submitted_at TEXT NOT NULL,
            reviewed_at TEXT DEFAULT '',
            reviewed_by INTEGER,
            admin_remarks TEXT DEFAULT '',
            rejection_reason TEXT DEFAULT '',
            FOREIGN KEY (reviewed_by) REFERENCES admins (id)
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_company_registration_requests_status
        ON company_registration_requests (status, submitted_at)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_application_status_history_application
        ON application_status_history (application_id, changed_at)
    """)
    cursor.execute("""
        UPDATE applications
        SET last_updated_at = applied_at
        WHERE last_updated_at IS NULL OR TRIM(last_updated_at) = ''
    """)

    # Backfill an initial Applied event for legacy applications so timelines
    # remain truthful after upgrading an existing database.
    cursor.execute("""
        INSERT INTO application_status_history (application_id, status, changed_at)
        SELECT a.id, 'Applied', a.applied_at
        FROM applications a
        WHERE NOT EXISTS (
            SELECT 1 FROM application_status_history h
            WHERE h.application_id = a.id
        )
    """)
    cursor.execute("""
        INSERT INTO application_status_history (application_id, status, changed_at)
        SELECT a.id, a.status, COALESCE(a.last_updated_at, a.applied_at)
        FROM applications a
        WHERE a.status != 'Applied'
          AND NOT EXISTS (
              SELECT 1 FROM application_status_history h
              WHERE h.application_id = a.id AND h.status = a.status
          )
    """)

    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_applications_student_job
        ON applications (student_id, job_id)
    """)

    conn.commit()

    # ------------------------------------------------------------------
    # Uploaded Resumes Table: stores metadata for uploaded PDF resumes.
    # One active uploaded resume per student (UNIQUE student_id).
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS uploaded_resumes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL UNIQUE,
            filename TEXT NOT NULL,
            original_filename TEXT NOT NULL,
            file_size INTEGER NOT NULL,
            uploaded_at TEXT NOT NULL,
            FOREIGN KEY (student_id) REFERENCES students (id)
        )
    """)

    conn.commit()

    # Resume Analysis: one derived, privacy-preserving analysis per current
    # uploaded-resume record. The extracted JSON deliberately excludes raw
    # PDF text; only the structured parser output is retained.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS resume_analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uploaded_resume_id INTEGER NOT NULL UNIQUE,
            extracted_data TEXT NOT NULL DEFAULT '{}',
            normalized_skills TEXT NOT NULL DEFAULT '[]',
            parser_version TEXT NOT NULL,
            source_fingerprint TEXT NOT NULL,
            source_object_key TEXT NOT NULL,
            analyzed_at TEXT NOT NULL,
            status TEXT NOT NULL,
            error_code TEXT DEFAULT '',
            error_message TEXT DEFAULT '',
            FOREIGN KEY (uploaded_resume_id) REFERENCES uploaded_resumes (id) ON DELETE CASCADE
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_resume_analyses_source
        ON resume_analyses (source_fingerprint)
    """)

    conn.commit()

    # ------------------------------------------------------------------
    # Student Notification System: one new table, fully independent of
    # every other table above. Nothing here alters students, recruiters,
    # jobs, or applications. Notifications persist regardless of whether
    # the target student is logged in at the time they're created —
    # they're read back the next time that student logs in.
    #
    # UNIQUE(student_id, job_id, type) prevents duplicate "new_job"
    # notifications if job-posting notification creation is ever
    # accidentally triggered twice for the same job. SQLite treats NULLs
    # as distinct in UNIQUE constraints, so future notification types
    # that don't reference a job_id (job_id = NULL) are never blocked
    # by this constraint.
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            job_id INTEGER,
            recruiter_id INTEGER,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (student_id) REFERENCES students (id),
            FOREIGN KEY (job_id) REFERENCES jobs (id),
            FOREIGN KEY (recruiter_id) REFERENCES recruiters (id),
            UNIQUE (student_id, job_id, type)
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_notifications_student_unread
        ON notifications (student_id, is_read)
    """)

    conn.commit()

    # ------------------------------------------------------------------
    # Saved Jobs Module: stores jobs bookmarked by students.
    # UNIQUE(student_id, job_id) prevents duplicate saves at the DB level
    # so even concurrent clicks cannot create a double-save.
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS saved_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            job_id INTEGER NOT NULL,
            saved_at TEXT NOT NULL,
            FOREIGN KEY (student_id) REFERENCES students (id),
            FOREIGN KEY (job_id) REFERENCES jobs (id),
            UNIQUE (student_id, job_id)
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_saved_jobs_student
        ON saved_jobs (student_id)
    """)

    # ------------------------------------------------------------------
    # Resume Builder Module: stores the student's resume JSON blob.
    # One row per student — updated in-place on every save.
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS resume_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL UNIQUE,
            resume_json TEXT NOT NULL DEFAULT '{}',
            template TEXT NOT NULL DEFAULT 'classic',
            updated_at TEXT NOT NULL,
            FOREIGN KEY (student_id) REFERENCES students (id)
        )
    """)

    conn.commit()

    # Admin Portal: one new table, fully independent of every other
    # table. Nothing here alters students/recruiters/jobs/applications
    # or their data.
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    conn.commit()

    # Company Verification & Trust Analysis Module Tables
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_verification_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER NOT NULL,
            company_name TEXT NOT NULL,
            overall_score INTEGER NOT NULL DEFAULT 0,
            trust_level TEXT NOT NULL DEFAULT 'Moderate — Review Carefully',
            status TEXT NOT NULL DEFAULT 'Not Started',
            researched_at TEXT NOT NULL,
            model_name TEXT NOT NULL DEFAULT '',
            summary TEXT DEFAULT '',
            parameter_scores TEXT NOT NULL DEFAULT '{}',
            five_year_performance TEXT NOT NULL DEFAULT '[]',
            hiring_patterns TEXT NOT NULL DEFAULT '{}',
            warnings TEXT NOT NULL DEFAULT '[]',
            disclaimer TEXT DEFAULT '',
            FOREIGN KEY (request_id) REFERENCES company_registration_requests (id) ON DELETE CASCADE
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_verification_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            claim TEXT NOT NULL,
            value TEXT DEFAULT '',
            source_title TEXT DEFAULT '',
            source_url TEXT DEFAULT '',
            source_type TEXT DEFAULT '',
            confidence REAL NOT NULL DEFAULT 0.0,
            verification_status TEXT NOT NULL DEFAULT 'unverified',
            collected_at TEXT NOT NULL,
            FOREIGN KEY (report_id) REFERENCES company_verification_reports (id) ON DELETE CASCADE
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_verification_reports_request
        ON company_verification_reports (request_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_verification_evidence_report
        ON company_verification_evidence (report_id)
    """)
    conn.commit()

    conn.close()
    print(f"[database] SQLite ready at: {DB_PATH}")



def email_exists(email):
    """Checks whether a given email is already registered."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM students WHERE email = ?", (email.lower(),))
    row = cursor.fetchone()
    conn.close()
    return row is not None


def get_student_by_email(email):
    """Fetches a single student row by email (used for login authentication)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM students WHERE email = ?", (email.lower(),))
    row = cursor.fetchone()
    conn.close()
    return row


def get_student_by_id(student_id):
    """Fetches a single student row by primary key (used by the Dashboard)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM students WHERE id = ?", (student_id,))
    row = cursor.fetchone()
    conn.close()
    return row


def get_or_create_student_stats(student_id):
    """
    Returns the applications_sent / interviews_scheduled counters for a
    student from SQLite. If this is the student's first dashboard visit,
    creates a zero-valued row so later real application updates are tracked.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM student_stats WHERE student_id = ?", (student_id,))
    row = cursor.fetchone()

    if row is None:
        cursor.execute("""
            INSERT INTO student_stats (student_id, applications_sent, interviews_scheduled, updated_at)
            VALUES (?, 0, 0, ?)
        """, (student_id, datetime.utcnow().isoformat(timespec="seconds")))
        conn.commit()
        cursor.execute("SELECT * FROM student_stats WHERE student_id = ?", (student_id,))
        row = cursor.fetchone()

    conn.close()
    return row


def get_student_dashboard_metrics(student_id, has_resume=None):
    """Efficient, student-scoped aggregates for the Student Dashboard."""
    now = datetime.utcnow()
    week_start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    previous_week_start = week_start - timedelta(days=7)

    month_starts = []
    year, month = now.year, now.month
    for _ in range(6):
        month_starts.append(datetime(year, month, 1))
        month = 12 if month == 1 else month - 1
        year = year - 1 if month == 12 else year
    month_starts.reverse()
    first_month = month_starts[0].isoformat(timespec="seconds")

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT
            COUNT(*) AS application_count,
            SUM(CASE WHEN applied_at >= ? THEN 1 ELSE 0 END) AS current_week_applications,
            SUM(CASE WHEN applied_at >= ? AND applied_at < ? THEN 1 ELSE 0 END) AS previous_week_applications,
            SUM(CASE WHEN status = 'Interview' THEN 1 ELSE 0 END) AS interview_count
        FROM applications
        WHERE student_id = ?
    """, (
        week_start.isoformat(timespec="seconds"), previous_week_start.isoformat(timespec="seconds"),
        week_start.isoformat(timespec="seconds"), student_id,
    ))
    totals = dict(cursor.fetchone())

    cursor.execute("""
        SELECT substr(applied_at, 1, 7) AS month, COUNT(*) AS count
        FROM applications
        WHERE student_id = ? AND applied_at >= ?
        GROUP BY substr(applied_at, 1, 7)
    """, (student_id, first_month))
    applications_by_month = {row["month"]: row["count"] for row in cursor.fetchall()}

    cursor.execute("""
        SELECT
            SUM(CASE WHEN changed_at >= ? THEN 1 ELSE 0 END) AS current_week_interviews,
            SUM(CASE WHEN changed_at >= ? AND changed_at < ? THEN 1 ELSE 0 END) AS previous_week_interviews
        FROM application_status_history h
        JOIN applications a ON a.id = h.application_id
        WHERE a.student_id = ? AND h.status = 'Interview'
    """, (
        week_start.isoformat(timespec="seconds"), previous_week_start.isoformat(timespec="seconds"),
        week_start.isoformat(timespec="seconds"), student_id,
    ))
    interview_weekly = dict(cursor.fetchone())

    cursor.execute("""
        SELECT substr(h.changed_at, 1, 7) AS month, COUNT(*) AS count
        FROM application_status_history h
        JOIN applications a ON a.id = h.application_id
        WHERE a.student_id = ? AND h.status = 'Interview' AND h.changed_at >= ?
        GROUP BY substr(h.changed_at, 1, 7)
    """, (student_id, first_month))
    interviews_by_month = {row["month"]: row["count"] for row in cursor.fetchall()}

    if has_resume is None:
        cursor.execute("""
            SELECT EXISTS(SELECT 1 FROM uploaded_resumes WHERE student_id = ?)
                OR EXISTS(SELECT 1 FROM resume_data WHERE student_id = ?) AS has_resume
        """, (student_id, student_id))
        has_resume = bool(cursor.fetchone()["has_resume"])
    conn.close()

    labels = [item.strftime("%b") for item in month_starts]
    month_keys = [item.strftime("%Y-%m") for item in month_starts]
    return {
        "application_count": totals["application_count"] or 0,
        "interview_count": totals["interview_count"] or 0,
        "application_week_delta": (totals["current_week_applications"] or 0) - (totals["previous_week_applications"] or 0),
        "interview_week_delta": (interview_weekly["current_week_interviews"] or 0) - (interview_weekly["previous_week_interviews"] or 0),
        "chart": {
            "labels": labels,
            "applications": [applications_by_month.get(key, 0) for key in month_keys],
            "interviews": [interviews_by_month.get(key, 0) for key in month_keys],
        },
        "has_activity": bool(totals["application_count"] or any(interviews_by_month.values())),
        "has_resume": has_resume,
    }


def increment_student_application_count(student_id):
    """Increment the dashboard's real application count after a successful insert."""
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.utcnow().isoformat(timespec="seconds")
    applications_sent_value = (
        "applications_sent + 1"
        if DATABASE_BACKEND == "sqlite"
        else "student_stats.applications_sent + 1"
    )
    cursor.execute(f"""
        INSERT INTO student_stats (student_id, applications_sent, interviews_scheduled, updated_at)
        VALUES (?, 1, 0, ?)
        ON CONFLICT(student_id) DO UPDATE SET
            applications_sent = {applications_sent_value},
            updated_at = excluded.updated_at
    """, (student_id, now))
    conn.commit()
    conn.close()


def get_complete_student_profile(student_id):
    """
    Profile Module helper: returns a single dict combining the student's
    core record (from `students`) with their stats (from `student_stats`).
    Reuses get_student_by_id() and get_or_create_student_stats() rather
    than duplicating any query logic. Returns None if the student
    doesn't exist.
    """
    student = get_student_by_id(student_id)
    if student is None:
        return None

    stats = get_or_create_student_stats(student_id)

    profile = dict(student)
    profile["applications_sent"] = stats["applications_sent"]
    profile["interviews_scheduled"] = stats["interviews_scheduled"]
    return profile


def insert_student(first_name, last_name, email, password_hash,
                    career_type, job_preference, skills, target_role):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO students
            (first_name, last_name, email, password_hash,
             career_type, job_preference, skills, target_role, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        first_name, last_name, email.lower(), password_hash,
        career_type, job_preference, skills, target_role,
        datetime.utcnow().isoformat(timespec="seconds")
    ))
    conn.commit()
    conn.close()


# ------------------------------------------------------------------
# Settings Module helpers
# ------------------------------------------------------------------

DEFAULT_NOTIFICATION_PREFERENCES = {
    "email_notifications": True,
    "push_notifications": True,
    "interview_alerts": True,
    "application_updates": True,
    "course_recommendations": False,
}


def get_notification_preferences(student):
    """
    Parses the stored notification_preferences JSON string for a student
    row. Falls back to sensible defaults if unset or malformed.
    """
    raw = student["notification_preferences"] if student is not None else None
    if not raw:
        return dict(DEFAULT_NOTIFICATION_PREFERENCES)
    try:
        parsed = json.loads(raw)
        prefs = dict(DEFAULT_NOTIFICATION_PREFERENCES)
        prefs.update({k: bool(v) for k, v in parsed.items() if k in DEFAULT_NOTIFICATION_PREFERENCES})
        return prefs
    except (ValueError, TypeError):
        return dict(DEFAULT_NOTIFICATION_PREFERENCES)


def update_student_account(student_id, first_name, last_name, email,
                            phone, website, location):
    """Updates editable Account-tab fields for a student."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE students
        SET first_name = ?, last_name = ?, email = ?, phone = ?, website = ?, location = ?
        WHERE id = ?
    """, (first_name, last_name, email.lower(), phone, website, location, student_id))
    conn.commit()
    conn.close()


def update_student_password(student_id, new_password_hash):
    """Updates a student's hashed password."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE students SET password_hash = ? WHERE id = ?",
        (new_password_hash, student_id)
    )
    conn.commit()
    conn.close()


def update_notification_preferences(student_id, preferences_dict):
    """Persists the Notifications-tab toggle states as a JSON string."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE students SET notification_preferences = ? WHERE id = ?",
        (json.dumps(preferences_dict), student_id)
    )
    conn.commit()
    conn.close()


def update_privacy_mode(student_id, privacy_mode):
    """Persists the Privacy-tab profile visibility setting ('public'/'private')."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE students SET privacy_mode = ? WHERE id = ?",
        (privacy_mode, student_id)
    )
    conn.commit()
    conn.close()


def update_theme(student_id, theme):
    """Persists the Appearance-tab theme preference ('light'/'dark'/'system')."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE students SET theme = ? WHERE id = ?",
        (theme, student_id)
    )
    conn.commit()
    conn.close()


# ==================================================================
# Recruiter Portal helpers
# ==================================================================

def get_recruiter_by_email(email):
    """Fetches a single recruiter row by company email (used for login)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM recruiters WHERE email = ?", (email.lower(),))
    row = cursor.fetchone()
    conn.close()
    return row


def get_recruiter_by_id(recruiter_id):
    """Fetches a single recruiter row by primary key."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM recruiters WHERE id = ?", (recruiter_id,))
    row = cursor.fetchone()
    conn.close()
    return row


def get_company_registration_by_login_email(email):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM company_registration_requests WHERE login_email = ?", (email.lower(),))
    row = cursor.fetchone()
    conn.close()
    return row


def create_company_registration_request(details):
    """Create one pending request; never creates an active recruiter account."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT 1 FROM recruiters WHERE email IN (?, ?, ?)", (details["login_email"], details["company_email"], details["recruiter_email"]))
        if cursor.fetchone() is not None:
            return {"result": "duplicate"}
        cursor.execute("""
            SELECT 1 FROM company_registration_requests
            WHERE login_email = ? OR company_email = ? OR recruiter_email = ?
            LIMIT 1
        """, (details["login_email"], details["company_email"], details["recruiter_email"]))
        if cursor.fetchone() is not None:
            return {"result": "duplicate"}
        now = datetime.utcnow().isoformat(timespec="seconds")
        insert_sql = """
            INSERT INTO company_registration_requests (
                company_name, company_email, company_phone, company_website, industry,
                company_size, company_location, company_description, recruiter_name,
                recruiter_designation, recruiter_contact, recruiter_email, login_email,
                password_hash, status, submitted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', ?)
        """
        if DATABASE_BACKEND == "postgres":
            insert_sql += " RETURNING id"
        cursor.execute(insert_sql, (
            details["company_name"], details["company_email"], details["company_phone"],
            details["company_website"], details["industry"], details["company_size"],
            details["company_location"], details["company_description"], details["recruiter_name"],
            details["recruiter_designation"], details["recruiter_contact"], details["recruiter_email"],
            details["login_email"], details["password_hash"], now,
        ))
        request_id = cursor.fetchone()["id"] if DATABASE_BACKEND == "postgres" else cursor.lastrowid
        conn.commit()
        return {"result": "created", "id": request_id}
    finally:
        conn.close()


def get_company_registration_requests(search="", status="All"):
    conn = get_db_connection()
    cursor = conn.cursor()
    query = "SELECT * FROM company_registration_requests WHERE 1 = 1"
    params = []
    if status in {"Pending", "Approved", "Rejected"}:
        query += " AND status = ?"
        params.append(status)
    if search:
        query += " AND (company_name LIKE ? OR company_email LIKE ? OR recruiter_name LIKE ?)"
        match = f"%{search}%"
        params.extend([match, match, match])
    query += " ORDER BY submitted_at DESC"
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_company_registration_counts():
    conn = get_db_connection()
    cursor = conn.cursor()
    counts = {status: 0 for status in ("Pending", "Approved", "Rejected")}
    for row in cursor.execute("SELECT status, COUNT(*) AS count FROM company_registration_requests GROUP BY status"):
        if row["status"] in counts:
            counts[row["status"]] = row["count"]
    counts["Total"] = sum(counts.values())
    conn.close()
    return counts


def get_company_registration_request(request_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT r.*, a.username AS reviewed_by_username
        FROM company_registration_requests r
        LEFT JOIN admins a ON a.id = r.reviewed_by
        WHERE r.id = ?
    """, (request_id,))
    row = cursor.fetchone()
    conn.close()
    return row


def review_company_registration(request_id, admin_id, decision, remarks=""):
    """Atomically approve/reject a pending company registration request."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN" if DATABASE_BACKEND == "postgres" else "BEGIN IMMEDIATE")
        cursor.execute("SELECT * FROM company_registration_requests WHERE id = ?", (request_id,))
        request_row = cursor.fetchone()
        if request_row is None:
            conn.rollback()
            return {"result": "not_found"}
        if request_row["status"] != "Pending":
            conn.rollback()
            return {"result": "already_reviewed", "status": request_row["status"]}
        if decision == "Rejected" and not remarks.strip():
            conn.rollback()
            return {"result": "remarks_required"}
        now = datetime.utcnow().isoformat(timespec="seconds")
        if decision == "Rejected":
            cursor.execute("""
                UPDATE company_registration_requests
                SET status = 'Rejected', reviewed_at = ?, reviewed_by = ?,
                    admin_remarks = ?, rejection_reason = ?
                WHERE id = ?
            """, (now, admin_id, remarks, remarks, request_id))
            conn.commit()
            return {"result": "rejected"}

        cursor.execute("SELECT 1 FROM recruiters WHERE email IN (?, ?, ?)", (request_row["login_email"], request_row["company_email"], request_row["recruiter_email"]))
        if cursor.fetchone() is not None:
            conn.rollback()
            return {"result": "duplicate"}
        insert_sql = """
            INSERT INTO recruiters (
                company_name, email, password_hash, created_at, account_status,
                company_phone, company_website, industry, company_size, company_location,
                company_description, recruiter_name, recruiter_designation,
                recruiter_contact, approved_at, approved_by
            ) VALUES (?, ?, ?, ?, 'Active', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        if DATABASE_BACKEND == "postgres":
            insert_sql += " RETURNING id"
        cursor.execute(insert_sql, (
            request_row["company_name"], request_row["login_email"], request_row["password_hash"], now,
            request_row["company_phone"], request_row["company_website"], request_row["industry"],
            request_row["company_size"], request_row["company_location"], request_row["company_description"],
            request_row["recruiter_name"], request_row["recruiter_designation"], request_row["recruiter_contact"],
            now, admin_id,
        ))
        recruiter_id = cursor.fetchone()["id"] if DATABASE_BACKEND == "postgres" else cursor.lastrowid
        cursor.execute("""
            UPDATE company_registration_requests
            SET status = 'Approved', reviewed_at = ?, reviewed_by = ?, admin_remarks = ?
            WHERE id = ?
        """, (now, admin_id, remarks, request_id))
        conn.commit()
        return {"result": "approved", "recruiter_id": recruiter_id}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_company_rejection_reason(request_id, reason):
    """Update the stored reason for a rejected registration request."""
    reason = (reason or "").strip()
    if not reason:
        return {"result": "remarks_required"}
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT status FROM company_registration_requests WHERE id = ?", (request_id,))
        request_row = cursor.fetchone()
        if request_row is None:
            return {"result": "not_found"}
        if request_row["status"] != "Rejected":
            return {"result": "not_rejected"}
        cursor.execute("""
            UPDATE company_registration_requests
            SET admin_remarks = ?, rejection_reason = ?
            WHERE id = ?
        """, (reason, reason, request_id))
        conn.commit()
        return {"result": "updated"}
    finally:
        conn.close()


def insert_job(recruiter_id, title, job_type, location, salary,
                experience, skills, description, status):
    """Inserts a new job posting."""
    conn = get_db_connection()
    cursor = conn.cursor()
    insert_sql = """
        INSERT INTO jobs
            (recruiter_id, title, job_type, location, salary, experience,
             skills, description, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    if DATABASE_BACKEND == "postgres":
        insert_sql += " RETURNING id"
    cursor.execute(insert_sql, (
        recruiter_id, title, job_type, location, salary, experience,
        skills, description, status,
        datetime.utcnow().isoformat(timespec="seconds")
    ))
    job_id = cursor.fetchone()["id"] if DATABASE_BACKEND == "postgres" else cursor.lastrowid
    conn.commit()
    conn.close()
    return job_id


# ==================================================================
# Uploaded Resumes & Application helpers
# ==================================================================

def save_uploaded_resume(student_id, filename, original_filename, file_size):
    """Saves or updates a student's uploaded PDF resume metadata."""
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.utcnow().isoformat(timespec="seconds")
    cursor.execute("""
        INSERT INTO uploaded_resumes (student_id, filename, original_filename, file_size, uploaded_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(student_id) DO UPDATE SET
            filename          = excluded.filename,
            original_filename = excluded.original_filename,
            file_size         = excluded.file_size,
            uploaded_at       = excluded.uploaded_at
    """, (student_id, filename, original_filename, file_size, now))
    conn.commit()
    conn.close()


def get_uploaded_resume(student_id):
    """Fetches an uploaded resume row for a student."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM uploaded_resumes WHERE student_id = ?", (student_id,))
    row = cursor.fetchone()
    conn.close()
    return row


def delete_uploaded_resume(student_id):
    """Deletes an uploaded resume row for a student."""
    conn = get_db_connection()
    cursor = conn.cursor()
    # SQLite deployments may not have foreign-key enforcement enabled. Remove
    # the derived analysis explicitly so deleting a PDF never leaves private
    # extracted details behind.
    cursor.execute("""
        DELETE FROM resume_analyses
        WHERE uploaded_resume_id IN (
            SELECT id FROM uploaded_resumes WHERE student_id = ?
        )
    """, (student_id,))
    cursor.execute("DELETE FROM uploaded_resumes WHERE student_id = ?", (student_id,))
    conn.commit()
    deleted = cursor.rowcount > 0
    conn.close()
    return deleted


def save_resume_analysis(uploaded_resume_id, analysis, source_fingerprint, source_object_key):
    """Upsert the local parser result for one uploaded resume.

    The unique uploaded-resume key makes manual or upload-triggered re-analysis
    idempotent.  Only structured output is serialized; callers must never pass
    raw PDF text here.
    """
    extracted_data = json.dumps(analysis["structured"], separators=(",", ":"))
    normalized_skills = json.dumps(analysis["normalized_skills"], separators=(",", ":"))
    now = datetime.utcnow().isoformat(timespec="seconds")
    values = (
        uploaded_resume_id, extracted_data, normalized_skills,
        analysis["parser_version"], source_fingerprint, source_object_key, now,
        analysis["status"], analysis.get("error_code") or "", analysis.get("error_message") or "",
    )
    conn = get_db_connection()
    cursor = conn.cursor()
    if DATABASE_BACKEND == "postgres":
        cursor.execute("""
            INSERT INTO resume_analyses (
                uploaded_resume_id, extracted_data, normalized_skills, parser_version,
                source_fingerprint, source_object_key, analyzed_at, status, error_code, error_message
            ) VALUES (?, ?::jsonb, ?::jsonb, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(uploaded_resume_id) DO UPDATE SET
                extracted_data = excluded.extracted_data,
                normalized_skills = excluded.normalized_skills,
                parser_version = excluded.parser_version,
                source_fingerprint = excluded.source_fingerprint,
                source_object_key = excluded.source_object_key,
                analyzed_at = excluded.analyzed_at,
                status = excluded.status,
                error_code = excluded.error_code,
                error_message = excluded.error_message
        """, values)
    else:
        cursor.execute("""
            INSERT INTO resume_analyses (
                uploaded_resume_id, extracted_data, normalized_skills, parser_version,
                source_fingerprint, source_object_key, analyzed_at, status, error_code, error_message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(uploaded_resume_id) DO UPDATE SET
                extracted_data = excluded.extracted_data,
                normalized_skills = excluded.normalized_skills,
                parser_version = excluded.parser_version,
                source_fingerprint = excluded.source_fingerprint,
                source_object_key = excluded.source_object_key,
                analyzed_at = excluded.analyzed_at,
                status = excluded.status,
                error_code = excluded.error_code,
                error_message = excluded.error_message
        """, values)
    conn.commit()
    conn.close()


def get_resume_analysis_for_student(student_id):
    """Return only the current student's current-upload analysis."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT ra.*
        FROM resume_analyses ra
        INNER JOIN uploaded_resumes ur ON ur.id = ra.uploaded_resume_id
        WHERE ur.student_id = ?
    """, (student_id,))
    row = cursor.fetchone()
    conn.close()
    if row is None:
        return None
    result = dict(row)
    for key, fallback in (("extracted_data", {}), ("normalized_skills", [])):
        try:
            result[key] = json.loads(result[key]) if isinstance(result[key], str) else result[key]
        except (TypeError, ValueError):
            result[key] = fallback
    return result


def is_uploaded_resume_referenced(filename):
    """Return whether an application still references an uploaded resume file."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM applications WHERE resume_file_path = ? LIMIT 1", (filename,))
    referenced = cursor.fetchone() is not None
    conn.close()
    return referenced


def student_has_any_resume(student_id):
    """
    Checks if a student has either a Resume Builder resume OR an Uploaded Resume.
    Returns dict: {'has_resume': bool, 'builder': bool, 'uploaded': bool}
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM resume_data WHERE student_id = ?", (student_id,))
    has_builder = cursor.fetchone() is not None

    cursor.execute("SELECT id FROM uploaded_resumes WHERE student_id = ?", (student_id,))
    has_uploaded = cursor.fetchone() is not None

    conn.close()
    return {
        "has_resume": has_builder or has_uploaded,
        "builder": has_builder,
        "uploaded": has_uploaded,
    }


def create_student_application(job_id, student_id, student_name, student_email,
                                student_phone, resume_type, resume_file_path):
    """
    Creates a new application record in SQLite. Uses INSERT OR IGNORE so the
    UNIQUE(student_id, job_id) constraint prevents duplicate applications.
    Returns application ID on success, or None if already applied.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.utcnow().isoformat(timespec="seconds")
    try:
        insert_sql = """
            INSERT OR IGNORE INTO applications
                (job_id, student_id, student_name, student_email, student_phone,
                 resume_type, resume_file_path, status, applied_at, last_updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'Applied', ?, ?)
        """
        if DATABASE_BACKEND == "postgres":
            insert_sql = _insert_ignore_sql(insert_sql) + " RETURNING id"
        cursor.execute(insert_sql, (job_id, student_id, student_name, student_email, student_phone,
              resume_type, resume_file_path, now, now))
        if cursor.rowcount > 0:
            application_id = cursor.fetchone()["id"] if DATABASE_BACKEND == "postgres" else cursor.lastrowid
            cursor.execute("""
                INSERT INTO application_status_history (application_id, status, changed_at)
                VALUES (?, 'Applied', ?)
            """, (application_id, now))
            conn.commit()
            return application_id
        conn.commit()
        return None
    finally:
        conn.close()


def has_student_applied(student_id, job_id):
    """Checks if a student has already applied to a specific job."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id FROM applications WHERE student_id = ? AND job_id = ?
    """, (student_id, job_id))
    row = cursor.fetchone()
    conn.close()
    return row is not None


def get_applied_job_ids(student_id):
    """Returns the set of job_id values that a student has applied to."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT job_id FROM applications WHERE student_id = ?", (student_id,))
    ids = {row[0] for row in cursor.fetchall()}
    conn.close()
    return ids


def get_application_by_id(application_id):
    """Fetches a single application joined with job and recruiter details."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT a.*, j.title AS job_title, j.job_type, j.location AS job_location,
               r.company_name AS company_name, j.recruiter_id
        FROM applications a
        JOIN jobs j ON j.id = a.job_id
        JOIN recruiters r ON r.id = j.recruiter_id
        WHERE a.id = ?
    """, (application_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None



def get_all_applications():
    """Returns every application across the platform (for Admin Portal)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT a.*, j.title AS job_title, j.location AS job_location,
               j.experience AS job_experience, r.company_name AS company_name,
               ur.filename AS current_resume_filename,
               ur.file_size AS current_resume_file_size
        FROM applications a
        JOIN jobs j ON j.id = a.job_id
        JOIN recruiters r ON r.id = j.recruiter_id
        LEFT JOIN uploaded_resumes ur ON ur.student_id = a.student_id
        ORDER BY a.applied_at DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_student_applications(student_id):
    """Return the logged-in student's real applications with status history."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT a.*, j.title AS job_title, j.location AS job_location,
               j.experience AS job_experience, r.company_name AS company_name,
               COALESCE(a.last_updated_at, a.applied_at) AS last_updated
        FROM applications a
        JOIN jobs j ON j.id = a.job_id
        JOIN recruiters r ON r.id = j.recruiter_id
        WHERE a.student_id = ?
        ORDER BY COALESCE(a.last_updated_at, a.applied_at) DESC
    """, (student_id,))
    applications = [dict(row) for row in cursor.fetchall()]
    if applications:
        ids = [application["id"] for application in applications]
        marks = ",".join("?" for _ in ids)
        cursor.execute(f"""
            SELECT application_id, status, changed_at
            FROM application_status_history
            WHERE application_id IN ({marks})
            ORDER BY changed_at ASC, id ASC
        """, ids)
        history_by_application = {application_id: [] for application_id in ids}
        for row in cursor.fetchall():
            history_by_application[row["application_id"]].append(dict(row))
        for application in applications:
            application["history"] = history_by_application[application["id"]]
    conn.close()
    return applications


def get_application_status_counts(student_id=None):
    """Count application records by their current database status."""
    statuses = ("Applied", "Shortlisted", "OA", "Interview", "Offer", "Rejected")
    conn = get_db_connection()
    cursor = conn.cursor()
    if student_id is None:
        cursor.execute("SELECT status, COUNT(*) AS count FROM applications GROUP BY status")
    else:
        cursor.execute("""
            SELECT status, COUNT(*) AS count
            FROM applications WHERE student_id = ? GROUP BY status
        """, (student_id,))
    counts = {status: 0 for status in statuses}
    for row in cursor.fetchall():
        if row["status"] in counts:
            counts[row["status"]] = row["count"]
    counts["Total"] = sum(counts.values())
    conn.close()
    return counts


def get_jobs_by_recruiter(recruiter_id):
    """
    Returns all jobs posted by a recruiter, newest first, each annotated
    with its live application count (for the Manage Jobs table).
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT j.*, COUNT(a.id) AS application_count
        FROM jobs j
        LEFT JOIN applications a ON a.job_id = j.id
        WHERE j.recruiter_id = ?
        GROUP BY j.id
        ORDER BY j.created_at DESC
    """, (recruiter_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_job_by_id(job_id, recruiter_id):
    """Fetches one job, scoped to the owning recruiter (prevents cross-recruiter access)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM jobs WHERE id = ? AND recruiter_id = ?",
        (job_id, recruiter_id)
    )
    row = cursor.fetchone()
    conn.close()
    return row


def update_job(job_id, recruiter_id, title, job_type, location, salary,
                experience, skills, description, status):
    """Updates a job posting, scoped to the owning recruiter."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE jobs
        SET title = ?, job_type = ?, location = ?, salary = ?, experience = ?,
            skills = ?, description = ?, status = ?
        WHERE id = ? AND recruiter_id = ?
    """, (title, job_type, location, salary, experience, skills,
          description, status, job_id, recruiter_id))
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated


def delete_job(job_id, recruiter_id):
    """Deletes a job (and its applications), scoped to the owning recruiter."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id FROM jobs WHERE id = ? AND recruiter_id = ?",
        (job_id, recruiter_id)
    )
    if cursor.fetchone() is None:
        conn.close()
        return False

    cursor.execute("DELETE FROM applications WHERE job_id = ?", (job_id,))
    cursor.execute("DELETE FROM jobs WHERE id = ? AND recruiter_id = ?", (job_id, recruiter_id))
    conn.commit()
    conn.close()
    return True


def get_recruiter_stats(recruiter_id):
    """
    Computes the Recruiter Dashboard's four stat cards straight from
    SQLite: total jobs, active jobs, applications received, and
    interviews scheduled (applications currently in 'Interview' status).
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM jobs WHERE recruiter_id = ?", (recruiter_id,))
    total_jobs = cursor.fetchone()[0]

    cursor.execute(
        "SELECT COUNT(*) FROM jobs WHERE recruiter_id = ? AND status = 'Active'",
        (recruiter_id,)
    )
    active_jobs = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM applications a
        JOIN jobs j ON j.id = a.job_id
        WHERE j.recruiter_id = ?
    """, (recruiter_id,))
    applications_received = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) FROM applications a
        JOIN jobs j ON j.id = a.job_id
        WHERE j.recruiter_id = ? AND a.status = 'Interview'
    """, (recruiter_id,))
    interviews_scheduled = cursor.fetchone()[0]

    conn.close()
    return {
        "total_jobs": total_jobs,
        "active_jobs": active_jobs,
        "applications_received": applications_received,
        "interviews_scheduled": interviews_scheduled,
    }


def get_recent_jobs(recruiter_id, limit=5):
    """Returns the recruiter's most recently posted jobs (for the Dashboard)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT j.*, COUNT(a.id) AS application_count
        FROM jobs j
        LEFT JOIN applications a ON a.job_id = j.id
        WHERE j.recruiter_id = ?
        GROUP BY j.id
        ORDER BY j.created_at DESC
        LIMIT ?
    """, (recruiter_id, limit))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_applications_for_recruiter(recruiter_id):
    """
    Returns every application tied to any job this recruiter posted,
    newest first.  The current uploaded resume is joined by student_id rather
    than read from applications.resume_file_path, which is only legacy
    snapshot metadata.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT a.*, j.title AS job_title,
               ur.filename AS current_resume_filename,
               ur.original_filename AS current_resume_original_filename,
               ur.file_size AS current_resume_file_size,
               ur.uploaded_at AS current_resume_uploaded_at
        FROM applications a
        JOIN jobs j ON j.id = a.job_id
        LEFT JOIN uploaded_resumes ur ON ur.student_id = a.student_id
        WHERE j.recruiter_id = ?
        ORDER BY a.applied_at DESC
    """, (recruiter_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_recent_applicants(recruiter_id, limit=5):
    """Returns the recruiter's most recent applicants (for the Dashboard)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT a.*, j.title AS job_title
        FROM applications a
        JOIN jobs j ON j.id = a.job_id
        WHERE j.recruiter_id = ?
        WHERE j.recruiter_id = ?
        ORDER BY a.applied_at DESC
    """, (recruiter_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_recent_applicants(recruiter_id, limit=5):
    """Returns the recruiter's most recent applicants (for the Dashboard)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT a.*, j.title AS job_title
        FROM applications a
        JOIN jobs j ON j.id = a.job_id
        WHERE j.recruiter_id = ?
        ORDER BY a.applied_at DESC
        LIMIT ?
    """, (recruiter_id, limit))
    rows = cursor.fetchall()
    conn.close()
    return rows


def update_application_status(application_id, recruiter_id, new_status, rejection_remark=None):
    """
    Updates an application's status (Shortlisted/Rejected/Interview/etc.),
    scoped so a recruiter can only act on applications for their own jobs.
    When new_status == 'Rejected', rejection_remark is mandatory.
    """
    allowed_transitions = {
        "Applied": {"Shortlisted", "Rejected"},
        "Shortlisted": {"OA", "Interview", "Offer", "Rejected"},
        "OA": {"Interview", "Offer", "Rejected"},
        "Interview": {"Offer", "Rejected"},
        "Offer": set(),
        "Rejected": set(),
    }
    remark = (rejection_remark or "").strip() if rejection_remark else None
    if new_status == "Rejected" and not remark:
        return {"result": "missing_rejection_remark"}

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT a.status, a.student_id, a.job_id, j.title AS job_title
            FROM applications a
            JOIN jobs j ON j.id = a.job_id
            WHERE a.id = ? AND j.recruiter_id = ?
        """, (application_id, recruiter_id))
        application = cursor.fetchone()
        if application is None:
            return {"result": "not_found"}
        current_status = application["status"]
        if new_status == current_status:
            return {"result": "unchanged", "application": dict(application)}
        if new_status not in allowed_transitions.get(current_status, set()):
            return {"result": "invalid_transition", "current_status": current_status}
        now = datetime.utcnow().isoformat(timespec="seconds")
        if new_status == "Rejected":
            cursor.execute("""
                UPDATE applications SET status = ?, rejection_remark = ?, last_updated_at = ? WHERE id = ?
            """, (new_status, remark, now, application_id))
        else:
            cursor.execute("""
                UPDATE applications SET status = ?, last_updated_at = ? WHERE id = ?
            """, (new_status, now, application_id))
        cursor.execute("""
            INSERT INTO application_status_history (application_id, status, changed_at)
            VALUES (?, ?, ?)
        """, (application_id, new_status, now))
        conn.commit()
        result = dict(application)
        result.update({"result": "updated", "status": new_status, "changed_at": now, "rejection_remark": remark})
        return result
    finally:
        conn.close()
# Naming note: the Admin task brief asked for helpers named
# get_student_by_id(), get_recruiter_by_id(), and delete_job() —
# but get_student_by_id() and get_recruiter_by_id() already exist
# above (Dashboard/Recruiter Portal) and are simply reused as-is
# here. delete_job(job_id, recruiter_id) also already exists,
# scoped to a single recruiter for the Recruiter Portal's own
# "Manage Jobs" page — giving it a second, differently-scoped
# definition would silently overwrite that one and break Manage
# Jobs. So the admin-wide, unscoped version below is named
# admin_delete_job(job_id) instead. Same reasoning applies to
# admin_delete_student() / admin_delete_recruiter() versus the
# plainer names in the brief.
# ==================================================================

def get_admin_by_username(username):
    """Fetches a single admin row by username."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM admins WHERE username = ?", (username,))
    row = cursor.fetchone()
    conn.close()
    return row


def validate_admin(username, password):
    """
    Checks a username/password pair against the admins table using
    Werkzeug's hashed-password comparison. Returns the admin row on
    success, or None if the username doesn't exist or the password
    is wrong.
    """
    from werkzeug.security import check_password_hash
    admin = get_admin_by_username(username)
    if admin is None:
        return None
    if not check_password_hash(admin["password_hash"], password):
        return None
    return admin


def get_all_students():
    """Returns every student, newest first (for Admin > Manage Students)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM students ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return rows


def admin_delete_student(student_id):
    """
    Deletes a student and their stats row. Admin-only, unscoped by
    design (unlike any student-side operation). Named distinctly from
    the student module's own functions to avoid any naming collision.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM students WHERE id = ?", (student_id,))
    if cursor.fetchone() is None:
        conn.close()
        return False

    cursor.execute("DELETE FROM student_stats WHERE student_id = ?", (student_id,))
    cursor.execute("DELETE FROM students WHERE id = ?", (student_id,))
    conn.commit()
    conn.close()
    return True


def get_all_recruiters():
    """
    Returns every recruiter, newest first, each annotated with how
    many jobs they've posted (for Admin > Manage Recruiters).
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT r.*, COUNT(j.id) AS jobs_posted
        FROM recruiters r
        LEFT JOIN jobs j ON j.recruiter_id = r.id
        GROUP BY r.id
        ORDER BY r.created_at DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_recruiter_admin_stats(recruiter_id):
    """Jobs Posted / Active Jobs counts for a single recruiter (Admin > View Recruiter)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM jobs WHERE recruiter_id = ?", (recruiter_id,))
    jobs_posted = cursor.fetchone()[0]
    cursor.execute(
        "SELECT COUNT(*) FROM jobs WHERE recruiter_id = ? AND status = 'Active'",
        (recruiter_id,)
    )
    active_jobs = cursor.fetchone()[0]
    conn.close()
    return {"jobs_posted": jobs_posted, "active_jobs": active_jobs}


def admin_delete_recruiter(recruiter_id):
    """Backward-compatible alias for recruiter deactivation.

    Recruiter removal used to delete jobs and applications, which left an
    Approved company-registration record without its corresponding account.
    Keep this public helper for existing callers, but preserve all recruiter
    data by changing only the account status.
    """
    return deactivate_recruiter(recruiter_id) != "not_found"


def deactivate_recruiter(recruiter_id):
    """Set a recruiter account inactive without deleting any related data."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT account_status FROM recruiters WHERE id = ?", (recruiter_id,))
    recruiter = cursor.fetchone()
    if recruiter is None:
        conn.close()
        return "not_found"
    if recruiter["account_status"] == "Inactive":
        conn.close()
        return "already_inactive"

    cursor.execute("UPDATE recruiters SET account_status = 'Inactive' WHERE id = ?", (recruiter_id,))
    conn.commit()
    conn.close()
    return "deactivated"


def reactivate_recruiter(recruiter_id):
    """Restore an inactive recruiter account without creating a new record."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT account_status FROM recruiters WHERE id = ?", (recruiter_id,))
    recruiter = cursor.fetchone()
    if recruiter is None:
        conn.close()
        return "not_found"
    if recruiter["account_status"] == "Active":
        conn.close()
        return "already_active"

    cursor.execute("UPDATE recruiters SET account_status = 'Active' WHERE id = ?", (recruiter_id,))
    conn.commit()
    conn.close()
    return "reactivated"


def get_all_jobs():
    """
    Returns every job across all recruiters, newest first, each
    annotated with its posting company and live application count
    (for Admin > Manage Jobs).
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT j.*, r.company_name AS company_name, COUNT(a.id) AS application_count
        FROM jobs j
        JOIN recruiters r ON r.id = j.recruiter_id
        LEFT JOIN applications a ON a.job_id = j.id
        GROUP BY j.id, r.company_name
        ORDER BY j.created_at DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return rows


def admin_delete_job(job_id):
    """Deletes any job (and its applications), admin-only and unscoped by recruiter."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM jobs WHERE id = ?", (job_id,))
    if cursor.fetchone() is None:
        conn.close()
        return False

    cursor.execute("DELETE FROM applications WHERE job_id = ?", (job_id,))
    cursor.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    conn.commit()
    conn.close()
    return True


def get_admin_dashboard_stats():
    """Total Students / Recruiters / Jobs / Applications, for the Admin Dashboard cards."""
    conn = get_db_connection()
    cursor = conn.cursor()
    total_students = cursor.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    total_recruiters = cursor.execute("SELECT COUNT(*) FROM recruiters").fetchone()[0]
    total_jobs = cursor.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    total_applications = cursor.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    status_counts = {status: 0 for status in ("Applied", "Shortlisted", "OA", "Interview", "Offer", "Rejected")}
    for row in cursor.execute("SELECT status, COUNT(*) AS count FROM applications GROUP BY status"):
        if row["status"] in status_counts:
            status_counts[row["status"]] = row["count"]
    conn.close()
    return {
        "total_students": total_students,
        "total_recruiters": total_recruiters,
        "total_jobs": total_jobs,
        "total_applications": total_applications,
        "status_counts": status_counts,
    }


def get_recent_students(limit=5):
    """Most recently registered students (Admin Dashboard + System Overview)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM students ORDER BY created_at DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_recent_recruiters(limit=5):
    """Most recently registered recruiters (System Overview)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM recruiters ORDER BY created_at DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_recent_jobs_all(limit=5):
    """Most recently posted jobs across all recruiters (System Overview)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT j.*, r.company_name AS company_name
        FROM jobs j
        JOIN recruiters r ON r.id = j.recruiter_id
        ORDER BY j.created_at DESC
        LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_latest_active_jobs(limit=5):
    """
    Most recently posted ACTIVE jobs across all recruiters, for the
    Student Dashboard's "Latest Job Opportunities" section. Unlike
    get_recent_jobs_all() (used by Admin System Overview, which
    intentionally shows every status), students should only ever see
    jobs that are actually open to apply to.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT j.*, r.company_name AS company_name
        FROM jobs j
        JOIN recruiters r ON r.id = j.recruiter_id
        WHERE j.status = 'Active' AND r.account_status = 'Active'
        ORDER BY j.created_at DESC
        LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_active_jobs_for_matching(limit=50):
    """Active public jobs used for dashboard recommendations, newest first."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT j.*, r.company_name AS company_name
        FROM jobs j
        JOIN recruiters r ON r.id = j.recruiter_id
        WHERE j.status = 'Active' AND r.account_status = 'Active'
        ORDER BY j.created_at DESC
        LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    return rows


# ==================================================================
# Student Jobs Module helpers
# ==================================================================

def get_job_filter_options():
    """
    Returns the real, currently-used values for the Jobs page's
    Location and Experience filter dropdowns — pulled directly from
    existing Active job rows, so a filter option is never offered that
    no actual job matches. (Job Type options come from the existing
    VALID_JOB_TYPES constant in app.py, not from here, since that's
    the single source of truth for what recruiters can actually post.)
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    # PostgreSQL requires an ORDER BY expression used with DISTINCT to also
    # appear in the SELECT list. Ordering by the selected text columns keeps
    # this query portable while avoiding the former /jobs 500 error.
    location_order = "j.location COLLATE NOCASE" if DATABASE_BACKEND == "sqlite" else "j.location"
    experience_order = "j.experience COLLATE NOCASE" if DATABASE_BACKEND == "sqlite" else "j.experience"

    cursor.execute(f"""
        SELECT DISTINCT j.location FROM jobs j
        JOIN recruiters r ON r.id = j.recruiter_id
        WHERE j.status = 'Active' AND r.account_status = 'Active'
          AND j.location IS NOT NULL AND TRIM(j.location) != ''
        ORDER BY {location_order}
    """)
    locations = [row[0] for row in cursor.fetchall()]

    cursor.execute(f"""
        SELECT DISTINCT j.experience FROM jobs j
        JOIN recruiters r ON r.id = j.recruiter_id
        WHERE j.status = 'Active' AND r.account_status = 'Active'
          AND j.experience IS NOT NULL AND TRIM(j.experience) != ''
        ORDER BY {experience_order}
    """)
    experiences = [row[0] for row in cursor.fetchall()]

    conn.close()
    return {"locations": locations, "experiences": experiences}


def get_jobs_for_students(search=None, job_type=None, location=None,
                           experience=None, date_posted=None, sort="newest",
                           limit=None, offset=0):
    """
    Returns Active jobs for the Student Jobs marketplace (/jobs and
    /api/jobs), joined with the posting company's name, with optional
    search + filters applied server-side via parameterized SQL.

    - search: matches against job title, company name, OR skills (LIKE).
    - job_type / location / experience: exact match against existing
      stored values; "All"/None/empty means no filter on that field.
    - date_posted: one of 'today' | '3days' | '7days' | '30days';
      anything else (including None/'any') means no date filter.
    - sort: 'oldest' for ascending by created_at, anything else
      (default 'newest') for descending.

    Closed jobs are never returned — students only ever see jobs they
    could actually apply to.
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    query = """
        SELECT j.*, r.company_name AS company_name
        FROM jobs j
        JOIN recruiters r ON r.id = j.recruiter_id
        WHERE j.status = 'Active' AND r.account_status = 'Active'
    """
    params = []

    if search:
        like = f"%{search}%"
        like_operator = "LIKE" if DATABASE_BACKEND == "sqlite" else "ILIKE"
        query += f" AND (j.title {like_operator} ? OR r.company_name {like_operator} ? OR j.skills {like_operator} ?)"
        params.extend([like, like, like])

    if job_type and job_type != "All":
        query += " AND j.job_type = ?"
        params.append(job_type)

    if location and location != "All":
        query += " AND j.location = ?"
        params.append(location)

    if experience and experience != "All":
        query += " AND j.experience = ?"
        params.append(experience)

    days_by_key = {"today": 1, "3days": 3, "7days": 7, "30days": 30}
    if date_posted in days_by_key:
        cutoff = (datetime.utcnow() - timedelta(days=days_by_key[date_posted])).isoformat(timespec="seconds")
        query += " AND j.created_at >= ?"
        params.append(cutoff)

    query += " ORDER BY j.created_at " + ("ASC" if sort == "oldest" else "DESC")
    if limit is not None:
        query += " LIMIT ? OFFSET ?"
        params.extend([int(limit), max(0, int(offset))])

    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_recent_activity(limit=8):
    """
    Builds a merged, time-sorted activity feed (new student
    registrations + new job postings) for the Admin Dashboard's
    "Recent Activity" card.
    """
    students = get_recent_students(limit)
    jobs = get_recent_jobs_all(limit)

    activity = []
    for s in students:
        activity.append({
            "type": "student",
            "text": f"{s['first_name']} {s['last_name']} registered as a student",
            "timestamp": s["created_at"],
        })
    for j in jobs:
        activity.append({
            "type": "job",
            "text": f"{j['company_name']} posted \"{j['title']}\"",
            "timestamp": j["created_at"],
        })

    activity.sort(key=lambda item: item["timestamp"], reverse=True)
    return activity[:limit]


# ==================================================================
# Student Notification System helpers
# ==================================================================

def create_notification(student_id, notification_type, title, message,
                         job_id=None, recruiter_id=None):
    """
    Inserts a single notification for one student. Uses INSERT OR IGNORE
    so that the UNIQUE(student_id, job_id, type) constraint silently
    no-ops on an accidental duplicate rather than raising — callers
    don't need to pre-check for existence.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        insert_sql = """
            INSERT OR IGNORE INTO notifications
                (student_id, type, title, message, job_id, recruiter_id, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, ?, FALSE, ?)
        """
        if DATABASE_BACKEND == "postgres":
            insert_sql = _insert_ignore_sql(insert_sql) + " RETURNING id"
        cursor.execute(insert_sql, (
            student_id, notification_type, title, message, job_id, recruiter_id,
            datetime.utcnow().isoformat(timespec="seconds")
        ))
        if DATABASE_BACKEND == "postgres":
            notification_id = cursor.fetchone()["id"] if cursor.rowcount > 0 else None
        else:
            notification_id = cursor.lastrowid
        conn.commit()
        return notification_id
    finally:
        conn.close()


def create_job_post_notifications(job_id, recruiter_id, title, message):
    """
    Creates a 'new_job' notification for every currently registered
    student, regardless of whether they're logged in right now — the
    notification is persisted in SQLite and simply waits until that
    student next opens /notifications.

    Runs as a single transaction via executemany for efficiency, and
    relies on the table's UNIQUE(student_id, job_id, 'new_job')
    constraint (via INSERT OR IGNORE) so re-invoking this for the same
    job_id is always safe and never creates duplicates.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id FROM students")
        student_ids = [row[0] for row in cursor.fetchall()]

        if not student_ids:
            return 0

        created_at = datetime.utcnow().isoformat(timespec="seconds")
        rows = [
            (student_id, "new_job", title, message, job_id, recruiter_id, created_at)
            for student_id in student_ids
        ]
        cursor.executemany(_insert_ignore_sql("""
            INSERT OR IGNORE INTO notifications
                (student_id, type, title, message, job_id, recruiter_id, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, ?, FALSE, ?)
        """), rows)
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def get_student_notifications(student_id, unread_only=False):
    """
    Returns a student's notifications, newest first, each enriched with
    the related job's title/type/location and the posting company's
    name (when the notification references a job) via LEFT JOIN — so
    the notification card can render full context without a second
    round-trip.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    query = """
        SELECT
            n.id, n.student_id, n.type, n.title, n.message,
            n.job_id, n.recruiter_id, n.is_read, n.created_at,
            j.title AS job_title, j.job_type AS job_type, j.location AS job_location,
            r.company_name AS company_name
        FROM notifications n
        LEFT JOIN jobs j ON n.job_id = j.id
        LEFT JOIN recruiters r ON n.recruiter_id = r.id
        WHERE n.student_id = ?
    """
    params = [student_id]
    if unread_only:
        query += " AND n.is_read = FALSE"
    query += " ORDER BY n.created_at DESC"

    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_unread_notification_count(student_id):
    """Returns the number of unread notifications for a student, read live from SQLite."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COUNT(*) FROM notifications WHERE student_id = ? AND is_read = FALSE",
        (student_id,)
    )
    count = cursor.fetchone()[0]
    conn.close()
    return count


def mark_notification_as_read(notification_id, student_id):
    """
    Marks one notification as read — scoped to notification_id AND
    student_id in the same WHERE clause, so a student can never mark
    (or even affect) another student's notification. Returns False if
    no matching row was found (wrong id, or belongs to someone else).
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE notifications SET is_read = TRUE WHERE id = ? AND student_id = ?",
        (notification_id, student_id)
    )
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated


def mark_all_notifications_as_read(student_id):
    """Marks every unread notification belonging to one student as read. Returns the count updated."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE notifications SET is_read = TRUE WHERE student_id = ? AND is_read = FALSE",
        (student_id,)
    )
    conn.commit()
    updated = cursor.rowcount
    conn.close()
    return updated


def get_job_details(job_id):
    """
    Fetches a single job posting with its posting company's name attached,
    with no recruiter-ownership scoping — used by the student-facing
    read-only job detail placeholder page that notifications link to.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT j.*, r.company_name AS company_name
        FROM jobs j
        JOIN recruiters r ON r.id = j.recruiter_id
        WHERE j.id = ?
          AND j.status = 'Active'
          AND r.account_status = 'Active'
    """, (job_id,))
    row = cursor.fetchone()
    conn.close()
    return row


# ==================================================================
# Saved Jobs Module helpers
# ==================================================================

def save_job(student_id, job_id):
    """
    Saves a job for a student. Uses INSERT OR IGNORE so the UNIQUE
    constraint silently no-ops on a duplicate save rather than raising.
    Returns True if a new row was created, False if already saved.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(_insert_ignore_sql("""
            INSERT OR IGNORE INTO saved_jobs (student_id, job_id, saved_at)
            VALUES (?, ?, ?)
        """), (student_id, job_id, datetime.utcnow().isoformat(timespec="seconds")))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def unsave_job(student_id, job_id):
    """
    Removes a saved job for a student. Scoped to student_id AND job_id
    so a student can never remove another student's saved job.
    Returns True if a row was deleted.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "DELETE FROM saved_jobs WHERE student_id = ? AND job_id = ?",
            (student_id, job_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def is_job_saved(student_id, job_id):
    """Returns True if this student has already saved this job."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id FROM saved_jobs WHERE student_id = ? AND job_id = ?",
        (student_id, job_id)
    )
    row = cursor.fetchone()
    conn.close()
    return row is not None


def get_saved_job_ids(student_id):
    """
    Returns the set of job_id values saved by a student.
    Used by the Jobs API to annotate each job with its saved state.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT job_id FROM saved_jobs WHERE student_id = ?",
        (student_id,)
    )
    ids = {row[0] for row in cursor.fetchall()}
    conn.close()
    return ids


def get_student_job_interaction_ids(student_id):
    """Return saved and applied job IDs using one student-scoped read.

    Job Match only needs two independent membership sets to annotate already
    selected public jobs.  Fetching them together avoids a second pooled
    connection checkout and read transaction without changing either set's
    semantics.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT 'saved' AS interaction_type, job_id
            FROM saved_jobs
            WHERE student_id = ?
            UNION ALL
            SELECT 'applied' AS interaction_type, job_id
            FROM applications
            WHERE student_id = ?
        """, (student_id, student_id))
        saved_ids = set()
        applied_ids = set()
        for row in cursor.fetchall():
            if row["interaction_type"] == "saved":
                saved_ids.add(row["job_id"])
            else:
                applied_ids.add(row["job_id"])
        return saved_ids, applied_ids
    finally:
        conn.close()


def get_saved_jobs_for_student(student_id):
    """
    Returns all jobs saved by a student, newest saved first,
    joined with the posting company's name (for the Saved Jobs page).
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT j.*, r.company_name AS company_name, sj.saved_at AS saved_at
        FROM saved_jobs sj
        JOIN jobs j ON j.id = sj.job_id
        JOIN recruiters r ON r.id = j.recruiter_id
        WHERE sj.student_id = ?
        ORDER BY sj.saved_at DESC
    """, (student_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows


# ==================================================================
# Resume Builder Module helpers
# ==================================================================

def get_resume_data(student_id):
    """
    Returns the student's stored resume JSON and selected template,
    or None if no resume has been saved yet.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT resume_json, template, updated_at FROM resume_data WHERE student_id = ?",
        (student_id,)
    )
    row = cursor.fetchone()
    conn.close()
    return row


def save_resume_data(student_id, resume_json_str, template):
    """
    Upserts the student's resume data — inserts on first save,
    updates on subsequent saves. Always updates updated_at.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.utcnow().isoformat(timespec="seconds")
    cursor.execute("""
        INSERT INTO resume_data (student_id, resume_json, template, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(student_id) DO UPDATE SET
            resume_json = excluded.resume_json,
            template    = excluded.template,
            updated_at  = excluded.updated_at
    """, (student_id, resume_json_str, template, now))
    conn.commit()
    conn.close()


def unsave_job(student_id, job_id):
    """
    Removes a saved job for a student. Scoped to student_id AND job_id
    so a student can never remove another student's saved job.
    Returns True if a row was deleted.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "DELETE FROM saved_jobs WHERE student_id = ? AND job_id = ?",
            (student_id, job_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def is_job_saved(student_id, job_id):
    """Returns True if this student has already saved this job."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id FROM saved_jobs WHERE student_id = ? AND job_id = ?",
        (student_id, job_id)
    )
    row = cursor.fetchone()
    conn.close()
    return row is not None


def get_saved_job_ids(student_id):
    """
    Returns the set of job_id values saved by a student.
    Used by the Jobs API to annotate each job with its saved state.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT job_id FROM saved_jobs WHERE student_id = ?",
        (student_id,)
    )
    ids = {row[0] for row in cursor.fetchall()}
    conn.close()
    return ids


def get_saved_jobs_for_student(student_id):
    """
    Returns all jobs saved by a student, newest saved first,
    joined with the posting company's name (for the Saved Jobs page).
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT j.*, r.company_name AS company_name, sj.saved_at AS saved_at
        FROM saved_jobs sj
        JOIN jobs j ON j.id = sj.job_id
        JOIN recruiters r ON r.id = j.recruiter_id
        WHERE sj.student_id = ?
        ORDER BY sj.saved_at DESC
    """, (student_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows


# ==================================================================
# Resume Builder Module helpers
# ==================================================================

def get_resume_data(student_id):
    """
    Returns the student's stored resume JSON and selected template,
    or None if no resume has been saved yet.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT resume_json, template, updated_at FROM resume_data WHERE student_id = ?",
        (student_id,)
    )
    row = cursor.fetchone()
    conn.close()
    return row


def save_resume_data(student_id, resume_json_str, template):
    """
    Upserts the student's resume data — inserts on first save,
    updates on subsequent saves. Always updates updated_at.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.utcnow().isoformat(timespec="seconds")
    cursor.execute("""
        INSERT INTO resume_data (student_id, resume_json, template, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(student_id) DO UPDATE SET
            resume_json = excluded.resume_json,
            template    = excluded.template,
            updated_at  = excluded.updated_at
    """, (student_id, resume_json_str, template, now))
    conn.commit()
    conn.close()




def save_company_verification_report(request_id, report_data, evidence_items):
    """
    Saves or updates a company verification report and its associated evidence items.
    Deletes any existing report for request_id to ensure clean atomic update.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        now = datetime.utcnow().isoformat(timespec="seconds")
        cursor.execute("SELECT id FROM company_verification_reports WHERE request_id = ?", (request_id,))
        existing_rows = cursor.fetchall()
        for row in existing_rows:
            report_id = row["id"]
            cursor.execute("DELETE FROM company_verification_evidence WHERE report_id = ?", (report_id,))
        cursor.execute("DELETE FROM company_verification_reports WHERE request_id = ?", (request_id,))

        param_scores_str = json.dumps(report_data.get("parameter_scores", {}))
        perf_str = json.dumps(report_data.get("five_year_performance", []))
        hiring_str = json.dumps(report_data.get("hiring_patterns", {}))
        warnings_str = json.dumps(report_data.get("warnings", []))

        insert_sql = """
            INSERT INTO company_verification_reports (
                request_id, company_name, overall_score, trust_level, status,
                researched_at, model_name, summary, parameter_scores,
                five_year_performance, hiring_patterns, warnings, disclaimer
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        if DATABASE_BACKEND == "postgres":
            insert_sql += " RETURNING id"

        cursor.execute(insert_sql, (
            request_id,
            report_data.get("company_name", ""),
            int(report_data.get("overall_score", 0)),
            report_data.get("trust_level", "Moderate — Review Carefully"),
            report_data.get("status", "Completed"),
            report_data.get("researched_at", now),
            report_data.get("model_name", "gemini-2.5-flash"),
            report_data.get("summary", ""),
            param_scores_str,
            perf_str,
            hiring_str,
            warnings_str,
            report_data.get("disclaimer", "")
        ))

        report_id = cursor.fetchone()["id"] if DATABASE_BACKEND == "postgres" else cursor.lastrowid

        for item in evidence_items:
            cursor.execute("""
                INSERT INTO company_verification_evidence (
                    report_id, category, claim, value, source_title,
                    source_url, source_type, confidence, verification_status, collected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                report_id,
                item.get("category", "general"),
                item.get("claim", ""),
                item.get("value", ""),
                item.get("source_title", ""),
                item.get("source_url", ""),
                item.get("source_type", "web"),
                float(item.get("confidence", 0.8)),
                item.get("verification_status", "unverified"),
                item.get("collected_at", now)
            ))

        conn.commit()
        return report_id
    except Exception as exc:
        conn.rollback()
        raise exc
    finally:
        conn.close()


def get_company_verification_report(request_id):
    """
    Retrieves the verification report and list of evidence items for a given company registration request ID.
    Returns dict or None.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM company_verification_reports WHERE request_id = ? ORDER BY id DESC LIMIT 1
    """, (request_id,))
    report_row = cursor.fetchone()
    if not report_row:
        conn.close()
        return None

    report = dict(report_row)
    for field, default in [("parameter_scores", {}), ("five_year_performance", []), ("hiring_patterns", {}), ("warnings", [])]:
        val = report.get(field)
        if isinstance(val, str):
            try:
                report[field] = json.loads(val)
            except Exception:
                report[field] = default
        elif val is None:
            report[field] = default

    cursor.execute("""
        SELECT * FROM company_verification_evidence WHERE report_id = ? ORDER BY id ASC
    """, (report["id"],))
    evidence_rows = cursor.fetchall()
    conn.close()
    evidence = [dict(r) for r in evidence_rows]
    report["evidence"] = evidence
    return report


def get_company_registration_request_by_recruiter_email(email):
    """Return the company_registration_requests row whose login_email matches the recruiter's email.

    This is the link between the ``recruiters`` table (created on approval) and the
    original registration request that is referenced by ``company_verification_reports``.
    Returns the row or None if no matching request exists.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM company_registration_requests WHERE login_email = ?",
        (email.lower(),)
    )
    row = cursor.fetchone()
    conn.close()
    return row


# Allowed editable fields for the Recruiter Company Profile page.
# Sensitive identity / admin-controlled fields are deliberately excluded:
#   email, password_hash, account_status, approved_by, approved_at, created_at, id
_RECRUITER_PROFILE_EDITABLE_FIELDS = frozenset({
    "company_website",
    "industry",
    "company_size",
    "company_location",
    "company_description",
    "recruiter_name",
    "recruiter_designation",
    "recruiter_contact",
    "company_phone",
})


def update_recruiter_profile(recruiter_id, fields):
    """Update allowed profile fields for the given recruiter.

    ``fields`` is a dict of ``{column_name: new_value}``.  Only keys present in
    ``_RECRUITER_PROFILE_EDITABLE_FIELDS`` are written; unrecognised or
    protected keys are silently discarded so callers cannot accidentally (or
    maliciously) overwrite identity/account fields.

    Returns ``{"result": "updated"}`` on success or ``{"result": "no_changes"}``
    when all supplied keys were rejected.
    """
    safe_fields = {k: v for k, v in fields.items() if k in _RECRUITER_PROFILE_EDITABLE_FIELDS}
    if not safe_fields:
        return {"result": "no_changes"}

    set_clause = ", ".join(f"{col} = ?" for col in safe_fields)
    params = list(safe_fields.values()) + [recruiter_id]

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        f"UPDATE recruiters SET {set_clause} WHERE id = ?",
        params,
    )
    conn.commit()
    conn.close()
    return {"result": "updated"}


def delete_company_verification_report(request_id):
    """Deletes any report and evidence associated with request_id."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM company_verification_reports WHERE request_id = ?", (request_id,))
    rows = cursor.fetchall()
    for row in rows:
        cursor.execute("DELETE FROM company_verification_evidence WHERE report_id = ?", (row["id"],))
    cursor.execute("DELETE FROM company_verification_reports WHERE request_id = ?", (request_id,))
    conn.commit()
    conn.close()


# Allow running this file directly to (re)initialize the DB.
if __name__ == "__main__":
    init_db()

