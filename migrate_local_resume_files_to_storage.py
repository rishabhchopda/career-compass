"""Backfill historical local resume PDFs into private Supabase Storage.

This never changes or deletes database rows, applications, or local files. Run
with --upload only after SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY have been
configured in the ignored server-side .env file.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from database import get_db_connection
from resume_storage import ResumeStorageError, is_configured


ROOT = Path(__file__).resolve().parent
LOCAL_RESUME_DIR = ROOT / "instance" / "resumes"


def _storage_settings():
    """Read Storage settings without exposing the service-role credential."""
    # A REST endpoint is sometimes pasted into SUPABASE_URL. Storage is a
    # sibling API at the project root, not below /rest/v1.
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    if url.endswith("/rest/v1"):
        url = url[: -len("/rest/v1")]
    return {
        "url": url,
        "service_key": os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""),
        "bucket": os.environ.get("SUPABASE_RESUMES_BUCKET", "careercompass-resumes").strip()
        or "careercompass-resumes",
    }


def _headers(settings, *, content_type=None):
    headers = {
        "Authorization": f"Bearer {settings['service_key']}",
        "apikey": settings["service_key"],
    }
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def _object_url(settings, key):
    return (
        f"{settings['url']}/storage/v1/object/{quote(settings['bucket'], safe='')}/"
        f"{quote(key, safe='/')}"
    )


def _bucket_state(settings):
    """Return True/False for a completed bucket-list lookup, else None.

    A management API 404 is indeterminate: it may be a routing issue, so it
    must never cause the script to create a bucket that may already exist.
    """
    request = Request(
        f"{settings['url']}/storage/v1/bucket", headers=_headers(settings), method="GET"
    )
    try:
        with urlopen(request, timeout=15) as response:
            buckets = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise ResumeStorageError(f"Could not check the resume bucket (HTTP {exc.code}).") from exc
    except (URLError, json.JSONDecodeError) as exc:
        raise ResumeStorageError("Could not check the resume bucket.") from exc

    if not isinstance(buckets, list):
        raise ResumeStorageError("Could not check the resume bucket.")
    return any(bucket.get("id") == settings["bucket"] for bucket in buckets if isinstance(bucket, dict))


def _ensure_bucket_if_absent(settings):
    if _bucket_state(settings) is not False:
        return
    body = json.dumps({"id": settings["bucket"], "name": settings["bucket"], "public": False}).encode()
    request = Request(
        f"{settings['url']}/storage/v1/bucket",
        data=body,
        headers=_headers(settings, content_type="application/json"),
        method="POST",
    )
    try:
        with urlopen(request, timeout=15):
            return
    except HTTPError as exc:
        if exc.code == 409:  # Another process created it after the list check.
            return
        raise ResumeStorageError(f"Could not create the private resume bucket (HTTP {exc.code}).") from exc
    except URLError as exc:
        raise ResumeStorageError("Private resume storage is unavailable.") from exc


def _object_exists(settings, key):
    request = Request(_object_url(settings, key), headers=_headers(settings), method="HEAD")
    try:
        with urlopen(request, timeout=15):
            return True
    except HTTPError as exc:
        if exc.code == 404:
            return False
        raise ResumeStorageError(f"Private resume storage returned HTTP {exc.code}.") from exc
    except URLError as exc:
        raise ResumeStorageError("Private resume storage is unavailable.") from exc


def _upload_pdf(settings, key, content):
    request = Request(
        _object_url(settings, key),
        data=content,
        headers=_headers(settings, content_type="application/pdf"),
        method="POST",
    )
    try:
        with urlopen(request, timeout=15):
            return
    except HTTPError as exc:
        raise ResumeStorageError(f"Private resume storage returned HTTP {exc.code}.") from exc
    except URLError as exc:
        raise ResumeStorageError("Private resume storage is unavailable.") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upload", action="store_true", help="Upload found local PDFs; without it the script only reports.")
    args = parser.parse_args()

    if args.upload and not is_configured():
        parser.error("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required for --upload.")

    settings = _storage_settings() if is_configured() else None

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT student_id, filename, original_filename FROM uploaded_resumes ORDER BY student_id")
    resumes = cursor.fetchall()
    conn.close()

    storage_error = None
    if args.upload:
        try:
            # Check the configured bucket before looking up or uploading any
            # object.  A found bucket (or an indeterminate management 404)
            # proceeds straight to the private object API.
            _ensure_bucket_if_absent(settings)
        except ResumeStorageError as exc:
            storage_error = exc

    uploaded = missing = already_present = 0
    for resume in resumes:
        key = resume["filename"]
        local_file = (LOCAL_RESUME_DIR / key).resolve()
        if local_file.parent != LOCAL_RESUME_DIR.resolve() or not local_file.is_file():
            missing += 1
            print(f"MISSING student={resume['student_id']} key={key} (ask the student to upload again)")
            continue
        if storage_error:
            print(f"FAILED student={resume['student_id']} key={key}: {storage_error}")
            continue
        if settings:
            try:
                if _object_exists(settings, key):
                    already_present += 1
                    print(f"PRESENT student={resume['student_id']} key={key}")
                    continue
            except ResumeStorageError as exc:
                print(f"FAILED student={resume['student_id']} key={key}: {exc}")
                continue
        if not args.upload:
            print(f"READY student={resume['student_id']} key={key} source={local_file.name}")
            continue
        try:
            _upload_pdf(settings, key, local_file.read_bytes())
            uploaded += 1
            print(f"UPLOADED student={resume['student_id']} key={key}")
        except ResumeStorageError as exc:
            print(f"FAILED student={resume['student_id']} key={key}: {exc}")

    print(f"Summary: uploaded={uploaded}, already_present={already_present}, missing_local_source={missing}")


if __name__ == "__main__":
    main()
